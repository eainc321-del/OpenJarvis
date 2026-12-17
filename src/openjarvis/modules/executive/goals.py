"""Goals and priorities by horizon, from "right now" to long-term."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

from openjarvis.modules.executive.jsonfile import JsonFile

HORIZONS = (
    "immediate",
    "today",
    "tomorrow",
    "week",
    "month",
    "quarter",
    "year",
    "long_term",
)
HORIZON_LABEL = {
    "immediate": "Right now",
    "today": "Today",
    "tomorrow": "Tomorrow",
    "week": "This week",
    "month": "This month",
    "quarter": "This quarter",
    "year": "This year",
    "long_term": "Long-term",
}
STATUSES = ("open", "done", "dropped")
MAX_GOALS = 500


def _clean(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not text:
        raise ValueError("Say what the goal is.")
    if len(text) > limit:
        raise ValueError(f"Keep it under {limit} characters.")
    return text


def _valid_date(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("Use a date like 2026-12-31.") from None
    return value


class GoalBook:
    """``<home>/executive/goals.json``. Each goal belongs to one workspace."""

    def __init__(self, path: Path, clock: Callable[[], datetime] = datetime.now):
        self.file = JsonFile(path, [])
        self.clock = clock

    def _today(self) -> date:
        return self.clock().date()

    def _view(self, g: dict) -> dict:
        """Add what the goal means today: due today, overdue, done today."""
        g = dict(g)
        today = self._today().isoformat()
        due = g.get("due") or ""
        g["label"] = HORIZON_LABEL.get(g["horizon"], g["horizon"])
        g["overdue"] = bool(g["status"] == "open" and due and due < today)
        g["due_today"] = bool(g["status"] == "open" and due == today)
        # "Tomorrow" goals become today's when tomorrow comes.
        if g["horizon"] == "tomorrow" and due and due <= today:
            g["label"] = "Today" if due == today else "Overdue"
        return g

    def list(
        self, workspaces: Optional[set[str]] = None, status: Optional[str] = "open"
    ) -> list[dict]:
        items = [
            self._view(g)
            for g in self.file.read()
            if (workspaces is None or g["workspace"] in workspaces)
            and (status is None or g["status"] == status)
        ]
        order = {h: n for n, h in enumerate(HORIZONS)}
        items.sort(
            key=lambda g: (
                not g["overdue"],
                order.get(g["horizon"], 99),
                g.get("due") or "9999",
                g["created_at"],
            )
        )
        return items

    def get(self, goal_id: str) -> dict:
        for g in self.file.read():
            if g["id"] == goal_id:
                return self._view(g)
        raise KeyError(goal_id)

    def add(
        self,
        title: str,
        horizon: str = "week",
        workspace: str = "personal",
        notes: str = "",
        due: str = "",
    ) -> dict:
        if horizon not in HORIZONS:
            raise ValueError(f"Horizon must be one of: {', '.join(HORIZONS)}.")
        due = _valid_date(due)
        today = self._today()
        if not due and horizon == "today":
            due = today.isoformat()
        if not due and horizon == "tomorrow":
            due = (today + timedelta(days=1)).isoformat()
        now = self.clock().timestamp()
        goal = {
            "id": uuid.uuid4().hex[:10],
            "title": _clean(title, 200),
            "horizon": horizon,
            "workspace": workspace,
            "notes": str(notes or "").strip()[:1000],
            "due": due,
            "status": "open",
            "created_at": now,
            "updated_at": now,
            "done_at": None,
        }
        with self.file.lock:
            items = self.file.read()
            if len([g for g in items if g["status"] == "open"]) >= MAX_GOALS:
                raise ValueError("That's a lot of open goals; close some first.")
            items.append(goal)
            self.file.write(items)
        return self._view(goal)

    def update(self, goal_id: str, **changes) -> dict:
        with self.file.lock:
            items = self.file.read()
            for g in items:
                if g["id"] != goal_id:
                    continue
                if "title" in changes and changes["title"] is not None:
                    g["title"] = _clean(changes["title"], 200)
                if "notes" in changes and changes["notes"] is not None:
                    g["notes"] = str(changes["notes"]).strip()[:1000]
                if "due" in changes and changes["due"] is not None:
                    g["due"] = _valid_date(changes["due"])
                if changes.get("horizon"):
                    if changes["horizon"] not in HORIZONS:
                        raise ValueError("Unknown horizon.")
                    g["horizon"] = changes["horizon"]
                    if g["horizon"] == "today" and not changes.get("due"):
                        g["due"] = self._today().isoformat()
                    if g["horizon"] == "tomorrow" and not changes.get("due"):
                        g["due"] = (self._today() + timedelta(days=1)).isoformat()
                if changes.get("status"):
                    if changes["status"] not in STATUSES:
                        raise ValueError("Status is open, done or dropped.")
                    g["status"] = changes["status"]
                    g["done_at"] = (
                        self.clock().timestamp() if g["status"] == "done" else None
                    )
                g["updated_at"] = self.clock().timestamp()
                self.file.write(items)
                return self._view(g)
        raise KeyError(goal_id)

    def delete(self, goal_id: str) -> None:
        with self.file.lock:
            items = self.file.read()
            kept = [g for g in items if g["id"] != goal_id]
            if len(kept) == len(items):
                raise KeyError(goal_id)
            self.file.write(kept)

    def done_since(self, since: float, workspaces: Optional[set[str]] = None):
        return [
            self._view(g)
            for g in self.file.read()
            if g["status"] == "done"
            and (g.get("done_at") or 0) >= since
            and (workspaces is None or g["workspace"] in workspaces)
        ]

    def forget_workspace(self, workspace: str) -> None:
        with self.file.lock:
            self.file.write(
                [g for g in self.file.read() if g["workspace"] != workspace]
            )
