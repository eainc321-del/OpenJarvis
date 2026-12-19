"""Background checks: ALFRED looks on his own, on a schedule per job.

Until Phase G, alerts were only gathered while an ALFRED window was open
(the page asked once a minute). The monitor runs inside the server instead,
so checks go on with the window closed, and it is the same code the cloud
worker runs when the PC is off (``worker.py``).

Each job has its own interval and a daily limit on runs (its budget), and
can be switched off. Every run is recorded: when, how long, what it found,
and the error if it failed. Results go through the notification centre as
before (priorities, quiet hours, daily limit), then to the open window and,
when set up, to the owner's phone (``push.py``).

A job only touches modules that are switched on; nothing here sends,
changes or buys anything. The ``integrations`` job makes no calls of its
own: it reads the results of the real calls the other jobs made, and says
when a service starts failing (twice in a row) and when it works again.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from openjarvis.modules import integrations as integ

logger = logging.getLogger(__name__)

TICK_SECONDS = 20
AWAY_AFTER = 180  # seconds without an open, visible window
OUTBOX = 50
EVERY_RANGE = (1, 1440)  # minutes
CAP_RANGE = (1, 2000)  # runs a day


@dataclass(frozen=True)
class Job:
    id: str
    label: str
    what: str
    every: int  # minutes
    cap: int  # runs a day
    module: Optional[str] = None


JOBS: tuple[Job, ...] = (
    Job(
        "core",
        "Briefing, reminders, approvals",
        "The daily briefing at its time, reminders you set, approvals waiting "
        "and AI budget warnings.",
        1,
        1440,
    ),
    Job(
        "store",
        "Shops",
        "Orders not shipped in time, returns, low stock, orders well above usual.",
        15,
        120,
        "store",
    ),
    Job(
        "email",
        "Email",
        "Urgent and overdue mail, possible scams, new supplier quotes.",
        10,
        200,
        "email",
    ),
    Job(
        "ops",
        "Business system",
        "Late or unconfirmed deliveries, money owed, inquiries waiting, stock.",
        15,
        120,
        "ops",
    ),
    Job(
        "markets",
        "Markets",
        "Your price lines, big daily moves, news on watchlist companies.",
        15,
        120,
        "markets",
    ),
    Job(
        "health",
        "Glucose",
        "Below or above your alerts, falling fast, no new readings, patterns.",
        5,
        400,
        "health",
    ),
    Job(
        "whatsapp",
        "WhatsApp chats",
        "Dates in imported chats that are close or passed.",
        60,
        30,
        "whatsapp",
    ),
    Job(
        "content",
        "Content",
        "Posts you planned for today.",
        60,
        30,
        "content",
    ),
    Job(
        "worker",
        "Cloud worker link",
        "Sends your chosen settings to your worker when they change, and brings "
        "back what it found while this PC was off.",
        5,
        400,
    ),
    Job(
        "integrations",
        "Service health",
        "Tells you when a connected service stops working, and when it's back. "
        "Makes no calls of its own.",
        5,
        400,
    ),
)
_BY_ID = {j.id: j for j in JOBS}


def service_name(key: str) -> str:
    if key.startswith("shopify:"):
        return f"Shopify ({key.split(':', 1)[1]})"
    if key == "ntfy":
        return "Phone notifications (ntfy)"
    for cap in integ.CATALOGUE:
        if cap.id == key or integ.MARKET_KEYS.get(cap.id) == key:
            return cap.name
    return key.title()


def covers(alert: dict) -> str:
    """'workspace:module' for an alert from a module, '' for the rest."""
    module = (alert.get("category") or "").split(".")[0]
    if module not in {j.module for j in JOBS if j.module} or not alert.get("workspace"):
        return ""
    return f"{alert['workspace']}:{module}"


class Monitor:
    def __init__(
        self,
        mgr,  # WorkspaceManager
        push=None,  # Push, or None
        clock: Callable[[], float] = time.time,
        health=integ.HEALTH,
        where: str = "pc",  # "pc" or "worker"
    ) -> None:
        self.mgr = mgr
        self.push = push
        self.clock = clock
        self.health = health
        self.where = where
        self.path = Path(mgr.home) / "monitor.json"
        self._lock = threading.RLock()
        self._outbox: list[dict] = []
        self._seen_app = 0.0
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        # "workspace:module" pairs the cloud worker pushes for, while it's
        # reachable (no double pushes); see worker.py.
        self.covered: Callable[[], set[str]] = lambda: set()
        self.link = None  # WorkerLink on the PC

    # -- state ------------------------------------------------------------------

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".monitor-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _cfg(self, data: dict, job: Job) -> dict:
        c = (data.get("jobs") or {}).get(job.id) or {}
        return {
            "enabled": bool(c.get("enabled", True)),
            "every": int(c.get("every", job.every)),
            "cap": int(c.get("cap", job.cap)),
        }

    def _today(self) -> str:
        return datetime.fromtimestamp(self.clock()).date().isoformat()

    def _active_modules(self) -> set[str]:
        out: set[str] = set()
        for ws in self.mgr.list():
            try:
                out.update(self.mgr.runtime(ws.id).active_alert_modules())
            except Exception:  # noqa: BLE001
                logger.debug("Couldn't read modules of %s", ws.id, exc_info=True)
        return out

    def _relevant(self, job: Job, active: set[str]) -> bool:
        if job.id == "worker":
            return (
                self.where == "pc" and self.link is not None and self.link.configured()
            )
        return job.module is None or job.module in active

    # -- the owner's view ---------------------------------------------------------

    def jobs(self) -> list[dict]:
        data = self._read()
        runs = data.get("runs") or {}
        active = self._active_modules()
        today = self._today()
        out = []
        for job in JOBS:
            cfg = self._cfg(data, job)
            run = runs.get(job.id) or {}
            count = run.get("count", 0) if run.get("day") == today else 0
            relevant = self._relevant(job, active)
            out.append(
                {
                    "id": job.id,
                    "label": job.label,
                    "what": job.what,
                    "module": job.module,
                    **cfg,
                    "default_every": job.every,
                    "default_cap": job.cap,
                    "relevant": relevant,
                    "runs_today": count,
                    "last": {
                        k: run.get(k)
                        for k in ("at", "ok", "error", "took_ms", "found")
                        if k in run
                    },
                    "next_at": (run.get("at", 0) + cfg["every"] * 60)
                    if cfg["enabled"] and relevant
                    else None,
                    "capped": count >= cfg["cap"],
                }
            )
        return out

    def update(
        self,
        job_id: str,
        enabled: Optional[bool] = None,
        every: Optional[int] = None,
        cap: Optional[int] = None,
    ) -> dict:
        job = _BY_ID.get(job_id)
        if job is None:
            raise KeyError(job_id)
        if every is not None and not EVERY_RANGE[0] <= int(every) <= EVERY_RANGE[1]:
            raise ValueError("Check every 1 to 1440 minutes.")
        if cap is not None and not CAP_RANGE[0] <= int(cap) <= CAP_RANGE[1]:
            raise ValueError("The daily limit is 1 to 2000 runs.")
        with self._lock:
            data = self._read()
            jobs = dict(data.get("jobs") or {})
            c = dict(jobs.get(job_id) or {})
            if enabled is not None:
                c["enabled"] = bool(enabled)
            if every is not None:
                c["every"] = int(every)
            if cap is not None:
                c["cap"] = int(cap)
            jobs[job_id] = c
            data["jobs"] = jobs
            self._write(data)
        return next(j for j in self.jobs() if j["id"] == job_id)

    def status(self) -> dict:
        return {
            "running": self.running(),
            "where": self.where,
            "tick_seconds": TICK_SECONDS,
            "app_seen_at": self._seen_app or None,
            "away": self.away(),
            "jobs": self.jobs(),
        }

    # -- running ------------------------------------------------------------------

    def _run(self, job: Job) -> list[dict]:
        if job.id == "core":
            return self.mgr.core_alerts()
        if job.id == "integrations":
            return self._integration_alerts()
        if job.id == "worker":
            return self.link.tick() if self.link is not None else []
        return self.mgr.module_alerts(job.module)

    def run_job(self, job_id: str, force: bool = False) -> list[dict]:
        """Run one job now; record it. Returns the alerts it raised."""
        job = _BY_ID[job_id]
        start = time.monotonic()
        today = self._today()
        with self._lock:
            data = self._read()
            run = dict((data.get("runs") or {}).get(job.id) or {})
            cfg = self._cfg(data, job)
            count = run.get("count", 0) if run.get("day") == today else 0
            if not force and count >= cfg["cap"]:
                return []
        error = ""
        found: list[dict] = []
        try:
            found = self._run(job)
        except Exception as exc:  # noqa: BLE001 - one job never stops the rest
            logger.warning("Background job %s failed: %s", job.id, exc)
            error = str(exc)[:300] or type(exc).__name__
        with self._lock:
            data = self._read()
            runs = dict(data.get("runs") or {})
            prev = runs.get(job.id) or {}
            runs[job.id] = {
                "at": self.clock(),
                "ok": not error,
                "error": error,
                "took_ms": int((time.monotonic() - start) * 1000),
                "found": len(found),
                "day": today,
                "count": (prev.get("count", 0) if prev.get("day") == today else 0) + 1,
            }
            data["runs"] = runs
            self._write(data)
        return found

    def due(self) -> list[str]:
        data = self._read()
        runs = data.get("runs") or {}
        now = self.clock()
        today = self._today()
        active = self._active_modules()
        out = []
        for job in JOBS:
            cfg = self._cfg(data, job)
            if not cfg["enabled"]:
                continue
            if not self._relevant(job, active):
                continue
            run = runs.get(job.id) or {}
            count = run.get("count", 0) if run.get("day") == today else 0
            if count >= cfg["cap"]:
                continue
            if now - run.get("at", 0) >= cfg["every"] * 60 - 1:
                out.append(job.id)
        return out

    def tick(self) -> list[dict]:
        """Run what's due; return the pop-ups this produced."""
        raised: list[dict] = []
        for job_id in self.due():
            raised.extend(self.run_job(job_id))
        # Always ask: pop-ups held for quiet hours come out when they end.
        pops = self.mgr.deliver(raised)
        if pops:
            self._hand_out(pops)
        return pops

    def run_now(self, job_id: str) -> dict:
        if job_id not in _BY_ID:
            raise KeyError(job_id)
        pops = self.mgr.deliver(self.run_job(job_id, force=True))
        if pops:
            self._hand_out(pops)
        return next(j for j in self.jobs() if j["id"] == job_id)

    def _hand_out(self, pops: list[dict]) -> None:
        with self._lock:
            self._outbox.extend(pops)
            self._outbox = self._outbox[-OUTBOX:]
        if self.push is None:
            return
        covered = self.covered() if self.where == "pc" else set()
        mine = [p for p in pops if covers(p) not in covered]
        try:
            self.push.deliver(mine, away=self.away())
        except Exception:  # noqa: BLE001 - phone delivery never stops the monitor
            logger.warning("Phone notification failed", exc_info=True)

    # -- the open window ---------------------------------------------------------

    def drain(self, visible: bool = True) -> list[dict]:
        """Pop-ups for the open window, once each."""
        if visible:
            self._seen_app = self.clock()
        with self._lock:
            out, self._outbox = self._outbox, []
        return out

    def away(self) -> bool:
        return self.where == "worker" or self.clock() - self._seen_app > AWAY_AFTER

    # -- service health ---------------------------------------------------------

    def _integration_alerts(self) -> list[dict]:
        out: list[dict] = []
        with self._lock:
            data = self._read()
            book = dict(data.get("integrations") or {})
            for key, h in self.health.snapshot().items():
                st = dict(book.get(key) or {"failures": 0, "streak": 0, "alerted": 0})
                new = h.failures - st.get("failures", 0)
                if new < 0:  # ALFRED restarted: counts start again
                    new = h.failures
                st["failures"] = h.failures
                name = service_name(key)
                if h.status == integ.CONNECTED:
                    if st.get("alerted"):
                        out.append(
                            {
                                "id": f"integration:back:{key}:{int(h.at)}",
                                "title": f"{name} works again",
                                "body": "The last call worked.",
                                "link": "/integrations",
                                "category": "integration.back",
                            }
                        )
                    st["streak"], st["alerted"] = 0, 0
                elif h.status != integ.LIMITED:
                    st["streak"] = st.get("streak", 0) + max(new, 0)
                    if st["streak"] >= 2 and not st.get("alerted"):
                        st["alerted"] = int(h.at)
                        out.append(
                            {
                                "id": f"integration:failing:{key}:{int(h.at)}",
                                "title": f"{name} stopped working",
                                "body": h.message or "The last calls failed.",
                                "link": "/integrations",
                                "category": "integration.failing",
                            }
                        )
                book[key] = st
            data["integrations"] = book
            self._write(data)
        return out

    # -- the thread ---------------------------------------------------------------

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running():
            return
        self._stop.clear()

        def loop() -> None:
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception:  # noqa: BLE001 - keep watching
                    logger.warning("Background check failed", exc_info=True)
                self._stop.wait(TICK_SECONDS)

        self._thread = threading.Thread(target=loop, name="alfred-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._thread = None
