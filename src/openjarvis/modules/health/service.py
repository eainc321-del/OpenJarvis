"""The owner's glucose and fitness log (Personal workspace only, ADR 0015).

Settings live in ``modules.json`` under "health"; logins and the store's key
live with the Personal workspace's other keys; readings and logs live in the
encrypted ``health.db`` (see ``store.py``).

What this never does: give doses, change anything in the Libre app or
Nightscout, or present a reading without its age.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Callable, Optional

from openjarvis.modules.health import stats
from openjarvis.modules.health.safety import ALERT_NOTE, DISCLAIMER
from openjarvis.modules.health.sources import (
    LibreLinkUp,
    Nightscout,
    SourceError,
    libreview_csv,
)
from openjarvis.modules.health.store import HealthStore

logger = logging.getLogger(__name__)

SECRET_LLU_EMAIL = "librelinkup_email"
SECRET_LLU_PASSWORD = "librelinkup_password"
SECRET_NS_TOKEN = "nightscout_token"
SOURCES = ("librelinkup", "nightscout")
SOURCE_NAMES = {
    "librelinkup": "FreeStyle Libre (LibreLinkUp)",
    "nightscout": "Nightscout",
    "libreview": "LibreView export",
}

SYNC_EVERY = 60  # seconds: LibreLinkUp is asked at most once a minute
BACK_OFF = 5 * 60  # after "too many requests"
FRESH = 10 * 60  # a reading this old is still "live"

DEFAULTS = {
    "source": "",
    "region": "",
    "patient": "",
    "ns_url": "",
    "range_low": 3.9,
    "range_high": 10.0,
    "alert_low": 3.9,
    "alert_high": 13.9,
    "alert_fall": True,
    "alert_stale": 30,  # minutes without a reading; 0 is off
    "ai": "local",  # who may read health data: "local" model only, or "cloud"
    "local_model": "",
    "tir_goal": 70,
    "sessions_goal": 0,
    "weight_goal": None,
}

PERIODS = {
    "today": None,
    "yesterday": None,
    "24h": 1,
    "7d": 7,
    "14d": 14,
    "30d": 30,
    "90d": 90,
}

LOG_KINDS = ("meal", "insulin", "exercise", "sleep", "weight", "note")
ACTIVITIES = (
    "boxing",
    "weightlifting",
    "running",
    "walking",
    "cycling",
    "football",
    "swimming",
    "other",
)


class HealthError(ValueError):
    pass


def _ago(seconds: float) -> str:
    m = int(max(0, seconds) // 60)
    if m < 1:
        return "just now"
    if m < 60:
        return f"{m} min ago"
    h = m // 60
    if h < 48:
        return f"{h} h {m % 60} min ago" if m % 60 else f"{h} h ago"
    return f"{h // 24} days ago"


def _num(value, lo: float, hi: float, what: str) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError) as exc:
        raise HealthError(f"{what} must be a number.") from exc
    if not lo <= v <= hi:
        raise HealthError(f"{what} must be between {lo:g} and {hi:g}.")
    return round(v, 1)


def _text(value, limit: int = 200) -> str:
    return " ".join(str(value or "").split())[:limit]


class HealthService:
    def __init__(
        self,
        modules,  # ModuleStore
        secrets,  # WorkspaceSecrets
        folder: Path,
        clock: Callable[[], datetime] = datetime.now,
        tz: Optional[tzinfo] = None,
        libre_factory: Callable[..., LibreLinkUp] = LibreLinkUp,
        nightscout_factory: Callable[..., Nightscout] = Nightscout,
    ) -> None:
        self.modules = modules
        self.secrets = secrets
        self.store = HealthStore(Path(folder) / "health.db", secrets)
        self.clock = clock
        self.tz = tz
        self.libre_factory = libre_factory
        self.nightscout_factory = nightscout_factory
        self._client = None
        self._client_key: tuple = ()
        self._lock = threading.RLock()
        self._last_try = 0.0
        self._last_ok = 0.0
        self._error = ""
        self._wait_until = 0.0
        self._trimmed_on = ""

    def now(self) -> float:
        return self.clock().timestamp()

    def today(self) -> date:
        return datetime.fromtimestamp(self.now(), self.tz).date()

    # -- settings ---------------------------------------------------------------

    def settings(self) -> dict:
        s = {**DEFAULTS, **self.modules.get("health")}
        return {k: s[k] for k in DEFAULTS}

    def set_settings(self, **changes) -> dict:
        s = self.settings()
        out: dict = {}
        for k, v in changes.items():
            if v is None or k not in DEFAULTS or k in ("source", "ns_url", "patient"):
                continue
            if k in ("range_low", "range_high", "alert_low", "alert_high"):
                v = _num(v, 2.0, 25.0, "Glucose levels")
            elif k == "alert_fall":
                v = bool(v)
            elif k == "alert_stale":
                v = int(_num(v, 0, 240, "Minutes without a reading") or 0)
            elif k == "ai":
                if v not in ("local", "cloud"):
                    raise HealthError("Choose local or cloud.")
            elif k == "local_model":
                v = _text(v, 80)
                if v.startswith("claude-"):
                    raise HealthError("Pick a model that runs on this PC.")
            elif k == "tir_goal":
                v = int(_num(v, 0, 100, "The time-in-range goal") or 0)
            elif k == "sessions_goal":
                v = int(_num(v, 0, 21, "Sessions a week") or 0)
            elif k == "weight_goal":
                v = _num(v, 20, 400, "The weight goal")
            elif k == "region":
                v = _text(v, 8).lower()
            out[k] = v
        merged = {**s, **out}
        stats.Range.from_mmol(merged["range_low"], merged["range_high"])  # checks
        if merged["alert_low"] >= merged["alert_high"]:
            raise HealthError("The low alert must be below the high alert.")
        self.modules.update("health", **out)
        return self.settings()

    def rng(self) -> stats.Range:
        s = self.settings()
        try:
            return stats.Range.from_mmol(s["range_low"], s["range_high"])
        except ValueError:
            return stats.Range()

    # -- connecting -------------------------------------------------------------

    def source(self) -> str:
        return self.settings()["source"]

    def connected(self) -> bool:
        s = self.settings()
        if s["source"] == "librelinkup":
            return bool(self.secrets.get_secret(SECRET_LLU_PASSWORD))
        return s["source"] == "nightscout" and bool(s["ns_url"])

    def _make_client(self):
        s = self.settings()
        if s["source"] == "librelinkup":
            key = (
                "llu",
                self.secrets.get_secret(SECRET_LLU_EMAIL),
                self.secrets.get_secret(SECRET_LLU_PASSWORD),
                s["region"],
            )
            if self._client is None or key != self._client_key:
                self._client = self.libre_factory(key[1], key[2], key[3])
                self._client_key = key
        elif s["source"] == "nightscout":
            key = ("ns", s["ns_url"], self.secrets.get_secret(SECRET_NS_TOKEN))
            if self._client is None or key != self._client_key:
                self._client = self.nightscout_factory(key[1], key[2])
                self._client_key = key
        else:
            self._client = None
        return self._client

    def connect_libre(self, email: str, password: str, region: str = "") -> dict:
        email, region = email.strip(), _text(region, 8).lower()
        if "@" not in email or not password:
            raise HealthError("Enter your LibreLinkUp email and password.")
        client = self.libre_factory(email, password, region)
        rows = client.readings()  # raises when refused
        self.secrets.set_secret(SECRET_LLU_EMAIL, email)
        self.secrets.set_secret(SECRET_LLU_PASSWORD, password)
        self.modules.update("health", source="librelinkup", region=region)
        self._client, self._client_key = None, ()
        self._record_ok("librelinkup")
        added = self.store.add_readings(rows)
        self._last_try = self._last_ok = time.monotonic()
        return {"added": added, **self.status()}

    def connect_nightscout(self, url: str, token: str) -> dict:
        client = self.nightscout_factory(url, token)
        rows = client.readings(since=self.now() - 14 * 86400, count=5000)
        self.secrets.set_secret(SECRET_NS_TOKEN, token.strip())
        self.modules.update("health", source="nightscout", ns_url=client.url)
        self._client, self._client_key = None, ()
        self._record_ok("nightscout")
        added = self.store.add_readings(rows)
        self._last_try = self._last_ok = time.monotonic()
        return {"added": added, **self.status()}

    def disconnect(self) -> dict:
        for name in (SECRET_LLU_EMAIL, SECRET_LLU_PASSWORD, SECRET_NS_TOKEN):
            self.secrets.set_secret(name, "")
        self.modules.update("health", source="", ns_url="", patient="")
        self._client, self._client_key, self._error = None, (), ""
        return self.status()

    def erase(self) -> dict:
        """Delete every reading and log (the connection stays)."""
        self.store.erase()
        return self.status()

    def import_csv(self, text: str, order: str = "") -> dict:
        if len(text) > 40_000_000:
            raise HealthError("That file is too big (over 40 MB).")
        try:
            data = libreview_csv(text, order)
        except SourceError as exc:
            raise HealthError(str(exc)) from exc
        added = self.store.add_readings(data["readings"])
        logs = 0
        for e in data["logs"]:
            e["id"] = f"lv-{e['ts']}-{e['kind']}-{e.get('insulin', '')}"
            if self.store.get_log(e["id"]) is None:
                self.store.add_log(e)
                logs += 1
        span = (
            [
                min(r["ts"] for r in data["readings"]),
                max(r["ts"] for r in data["readings"]),
            ]
            if data["readings"]
            else None
        )
        return {
            "readings": len(data["readings"]),
            "added": added,
            "logs": logs,
            "span": span,
            "order": data["order"],
            "unit": data["unit"],
        }

    # -- keeping up to date -----------------------------------------------------

    def _record_ok(self, key: str) -> None:
        from openjarvis.modules.integrations import HEALTH

        HEALTH.ok(key)
        self._error = ""

    def sync(self, force: bool = False) -> dict:
        """Fetch new readings (at most once a minute)."""
        source = self.source()
        if not self.connected():
            return {"synced": False, "added": 0}
        mono = time.monotonic()
        with self._lock:
            if not force and mono - self._last_try < SYNC_EVERY:
                return {"synced": False, "added": 0}
            if mono < self._wait_until:
                return {"synced": False, "added": 0}
            self._last_try = mono
        from openjarvis.modules.integrations import HEALTH

        try:
            client = self._make_client()
            if source == "nightscout":
                latest = self.store.latest()
                since = (latest["ts"] - 3 * 3600) if latest else self.now() - 14 * 86400
                rows = client.readings(since=since, count=5000)
            else:
                rows = client.readings(self.settings()["patient"])
        except SourceError as exc:
            msg = str(exc)
            HEALTH.failed(source, msg)
            self._error = msg
            if "too many" in msg.lower():
                self._wait_until = mono + BACK_OFF
            logger.info("Health sync failed: %s", msg)
            return {"synced": False, "added": 0, "error": msg}
        except Exception as exc:  # noqa: BLE001 - shown on the page
            msg = f"Couldn't read glucose: {exc}"
            HEALTH.failed(source, msg)
            self._error = msg
            return {"synced": False, "added": 0, "error": msg}
        HEALTH.ok(source)
        self._error = ""
        self._last_ok = mono
        added = self.store.add_readings(rows)
        day = self.today().isoformat()
        if self._trimmed_on != day:
            self.store.trim_live(self.now())
            self._trimmed_on = day
        return {"synced": True, "added": added}

    def status(self) -> dict:
        s = self.settings()
        span = self.store.span()
        return {
            "enabled": bool(self.modules.get("health").get("enabled")),
            "source": s["source"],
            "source_name": SOURCE_NAMES.get(s["source"], ""),
            "connected": self.connected(),
            "account": self.secrets.get_secret(SECRET_LLU_EMAIL)
            if s["source"] == "librelinkup"
            else s["ns_url"],
            "error": self._error,
            "readings": self.store.count(),
            "span": list(span) if span else None,
            "settings": s,
            "disclaimer": DISCLAIMER,
            "alert_note": ALERT_NOTE,
        }

    # -- now ----------------------------------------------------------------------

    def current(self) -> dict:
        """The latest reading, how old it is, and its trend. Never without age."""
        latest = self.store.latest()
        connected = self.connected()
        now = self.now()
        out: dict = {
            "connected": connected,
            "source": self.source(),
            "error": self._error,
            "disclaimer": DISCLAIMER,
        }
        if latest is None:
            out["state"] = "no_data" if connected else "not_connected"
            return out
        age = now - latest["ts"]
        recent = self.store.readings(now - 20 * 60, now + 60)
        trend = latest.get("trend") or stats.trend_from_slope(
            stats.slope(recent, latest["ts"])
        )
        if not connected:
            state = "history_only"
        elif self._error:
            state = "disconnected"
        elif age <= FRESH:
            state = "live"
        else:
            state = "stale"
        rng = self.rng()
        mg = latest["mg"]
        arrow, words = stats.TRENDS.get(trend, ("", ""))
        out.update(
            {
                "state": state,
                "value": stats.to_mmol(mg),
                "mg": mg,
                "ts": latest["ts"],
                "age_minutes": int(age // 60),
                "age_text": _ago(age),
                "trend": trend,
                "arrow": arrow,
                "trend_text": words,
                "band": "low" if mg < rng.low else "high" if mg > rng.high else "in",
                "source_name": SOURCE_NAMES.get(latest.get("source", ""), ""),
            }
        )
        return out

    def say_now(self) -> str:
        c = self.current()
        if c["state"] == "not_connected":
            return "Glucose isn't connected yet; set it up on the Health page."
        if c["state"] == "no_data":
            return "Glucose is connected but no readings have come in yet."
        bits = f"{c['value']} mmol/L"
        if c["trend_text"]:
            bits += f", {c['trend_text']}"
        text = f"Your last reading was {bits}, {c['age_text']}."
        if c["state"] in ("stale", "disconnected"):
            text += " That's not current: check your Libre app."
        return text

    # -- figures ------------------------------------------------------------------

    def period(self, name: str) -> tuple[float, float, str]:
        now = self.now()
        if name == "today":
            a, _ = stats.day_bounds(self.today(), self.tz)
            return a, now, "Today"
        if name == "yesterday":
            a, b = stats.day_bounds(self.today() - timedelta(days=1), self.tz)
            return a, b, "Yesterday"
        days = PERIODS.get(name)
        if not days:
            raise HealthError("Periods: today, yesterday, 24h, 7d, 14d, 30d, 90d.")
        label = "Last 24 hours" if days == 1 else f"Last {days} days"
        return now - days * 86400, now, label

    def summary(self, name: str = "14d") -> dict:
        a, b, label = self.period(name)
        rng = self.rng()
        s = stats.summary(self.store.readings(a, b), rng, a, b)
        prev = stats.summary(self.store.readings(a - (b - a), a), rng, a - (b - a), a)
        return {
            "period": name,
            "label": label,
            "start": a,
            "end": b,
            "stats": s,
            "previous": prev,
            "goal": self.settings()["tir_goal"],
            "note": DISCLAIMER,
        }

    def graph(self, view: str = "day", day: str = "") -> dict:
        d = date.fromisoformat(day) if day else self.today()
        rng = self.rng()
        if view == "day":
            a, b = stats.day_bounds(d, self.tz)
        elif view == "week":
            a, _ = stats.day_bounds(d - timedelta(days=6), self.tz)
            _, b = stats.day_bounds(d, self.tz)
        elif view == "overlay":
            days = [d - timedelta(days=i) for i in range(6, -1, -1)]
            a, _ = stats.day_bounds(days[0], self.tz)
            _, b = stats.day_bounds(d, self.tz)
            return {
                "view": view,
                "day": d.isoformat(),
                "days": stats.overlay(self.store.readings(a, b), days, self.tz),
                "range": [stats.to_mmol(rng.low), stats.to_mmol(rng.high)],
            }
        else:
            raise HealthError("Views: day, week or overlay.")
        rs = self.store.readings(a, b)
        scans = self.store.readings(a, b, kinds=("scan",))
        logs = self.store.logs(a, b)
        return {
            "view": view,
            "day": d.isoformat(),
            "start": a,
            "end": b,
            "points": stats.series(rs, a, b),
            "scans": stats.series(scans, a, b),
            "logs": [self._log_view(e) for e in logs],
            "range": [stats.to_mmol(rng.low), stats.to_mmol(rng.high)],
            "summary": stats.summary(rs, rng, a, min(b, self.now())),
        }

    def _days(self, n: int) -> list[date]:
        t = self.today()
        return [t - timedelta(days=i) for i in range(n - 1, -1, -1)]

    def patterns(self, days: int = 14) -> dict:
        days = max(3, min(90, int(days)))
        rng = self.rng()
        a = self.now() - days * 86400
        rs = self.store.readings(a, self.now())
        logs = self.store.logs(a, self.now())
        nights = stats.overnight(rs, rng, self._days(days), self.tz)
        meals = stats.meals(rs, logs)
        sessions = stats.exercise(rs, logs, rng)
        by_time = self._by_time_of_day(rs, rng)
        return {
            "days": days,
            "nights": nights,
            "meals": meals,
            "sessions": sessions,
            "by_activity": stats.by_activity(sessions),
            "by_time": by_time,
            "findings": _findings(nights, meals, sessions, by_time),
            "note": DISCLAIMER,
        }

    def _by_time_of_day(self, rs, rng) -> list[dict]:
        parts = (
            ("Night", 0, 6),
            ("Morning", 6, 12),
            ("Afternoon", 12, 18),
            ("Evening", 18, 24),
        )
        out = []
        for name, h0, h1 in parts:
            part = [r for r in rs if h0 <= stats.local(r[0], self.tz).hour < h1]
            s = stats.summary(part, rng) if part else None
            out.append(
                {
                    "part": name,
                    "hours": f"{h0:02d}:00–{h1 % 24:02d}:00",
                    "in_range": s["in_range"] if s else None,
                    "below": s["below"] if s else None,
                    "above": s["above"] if s else None,
                    "mean": s["mean"] if s else None,
                }
            )
        return out

    def training(self, days: int = 7) -> dict:
        days = max(1, min(90, int(days)))
        rng = self.rng()
        a = self.now() - days * 86400
        rs = self.store.readings(a - 86400, self.now())
        logs = self.store.logs(a, self.now(), "exercise")
        sessions = stats.exercise(rs, logs, rng)
        groups = stats.by_activity(sessions)
        split = stats.training_days(rs, logs, rng, self._days(days), self.tz)
        goal = self.settings()["sessions_goal"]
        lines = []
        if not logs:
            lines.append(f"No training logged in the last {days} days.")
        else:
            n = len(logs)
            lines.append(
                f"{n} session{'s' if n != 1 else ''} logged in the last {days} days"
                + (f" (goal {goal} a week)" if goal else "")
                + "."
            )
            for g in groups:
                bit = f"{g['activity'].capitalize()}: {g['sessions']} with readings"
                if g["average_change"] is not None:
                    way = "fell" if g["average_change"] < 0 else "rose"
                    bit += (
                        f"; glucose {way} {abs(g['average_change'])} mmol/L "
                        "on average during the session"
                    )
                if g["lowest_after"] is not None:
                    bit += f"; lowest in the 4 hours after: {g['lowest_after']}"
                if g["lows"]:
                    bit += f"; {g['lows']} low{'s' if g['lows'] != 1 else ''}"
                lines.append(bit + ".")
            t, r = split["training"], split["rest"]
            if t["in_range"] is not None and r["in_range"] is not None:
                lines.append(
                    f"Time in range was {t['in_range']:.0f}% on training days "
                    f"({t['days']}) and {r['in_range']:.0f}% on other days "
                    f"({r['days']})."
                )
            missing = [s for s in sessions if not s["has_data"]]
            if missing:
                lines.append(
                    f"{len(missing)} session{'s' if len(missing) != 1 else ''} "
                    "had no readings to compare."
                )
        return {
            "days": days,
            "sessions": [{**s, **self._when(s["ts"])} for s in sessions],
            "by_activity": groups,
            "days_split": split,
            "text": " ".join(lines),
            "note": DISCLAIMER,
        }

    def _when(self, ts: float) -> dict:
        t = stats.local(ts, self.tz)
        return {"day": t.date().isoformat(), "time": t.strftime("%H:%M")}

    # -- reports ------------------------------------------------------------------

    def report(self, kind: str = "weekly") -> dict:
        span = {"daily": ("yesterday", 1), "weekly": ("7d", 7), "monthly": ("30d", 30)}
        if kind not in span:
            raise HealthError("Reports are daily, weekly or monthly.")
        period, days = span[kind]
        summ = self.summary(period)
        s, prev = summ["stats"], summ["previous"]
        a, b = summ["start"], summ["end"]
        logs = self.store.logs(a, b)
        counts = {k: sum(1 for e in logs if e.get("kind") == k) for k in LOG_KINDS}
        pats = self.patterns(max(days, 3))
        train = self.training(days)
        lines: list[str] = []
        if s is None:
            lines.append(f"{summ['label']}: no readings.")
        else:
            lines.append(_stats_sentence(summ["label"], s, summ["goal"]))
            if prev and kind != "daily":
                diff = round(s["in_range"] - prev["in_range"], 1)
                if abs(diff) >= 1:
                    way = "up" if diff > 0 else "down"
                    lines.append(
                        f"Time in range is {way} {abs(diff):.0f} points on the "
                        "period before."
                    )
            if s.get("coverage", 100) < 70:
                lines.append(
                    f"Readings cover only {s['coverage']:.0f}% of the time, so "
                    "treat these figures with care."
                )
        lines += pats["findings"][:4]
        if counts["exercise"]:
            lines.append(train["text"])
        weights = [e for e in logs if e.get("kind") == "weight"]
        if weights:
            last = max(weights, key=lambda e: e["ts"])
            lines.append(f"Last weight logged: {last['kg']} kg.")
        return {
            "kind": kind,
            "label": summ["label"],
            "stats": s,
            "previous": prev,
            "logged": counts,
            "findings": pats["findings"],
            "training": train["text"],
            "text": " ".join(lines),
            "note": DISCLAIMER,
        }

    def briefing(self, kind: str = "morning") -> str:
        """One or two sentences for the morning, evening or weekly briefing."""
        if not self.connected() and self.store.count() == 0:
            return ""
        rng = self.rng()
        bits: list[str] = []
        if kind == "morning":
            a, _ = stats.day_bounds(self.today(), self.tz)
            night = [
                n
                for n in stats.overnight(
                    self.store.readings(a, a + 6 * 3600), rng, [self.today()], self.tz
                )
            ]
            if night:
                n = night[0]
                bits.append(
                    f"Overnight you ranged {n['lowest']} to {n['highest']} mmol/L"
                    + (
                        f", with {n['lows']} low{'s' if n['lows'] != 1 else ''} "
                        f"(from {', '.join(n['low_at'])})"
                        if n["lows"]
                        else ", no lows"
                    )
                    + "."
                )
            if self.connected():
                bits.append(self.say_now())
        elif kind == "evening":
            s = self.summary("today")["stats"]
            if s:
                bits.append(
                    f"Today so far: {s['in_range']:.0f}% in range, average "
                    f"{s['mean']} mmol/L, {s['below']:.0f}% below."
                )
            a, _ = stats.day_bounds(self.today(), self.tz)
            done = self.store.logs(a, self.now(), "exercise")
            if done:
                names = ", ".join(e.get("activity") or "exercise" for e in done)
                bits.append(f"Training logged: {names}.")
        else:
            r = self.report("weekly")
            if r["stats"]:
                bits.append(_stats_sentence("This week", r["stats"], None))
            if r["logged"]["exercise"]:
                bits.append(self.training(7)["text"])
        return " ".join(bits)

    # -- the log --------------------------------------------------------------------

    def _log_view(self, e: dict) -> dict:
        return {**e, **self._when(e["ts"])}

    def logs(self, days: int = 7, kind: str = "") -> list[dict]:
        days = max(1, min(365, int(days)))
        a = self.now() - days * 86400
        return [
            self._log_view(e)
            for e in reversed(self.store.logs(a, self.now() + 600, kind))
        ]

    def _parse_when(self, when) -> int:
        now = self.now()
        if when in (None, ""):
            return int(now)
        if isinstance(when, (int, float)):
            ts = float(when)
        else:
            text = str(when).strip()
            try:
                if len(text) <= 5 and ":" in text:  # "18:30" today
                    h, m = (int(x) for x in text.split(":"))
                    dt = datetime.combine(
                        self.today(), datetime.min.time(), self.tz
                    ).replace(hour=h, minute=m)
                else:
                    dt = datetime.fromisoformat(text)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=self.tz) if self.tz else dt.astimezone()
                ts = dt.timestamp()
            except ValueError as exc:
                raise HealthError(
                    "Give the time like 18:30 or 2026-12-17T18:30."
                ) from exc
        if ts > now + 300:
            raise HealthError("That time is in the future.")
        if ts < now - 365 * 86400:
            raise HealthError("That's more than a year ago.")
        return int(ts)

    def add_log(self, kind: str, when=None, **fields) -> dict:
        if kind not in LOG_KINDS:
            raise HealthError("Log a meal, insulin, exercise, sleep, weight or a note.")
        entry: dict = {"kind": kind, "ts": self._parse_when(when), "source": "you"}
        text = _text(fields.get("text"))
        if kind == "meal":
            entry["carbs"] = _num(fields.get("carbs"), 0, 500, "Carbs (grams)")
            if not text and entry["carbs"] is None:
                raise HealthError("Say what you ate or how many carbs.")
        elif kind == "insulin":
            units = _num(fields.get("units"), 0, 100, "Units")
            if units is None:
                raise HealthError("How many units did you take?")
            entry["units"] = units
            what = str(fields.get("insulin") or "rapid").lower()
            entry["insulin"] = what if what in ("rapid", "long", "other") else "other"
        elif kind == "exercise":
            act = _text(fields.get("activity"), 40).lower() or "other"
            entry["activity"] = act
            entry["minutes"] = int(_num(fields.get("minutes"), 1, 600, "Minutes") or 60)
            intensity = str(fields.get("intensity") or "").lower()
            if intensity in ("low", "medium", "high"):
                entry["intensity"] = intensity
        elif kind == "sleep":
            hours = _num(fields.get("hours"), 0, 24, "Hours of sleep")
            if hours is None:
                raise HealthError("How many hours did you sleep?")
            entry["hours"] = hours
            quality = _num(fields.get("quality"), 1, 5, "Sleep quality (1–5)")
            if quality is not None:
                entry["quality"] = int(quality)
        elif kind == "weight":
            kg = _num(fields.get("kg"), 20, 400, "Weight (kg)")
            if kg is None:
                raise HealthError("What did you weigh, in kg?")
            entry["kg"] = kg
        elif kind == "note" and not text:
            raise HealthError("What should the note say?")
        if text:
            entry["text"] = text
        return self._log_view(self.store.add_log(entry))

    def delete_log(self, lid: str) -> bool:
        return self.store.delete_log(lid)

    # -- alerts -------------------------------------------------------------------

    def alerts(self) -> list[dict]:
        """Reading alerts, plus repeating patterns (checked at most hourly)."""
        out = self._reading_alerts()
        if out is None:
            return []
        return out + self._pattern_alerts()

    def _pattern_alerts(self) -> list[dict]:
        """A pattern that keeps coming back: overnight lows, lows with training.

        Counts only, no values; the stored text says to open Health.
        """
        now = self.now()
        cached = getattr(self, "_patterns_cache", None)
        if cached and now - cached[0] < 3600:
            return cached[1]
        out: list[dict] = []
        week = self.today().isocalendar()
        tag = f"{week[0]}-W{week[1]:02d}"
        stored = "Open Health → Patterns. " + ALERT_NOTE
        try:
            nights = self.patterns(7)["nights"]
            low_nights = [n for n in nights if n["lows"]]
            if len(low_nights) >= 3:
                out.append(
                    {
                        "id": f"health:pattern:nights:{tag}",
                        "title": "Overnight lows keep coming back",
                        "body": f"Lows on {len(low_nights)} of the last "
                        f"{len(nights)} nights. Open Health for the times. "
                        f"{ALERT_NOTE}",
                        "stored_body": stored,
                        "link": "/my-health",
                        "category": "health.pattern",
                    }
                )
            sessions = self.patterns(14)["sessions"]
            with_lows = [x for x in sessions if x["lows_during"] or x["lows_after"]]
            if len(with_lows) >= 2:
                out.append(
                    {
                        "id": f"health:pattern:training:{tag}",
                        "title": "Lows with training, more than once",
                        "body": f"Lows during or after {len(with_lows)} training "
                        f"sessions in the last 14 days. {ALERT_NOTE}",
                        "stored_body": stored,
                        "link": "/my-health",
                        "category": "health.pattern",
                    }
                )
        except Exception:  # noqa: BLE001 - patterns are a bonus, never block alerts
            logger.debug("Pattern check failed", exc_info=True)
        self._patterns_cache = (now, out)
        return out

    def _reading_alerts(self) -> Optional[list[dict]]:
        """The owner's own thresholds, fast falls and missing data.

        Each is raised once per episode (the notification centre also drops
        repeats within a day). Values are left out of what is stored: the
        pop-up shows them, the saved list says to open Health.
        """
        if not self.connected():
            return None
        self.sync()
        s = self.settings()
        latest = self.store.latest()
        if latest is None:
            return []
        now = self.now()
        age = now - latest["ts"]
        out: list[dict] = []
        stored = "Open Health for the reading. " + ALERT_NOTE
        if s["alert_stale"] and age > s["alert_stale"] * 60:
            out.append(
                {
                    "id": f"health:stale:{latest['ts']}",
                    "title": "No new glucose readings",
                    "body": f"The last one was {_ago(age)}. Check your sensor and "
                    f"phone. {ALERT_NOTE}",
                    "link": "/my-health",
                }
            )
        if age > FRESH:
            return out  # never alert on an old reading
        recent = self.store.readings(now - 3 * 3600, now + 60)
        low, high = stats.to_mg(s["alert_low"]), stats.to_mg(s["alert_high"])
        value = stats.to_mmol(latest["mg"])
        if latest["mg"] < low:
            start = _episode_start(recent, lambda v: v < low)
            out.append(
                {
                    "id": f"health:low:{start}",
                    "title": f"Glucose low: {value} mmol/L",
                    "body": f"Below your {s['alert_low']} alert, {_ago(age)}. "
                    f"{ALERT_NOTE}",
                    "stored_body": stored,
                    "link": "/my-health",
                }
            )
        elif latest["mg"] > high:
            start = _episode_start(recent, lambda v: v > high)
            out.append(
                {
                    "id": f"health:high:{start}",
                    "title": f"Glucose high: {value} mmol/L",
                    "body": f"Above your {s['alert_high']} alert, {_ago(age)}. "
                    f"{ALERT_NOTE}",
                    "stored_body": stored,
                    "link": "/my-health",
                }
            )
        if s["alert_fall"]:
            per_min = stats.slope(recent, latest["ts"])
            fast = latest.get("trend") == "falling_fast" or (
                per_min is not None and per_min <= -2
            )
            if fast:
                block = latest["ts"] // 1800 * 1800  # one per half hour at most
                out.append(
                    {
                        "id": f"health:fall:{block}",
                        "title": f"Glucose falling fast: {value} mmol/L",
                        "body": f"Falling quickly, {_ago(age)}. {ALERT_NOTE}",
                        "stored_body": stored,
                        "link": "/my-health",
                    }
                )
        return out


def _episode_start(rs, test) -> int:
    """When the current run of readings matching ``test`` began."""
    start = rs[-1][0] if rs else 0
    for ts, mg in reversed(rs):
        if not test(mg):
            break
        start = ts
    return start


def _stats_sentence(label: str, s: dict, goal: Optional[int]) -> str:
    text = (
        f"{label}: {s['in_range']:.0f}% in range"
        + (f" (goal {goal}%)" if goal else "")
        + f", {s['below']:.0f}% below and {s['above']:.0f}% above; "
        f"average {s['mean']} mmol/L, GMI {s['gmi']}%, variability (CV) "
        f"{s['cv']:.0f}%."
    )
    return text


def _findings(nights, meals, sessions, by_time) -> list[str]:
    """Plain facts from the patterns (no advice)."""
    out: list[str] = []
    if nights:
        low_nights = [n for n in nights if n["lows"]]
        if low_nights:
            times = sorted(t for n in low_nights for t in n["low_at"])
            out.append(
                f"Overnight lows on {len(low_nights)} of {len(nights)} nights"
                + (f", starting between {times[0]} and {times[-1]}" if times else "")
                + "."
            )
        high_nights = [n for n in nights if n["highs"]]
        if high_nights:
            out.append(
                f"Overnight highs on {len(high_nights)} of {len(nights)} nights."
            )
    if meals:
        rises = [m["rise"] for m in meals]
        avg = round(sum(rises) / len(rises), 1)
        peaks = sorted(m["minutes_to_peak"] for m in meals)
        out.append(
            f"After {len(meals)} logged meal{'s' if len(meals) != 1 else ''}, "
            f"glucose rose {avg} mmol/L on average, peaking after about "
            f"{peaks[len(peaks) // 2]} minutes."
        )
        big = [m for m in meals if m["rise"] >= 5]
        if big:
            out.append(
                f"{len(big)} meal{'s' if len(big) != 1 else ''} rose 5 mmol/L or more."
            )
    with_lows = [s for s in sessions if s["lows_during"] or s["lows_after"]]
    if with_lows:
        acts = sorted({s["activity"] for s in with_lows})
        out.append(
            f"Lows during or after {len(with_lows)} training "
            f"session{'s' if len(with_lows) != 1 else ''} ({', '.join(acts)})."
        )
    worst = [b for b in by_time if b["below"] is not None]
    if worst:
        w = max(worst, key=lambda b: b["below"])
        if w["below"] >= 4:
            out.append(
                f"Most time below range is in the {w['part'].lower()} "
                f"({w['below']:.0f}% of {w['hours']})."
            )
        h = max(worst, key=lambda b: b["above"])
        if h["above"] >= 25:
            out.append(
                f"Most time above range is in the {h['part'].lower()} "
                f"({h['above']:.0f}% of {h['hours']})."
            )
    return out
