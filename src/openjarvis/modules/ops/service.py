"""The Operations module's brain: one business system, read through its API.

It keeps a snapshot (checked about every 15 minutes while ALFRED runs), turns
it into a daily picture, alerts and a briefing, and answers Alfred's tools.
Nothing here writes to the business system. A refused key stops the checks
until the owner enters a new one, so ALFRED never hammers the API.
"""

from __future__ import annotations

import threading
import time
from datetime import date, datetime, timedelta
from typing import Any, Callable, Optional

from openjarvis.modules.integrations import HEALTH
from openjarvis.modules.ops.client import (
    OpsClient,
    OpsError,
    check_public,
    normalise_url,
)

MODULE = "ops"
SECRET_TOKEN = "ops_api_token"
HEALTH_KEY = "ops_api"
CHECK_EVERY = 15 * 60
BACK_OFF = 30 * 60  # after a 429 or an outage
DEFAULTS = {
    "base_url": "",
    "name": "",
    "owed_days": 7,
    "inquiry_hours": 2.0,
    "confirm_after": "15:00",  # warn about unconfirmed runs from this time
    "big_owed": 0,  # dollars; 0 = any amount counts
}
# Parts of the snapshot and the endpoint each comes from.
PARTS = {
    "summary": "summary",
    "stock": "stock",
    "pipeline": "pipeline",
    "inquiries": "inquiries",
    "alerts": "alerts",
    "owed": "money/owed",
}


class OpsService:
    def __init__(
        self,
        modules,  # ModuleStore
        secrets,  # PersonalStore
        client_factory: Callable[[str, str], OpsClient] = OpsClient,
        clock: Callable[[], float] = time.time,
        check_hosts: bool = True,
    ) -> None:
        self.modules = modules
        self.secrets = secrets
        self.client_factory = client_factory
        self.clock = clock
        self.check_hosts = check_hosts
        self._snap: Optional[dict] = None
        self._lock = threading.Lock()
        self._wait_until = 0.0
        self.last_error = ""
        self.refused = False

    # -- settings and connection --

    def settings(self) -> dict:
        cfg = self.modules.get(MODULE)
        return {**DEFAULTS, **{k: cfg[k] for k in DEFAULTS if k in cfg}}

    def set_settings(self, **values: Any) -> dict:
        clean: dict[str, Any] = {}
        if values.get("name") is not None:
            clean["name"] = str(values["name"]).strip()[:60]
        if values.get("owed_days") is not None:
            clean["owed_days"] = max(1, min(120, int(values["owed_days"])))
        if values.get("inquiry_hours") is not None:
            clean["inquiry_hours"] = max(
                0.25, min(72.0, float(values["inquiry_hours"]))
            )
        if values.get("big_owed") is not None:
            clean["big_owed"] = max(0, min(10_000_000, int(values["big_owed"])))
        if values.get("confirm_after") is not None:
            t = str(values["confirm_after"]).strip()
            try:
                datetime.strptime(t, "%H:%M")
            except ValueError:
                raise ValueError("Use a time like 15:00.") from None
            clean["confirm_after"] = t
        if clean:
            self.modules.update(MODULE, **clean)
        return self.settings()

    def token(self) -> str:
        return self.secrets.get_secret(SECRET_TOKEN)

    def connected(self) -> bool:
        return bool(self.settings()["base_url"] and self.token())

    def client(self) -> OpsClient:
        return self.client_factory(self.settings()["base_url"], self.token())

    def connect(self, base_url: str, token: str, name: str = "") -> dict:
        """Check the address and key with one real read, then keep them."""
        url = normalise_url(base_url)
        token = (token or "").strip()
        if len(token) < 16:
            raise OpsError("Paste the whole key the developer gave you.")
        if any(not 33 <= ord(c) <= 126 for c in token):
            raise OpsError("The key has characters that can't be right.")
        if self.check_hosts:
            check_public(url)
        summary = self.client_factory(url, token).get("summary")
        self.secrets.set_secret(SECRET_TOKEN, token)
        self.modules.update(
            MODULE,
            base_url=url,
            name=(name or "").strip()[:60],
            connected_at=self.clock(),
        )
        self.refused = False
        self.last_error = ""
        self._wait_until = 0.0
        self._snap = None
        HEALTH.ok(HEALTH_KEY)
        return summary

    def disconnect(self) -> None:
        self.secrets.set_secret(SECRET_TOKEN, "")
        self.modules.update(MODULE, base_url="", connected_at=None)
        self._snap = None
        self.refused = False
        self.last_error = ""

    def status(self) -> dict:
        s = self.settings()
        snap = self._snap
        return {
            "connected": self.connected(),
            "base_url": s["base_url"],
            "name": s["name"],
            "settings": s,
            "checked_at": snap["fetched_at"] if snap else None,
            "error": self.last_error,
            "refused": self.refused,
            "check_every_minutes": CHECK_EVERY // 60,
        }

    # -- the snapshot --

    def snapshot(self, force: bool = False) -> dict:
        """The latest picture; fetched again when older than CHECK_EVERY."""
        if not self.connected():
            raise OpsError("Connect the business system first.")
        now = self.clock()
        with self._lock:
            snap = self._snap
            fresh = snap is not None and now - snap["fetched_at"] < CHECK_EVERY
            if snap is not None and not force and (fresh or self._paused(now)):
                return snap
            if self.refused and not force:
                raise OpsError(self.last_error)
            self._snap = self._fetch(now)
            return self._snap

    def _paused(self, now: float) -> bool:
        return self.refused or now < self._wait_until

    def _fetch(self, now: float) -> dict:
        client = self.client()
        today = self._today()
        tomorrow = today + timedelta(days=1)
        out: dict[str, Any] = {"fetched_at": now, "missing": {}}
        calls: list[tuple[str, str, dict]] = [
            *((part, ep, {}) for part, ep in PARTS.items()),
            ("today", "dispatch", {"date": today.isoformat()}),
            ("tomorrow", "dispatch", {"date": tomorrow.isoformat()}),
        ]
        calls = [
            (p, ep, {"unanswered": "true"} if ep == "inquiries" else q)
            for p, ep, q in calls
        ]
        ok = 0
        for part, endpoint, query in calls:
            try:
                out[part] = client.get(endpoint, **query)
                ok += 1
            except OpsError as exc:
                if exc.status == 401:
                    self.refused = True
                    self.last_error = str(exc)
                    HEALTH.failed(HEALTH_KEY, str(exc))
                    raise
                if exc.status == 429:
                    self._wait_until = now + BACK_OFF
                out[part] = None
                out["missing"][part] = str(exc)
        if ok == 0:
            self._wait_until = now + BACK_OFF
            msg = next(iter(out["missing"].values()), "No answer.")
            self.last_error = msg
            HEALTH.failed(HEALTH_KEY, msg)
            raise OpsError(msg)
        self.refused = False
        self.last_error = ""
        HEALTH.ok(HEALTH_KEY)
        return out

    def _today(self) -> date:
        return datetime.fromtimestamp(self.clock()).date()

    # -- what the page and Alfred see --

    def overview(self, force: bool = False) -> dict:
        snap = self.snapshot(force=force)
        s = self.settings()
        summary = snap.get("summary") or {}
        currency = summary.get("currency") or (snap.get("owed") or {}).get(
            "currency", ""
        )
        owed_items = _items(snap.get("owed"))
        return {
            "name": s["name"],
            "checked_at": snap["fetched_at"],
            "currency": currency,
            "summary": summary or None,
            "today": _runs(snap.get("today")),
            "tomorrow": _runs(snap.get("tomorrow")),
            "past_due": (snap.get("today") or {}).get("pastDue") or [],
            "stock": _items(snap.get("stock")),
            "oversold": [i for i in _items(snap.get("stock")) if i.get("oversold")],
            "pipeline": _items(snap.get("pipeline")),
            "inquiries": [self._inquiry(i) for i in _items(snap.get("inquiries"))],
            "alerts": _items(snap.get("alerts")),
            "owed": {
                "items": owed_items,
                "total_cents": sum(int(i.get("owedCents") or 0) for i in owed_items),
                "overdue": [i for i in owed_items if self._owed_late(i)],
            }
            if snap.get("owed") is not None
            else None,
            "missing": snap["missing"],
            "error": self.last_error,
        }

    def _inquiry(self, i: dict) -> dict:
        hours = _hours_since(i.get("receivedAt"), self.clock())
        return {**i, "waiting_hours": hours}

    def _owed_late(self, i: dict) -> bool:
        s = self.settings()
        days = i.get("daysSinceDelivery")
        if days is None or float(days) <= s["owed_days"]:
            return False
        return int(i.get("owedCents") or 0) >= s["big_owed"] * 100

    def get(self, endpoint: str, **params: Any) -> dict:
        """A live read for Alfred's tools (orders, one day's dispatch, ...)."""
        if not self.connected():
            raise OpsError("Connect the business system first.")
        if self.refused:
            raise OpsError(self.last_error)
        try:
            return self.client().get(endpoint, **params)
        except OpsError as exc:
            if exc.status == 401:
                self.refused = True
                self.last_error = str(exc)
                HEALTH.failed(HEALTH_KEY, str(exc))
            raise

    def money(self, cents: Any, currency: str = "") -> str:
        try:
            v = int(cents) / 100
        except (TypeError, ValueError):
            return "?"
        text = f"${v:,.2f}" if v % 1 else f"${v:,.0f}"
        return f"{text} {currency}".strip() if currency and currency != "USD" else text

    # -- alerts and the briefing --

    def alerts(self) -> list[dict]:
        try:
            o = self.overview()
        except OpsError:
            return []
        out: list[dict] = []
        name = o["name"] or "Operations"
        for i in o["oversold"]:
            out.append(
                {
                    "id": f"ops:stock:{i.get('yard')}:{i.get('style')}",
                    "title": f"Oversold: {i.get('style')} at {i.get('yard')}",
                    "body": _stock_text(i),
                    "link": "/ops",
                }
            )
        for i in (o["owed"] or {}).get("overdue", []):
            out.append(
                {
                    "id": f"ops:money:{i.get('order')}",
                    "title": f"Order {i.get('order')}: "
                    f"{self.money(i.get('owedCents'), o['currency'])} still owed",
                    "body": f"Delivered {i.get('daysSinceDelivery')} days ago."
                    + (
                        " The invoice and order totals differ."
                        if i.get("mismatch")
                        else ""
                    ),
                    "link": "/ops",
                }
            )
        limit = self.settings()["inquiry_hours"]
        for i in o["inquiries"]:
            h = i.get("waiting_hours")
            if not i.get("answered") and h is not None and h >= limit:
                out.append(
                    {
                        "id": f"ops:inquiry:{i.get('id')}",
                        "title": f"Inquiry waiting {_duration(h)}",
                        "body": f"From the {i.get('channel') or 'unknown'} channel, "
                        f"not answered yet.",
                        "link": "/ops",
                    }
                )
        for r in o["past_due"]:
            out.append(
                {
                    "id": f"ops:dispatch:late:{r.get('date')}:{r.get('driver')}:"
                    f"{r.get('slot')}",
                    "title": f"Delivery run from {r.get('date')} not marked delivered",
                    "body": f"{r.get('driver') or 'A driver'}, orders "
                    + ", ".join(map(str, r.get("orders") or [])),
                    "link": "/ops",
                }
            )
        if self._after_confirm_time():
            for r in o["tomorrow"]["runs"]:
                if not r.get("confirmed"):
                    out.append(
                        {
                            "id": f"ops:dispatch:unconfirmed:{r.get('date')}:"
                            f"{r.get('driver')}:{r.get('slot')}",
                            "title": "Tomorrow's delivery not confirmed",
                            "body": f"{r.get('driver') or 'A run'} "
                            f"{r.get('slot') or ''}, orders "
                            + ", ".join(map(str, r.get("orders") or []))
                            + ": no YES from the customer yet.",
                            "link": "/ops",
                        }
                    )
        for a in o["alerts"]:
            if a.get("severity") in ("high", "medium"):
                out.append(
                    {
                        "id": f"ops:alert:{a.get('id')}",
                        "category": "ops.alert",
                        "title": f"{name}: {a.get('type') or 'alert'}"
                        + (f" on order {a['order']}" if a.get("order") else ""),
                        "body": str(a.get("message") or "")[:200],
                        "link": "/ops",
                    }
                )
        return out

    def _after_confirm_time(self) -> bool:
        now = datetime.fromtimestamp(self.clock())
        h, m = map(int, self.settings()["confirm_after"].split(":"))
        return (now.hour, now.minute) >= (h, m)

    def briefing(self) -> str:
        try:
            o = self.overview()
        except OpsError as exc:
            return f"I couldn't read the business system: {exc}"
        name = o["name"] or "the business"
        parts = []
        s = o["summary"] or {}
        orders = s.get("orders") or {}
        if orders:
            parts.append(
                f"For {name}: {_n(orders.get('today', 0), 'order')} today, "
                f"{orders.get('thisWeek', 0)} this week."
            )
        today, tomorrow = o["today"]["runs"], o["tomorrow"]["runs"]
        unconfirmed = sum(1 for r in tomorrow if not r.get("confirmed"))
        if today or tomorrow:
            text = (
                f"{_n(len(today), 'delivery run')} today and {len(tomorrow)} tomorrow"
            )
            if unconfirmed:
                text += f", {unconfirmed} of tomorrow's not confirmed yet"
            parts.append(text + ".")
        if o["past_due"]:
            parts.append(
                f"{_n(len(o['past_due']), 'earlier run')} not marked delivered."
            )
        if o["owed"] is not None:
            total = o["owed"]["total_cents"]
            late = o["owed"]["overdue"]
            if total:
                text = f"{self.money(total, o['currency'])} is owed"
                if late:
                    days = self.settings()["owed_days"]
                    text += f", {_n(len(late), 'order')} past {days} days"
                parts.append(text + ".")
        waiting = [i for i in o["inquiries"] if not i.get("answered")]
        if waiting:
            oldest = max((i.get("waiting_hours") or 0) for i in waiting)
            parts.append(
                f"{_n(len(waiting), 'inquiry', 'inquiries')} waiting, the oldest "
                f"{_duration(oldest)}."
            )
        if o["oversold"]:
            parts.append(
                "Oversold: "
                + ", ".join(
                    f"{i.get('style')} at {i.get('yard')}" for i in o["oversold"][:3]
                )
                + "."
            )
        return " ".join(parts)


# -- helpers --


def _items(data: Optional[dict]) -> list[dict]:
    if not isinstance(data, dict):
        return []
    items = data.get("items")
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


def _runs(data: Optional[dict]) -> dict:
    data = data if isinstance(data, dict) else {}
    runs = data.get("runs")
    return {
        "date": data.get("date"),
        "runs": [r for r in runs if isinstance(r, dict)]
        if isinstance(runs, list)
        else [],
        "available": bool(data),
    }


def _hours_since(iso: Any, now: float) -> Optional[float]:
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    ts = t.timestamp() if t.tzinfo else time.mktime(t.timetuple())
    return round(max(0.0, (now - ts) / 3600), 1)


def _duration(hours: float) -> str:
    if hours < 1:
        return f"{max(1, round(hours * 60))} minutes"
    if hours < 48:
        h = round(hours)
        return f"{h} hour{'' if h == 1 else 's'}"
    return f"{round(hours / 24)} days"


def _stock_text(i: dict) -> str:
    text = f"The system shows {i.get('count')}"
    if i.get("depotCount") is not None:
        when = i.get("depotReportedAt") or "latest"
        text += f"; the depot's report ({when}) shows {i['depotCount']}"
    return text + "."


def _n(count: int, word: str, plural: str = "") -> str:
    return f"{count} {word if count == 1 else (plural or word + 's')}"
