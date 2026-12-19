"""The notifications centre: what pops up, when, and what just waits in the list.

Modules raise *alerts* (a late order, a price crossing a line, approvals
waiting). Every alert gets a category, and the owner chooses a priority per
category:

- critical: pops up, even in quiet hours and past the daily limit;
- high / medium: pops up, but waits until quiet hours end and counts
  towards the daily limit;
- info: goes into the list (bell) without a pop-up;
- daily / weekly: kept for the briefings only (not shown on its own);
- off: dropped.

The same alert pops up at most once a day. Everything is kept in
``notifications.json`` in the ALFRED home folder (the last 300).
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

PRIORITIES = ("critical", "high", "medium", "info", "daily", "weekly", "off")
POPS = ("critical", "high", "medium")
LISTED = ("critical", "high", "medium", "info")
KEEP = 300
REPEAT_AFTER = timedelta(hours=24)
DEFAULT_CAP = 20


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    default: str
    module: str


CATEGORIES: tuple[Category, ...] = (
    Category("approvals", "Approvals waiting", "high", "core"),
    Category("briefing", "Briefings (morning, evening, weekly)", "high", "core"),
    Category("budget", "AI budget warnings", "high", "core"),
    Category("integration.failing", "A service stopped working", "high", "core"),
    Category("integration.back", "A service works again", "info", "core"),
    Category("store.late", "Orders not shipped in time", "high", "store"),
    Category("store.return", "Return requests", "medium", "store"),
    Category("store.low", "Low stock", "medium", "store"),
    Category("store.spike", "Orders well above usual", "medium", "store"),
    Category("email.urgent", "Urgent emails", "high", "email"),
    Category("email.overdue", "Emails waiting too long", "high", "email"),
    Category("email.suspicious", "Possible scam emails", "medium", "email"),
    Category("email.quote", "New supplier quotes", "medium", "email"),
    Category("ops.stock", "Oversold stock", "high", "ops"),
    Category("ops.money", "Money owed too long", "high", "ops"),
    Category("ops.inquiry", "Inquiries waiting too long", "high", "ops"),
    Category("ops.dispatch", "Deliveries late or not confirmed", "high", "ops"),
    Category("ops.alert", "Alerts from your business system", "medium", "ops"),
    Category("markets.rule", "Your price alerts", "high", "markets"),
    Category("markets.move", "Big daily moves", "medium", "markets"),
    Category("markets.news", "News on your watchlist", "info", "markets"),
    Category(
        "health.low", "Glucose below your alert (backup to Libre)", "critical", "health"
    ),
    Category(
        "health.fall", "Glucose falling fast (backup to Libre)", "critical", "health"
    ),
    Category("health.high", "Glucose above your alert", "high", "health"),
    Category("health.stale", "No new glucose readings", "medium", "health"),
    Category("health.pattern", "Glucose patterns that repeat", "medium", "health"),
)
_BY_ID = {c.id: c for c in CATEGORIES}


def label_of(category: str) -> str:
    c = _BY_ID.get(category)
    return c.label if c else "An alert"


def category_of(alert: dict) -> str:
    """'store:late:123' -> 'store.late'; 'approvals:2' -> 'approvals'."""
    if alert.get("category"):
        return alert["category"]
    if alert.get("kind") == "briefing":
        return "briefing"
    parts = str(alert.get("id", "")).split(":")
    if parts[0] == "ws" and len(parts) > 2:
        parts = parts[2:]  # workspace prefix
    two = ".".join(parts[:2])
    if two in _BY_ID:
        return two
    return parts[0] if parts[0] in _BY_ID else "other"


def _minutes(hhmm: str) -> int:
    h, m = (int(x) for x in hhmm.split(":"))
    return h * 60 + m


def valid_time(value: str) -> bool:
    try:
        datetime.strptime(value, "%H:%M")
    except (TypeError, ValueError):
        return False
    return len(value) == 5


class NotificationCenter:
    def __init__(
        self, path: Path, clock: Callable[[], datetime] = datetime.now
    ) -> None:
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.Lock()

    # -- storage --------------------------------------------------------------

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".notify-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    # -- settings -------------------------------------------------------------

    def settings(self) -> dict:
        s = self._read().get("settings") or {}
        quiet = s.get("quiet") or {}
        chosen = s.get("categories") or {}
        return {
            "quiet": {
                "enabled": bool(quiet.get("enabled", False)),
                "start": quiet.get("start", "22:00"),
                "end": quiet.get("end", "07:00"),
            },
            "daily_cap": int(s.get("daily_cap", DEFAULT_CAP)),
            "categories": [
                {
                    "id": c.id,
                    "label": c.label,
                    "module": c.module,
                    "default": c.default,
                    "priority": chosen.get(c.id, c.default),
                }
                for c in CATEGORIES
            ],
        }

    def update_settings(
        self,
        quiet: Optional[dict] = None,
        daily_cap: Optional[int] = None,
        categories: Optional[dict[str, str]] = None,
    ) -> dict:
        with self._lock:
            data = self._read()
            s = dict(data.get("settings") or {})
            if quiet is not None:
                q = {**(s.get("quiet") or {}), **quiet}
                for key in ("start", "end"):
                    if key in q and not valid_time(q[key]):
                        raise ValueError("Use times like 22:00.")
                s["quiet"] = {
                    "enabled": bool(q.get("enabled", False)),
                    "start": q.get("start", "22:00"),
                    "end": q.get("end", "07:00"),
                }
            if daily_cap is not None:
                if not 0 <= int(daily_cap) <= 500:
                    raise ValueError("The daily limit is 0 to 500.")
                s["daily_cap"] = int(daily_cap)
            if categories:
                chosen = dict(s.get("categories") or {})
                for cid, pr in categories.items():
                    if cid not in _BY_ID:
                        raise ValueError(f"Unknown category {cid}.")
                    if pr not in PRIORITIES:
                        raise ValueError(f"Unknown priority {pr}.")
                    chosen[cid] = pr
                s["categories"] = chosen
            data["settings"] = s
            self._write(data)
        return self.settings()

    def priority(self, category: str) -> str:
        chosen = (self._read().get("settings") or {}).get("categories") or {}
        c = _BY_ID.get(category)
        return chosen.get(category) or (c.default if c else "medium")

    def in_quiet_hours(self, now: Optional[datetime] = None) -> bool:
        q = self.settings()["quiet"]
        if not q["enabled"]:
            return False
        now = now or self.clock()
        t = now.hour * 60 + now.minute
        start, end = _minutes(q["start"]), _minutes(q["end"])
        if start == end:
            return False
        return start <= t < end if start < end else t >= start or t < end

    # -- alerts in, pop-ups out -----------------------------------------------

    def ingest(self, alerts: list[dict]) -> list[dict]:
        """Record new alerts; return the ones to pop up now."""
        now = self.clock()
        quiet = self.in_quiet_hours(now)
        cap = self.settings()["daily_cap"]
        today = now.date().isoformat()
        with self._lock:
            data = self._read()
            items: list[dict] = list(data.get("items") or [])
            seen: dict[str, str] = dict(data.get("seen") or {})
            popped_today = sum(
                1
                for i in items
                if i.get("popped_at", "").startswith(today)
                and i["priority"] != "critical"
            )
            # Forget alerts seen more than a day ago, so they can come back.
            cutoff = (now - REPEAT_AFTER).isoformat()
            seen = {k: v for k, v in seen.items() if v > cutoff}
            # Alerts with a "stored_body" (health) keep their figures out of
            # the file: the pop-up shows the real text, the list the stored one.
            shown: dict[str, str] = {}
            for alert in alerts:
                if alert["id"] in seen:
                    continue
                seen[alert["id"]] = now.isoformat()
                cat = category_of(alert)
                pr = self.priority(cat)
                if pr == "off":
                    continue
                alert = dict(alert)
                if "stored_body" in alert:
                    shown[alert["id"]] = alert.get("body", "")
                    alert["body"] = alert.pop("stored_body")
                    alert["private"] = True  # never in full on a phone
                items.append(
                    {
                        **alert,
                        "category": cat,
                        "priority": pr,
                        "at": now.isoformat(),
                        "read": False,
                        # Pop-ups owed: shown when allowed (quiet hours, limit).
                        "pending_pop": pr in POPS,
                        "popped_at": "",
                    }
                )
            pops: list[dict] = []
            for item in items:
                if not item.get("pending_pop"):
                    continue
                critical = item["priority"] == "critical"
                if not critical and quiet:
                    continue
                if not critical and popped_today >= cap:
                    item["pending_pop"] = False  # stays in the list only
                    continue
                item["pending_pop"] = False
                item["popped_at"] = now.isoformat()
                if not critical:
                    popped_today += 1
                pops.append(
                    {**item, "body": shown[item["id"]]} if item["id"] in shown else item
                )
            data["items"] = items[-KEEP:]
            data["seen"] = seen
            self._write(data)
        return [_public(i) for i in pops]

    def record(self, items: list[dict], via: str = "") -> int:
        """Add alerts raised elsewhere (the cloud worker) to the list only.

        They already reached the phone, so they don't pop up again here, and
        the same alert raised on this PC later isn't shown twice.
        """
        now = self.clock()
        added = 0
        with self._lock:
            data = self._read()
            have = {i["id"] for i in data.get("items") or []}
            seen: dict[str, str] = dict(data.get("seen") or {})
            out: list[dict] = list(data.get("items") or [])
            for item in items:
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                seen[item["id"]] = now.isoformat()
                if item["id"] in have:
                    continue
                keep = {k: v for k, v in item.items() if k in _KEEP_FIELDS}
                keep.update(
                    {
                        "category": category_of(item),
                        "read": False,
                        "pending_pop": False,
                        "popped_at": item.get("popped_at", ""),
                        "via": via,
                    }
                )
                keep.setdefault("priority", self.priority(keep["category"]))
                keep.setdefault("at", now.isoformat())
                out.append(keep)
                have.add(item["id"])
                added += 1
            out.sort(key=lambda i: i.get("at", ""))
            data["items"] = out[-KEEP:]
            data["seen"] = seen
            self._write(data)
        return added

    def since(self, after: str = "", limit: int = 200) -> list[dict]:
        """Items recorded after an ISO time (for the worker to hand back)."""
        items = [i for i in self._read().get("items") or [] if i.get("at", "") > after]
        return [_public(i) for i in items[-limit:]]

    # -- the list -------------------------------------------------------------

    def list(self, limit: int = 100, include_briefing_only: bool = False) -> list[dict]:
        items = self._read().get("items") or []
        shown = [i for i in items if include_briefing_only or i["priority"] in LISTED]
        return [_public(i) for i in reversed(shown[-limit:])]

    def held_for_briefing(self, which: str = "daily") -> list[dict]:
        """Alerts set to 'daily' or 'weekly': material for the briefings."""
        return [
            _public(i)
            for i in self._read().get("items") or []
            if i["priority"] == which and not i.get("read")
        ]

    def unread(self) -> int:
        return sum(
            1
            for i in self._read().get("items") or []
            if not i.get("read") and i["priority"] in LISTED
        )

    def mark_read(
        self, ids: Optional[list[str]] = None, category: Optional[str] = None
    ) -> int:
        with self._lock:
            data = self._read()
            n = 0
            for i in data.get("items") or []:
                if i.get("read"):
                    continue
                if category is not None and i.get("category") != category:
                    continue
                if ids is None or i["id"] in ids:
                    i["read"] = True
                    n += 1
            self._write(data)
        return n


_KEEP_FIELDS = (
    "id",
    "title",
    "body",
    "link",
    "kind",
    "priority",
    "at",
    "workspace",
    "workspace_name",
    "private",
)


def _public(item: dict) -> dict:
    return {k: v for k, v in item.items() if k != "pending_pop"}
