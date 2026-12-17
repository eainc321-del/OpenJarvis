"""The approvals inbox: anything that changes the outside world waits here.

Alfred proposes (``propose``); the owner approves, rejects, edits or
postpones; only an approved item runs, through the handler its module
registered on this inbox for its kind. Each workspace has its own inbox
(``approvals.json`` in the workspace folder), so one workspace's approvals
can only ever act on that workspace's connections.

Every proposal says what will happen and why, what could go wrong, what it
costs and whether it can be undone, so the owner decides with the facts.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

# function(params) -> short result text for the owner
Executor = Callable[[dict], str]

KEEP_DONE = 200  # finished items kept for the history list
EXPIRE_AFTER = 7 * 24 * 3600  # unanswered proposals lapse after a week
MAX_POSTPONE = 30 * 24 * 3600
FIELD_TYPES = ("money", "number", "integer", "text")


class ApprovalError(RuntimeError):
    pass


@dataclass(frozen=True)
class Editable:
    """A parameter the owner may change before approving."""

    name: str
    label: str
    type: str = "text"  # one of FIELD_TYPES
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    max_length: int = 120

    def coerce(self, value: Any) -> Any:
        if self.type == "text":
            text = str(value or "").strip()
            if len(text) > self.max_length:
                raise ApprovalError(f"{self.label} is too long.")
            return text
        try:
            num = float(value)
        except (TypeError, ValueError):
            raise ApprovalError(f"{self.label} must be a number.") from None
        if num != num or num in (float("inf"), float("-inf")):
            raise ApprovalError(f"{self.label} must be a number.")
        if self.minimum is not None and num < self.minimum:
            raise ApprovalError(f"{self.label} must be at least {self.minimum:g}.")
        if self.maximum is not None and num > self.maximum:
            raise ApprovalError(f"{self.label} must be at most {self.maximum:g}.")
        if self.type == "integer":
            if num != int(num):
                raise ApprovalError(f"{self.label} must be a whole number.")
            return int(num)
        if self.type == "money":
            return f"{num:.2f}"
        return num

    def describe(self) -> dict:
        return {
            "name": self.name,
            "label": self.label,
            "type": self.type,
            "minimum": self.minimum,
            "maximum": self.maximum,
        }


# Rebuilds a proposal's wording (title, details, outcome, risks, cost, undo)
# from its parameters, so an edited proposal never shows the old values.
Describer = Callable[[dict], dict]
TEXT_FIELDS = ("title", "details", "outcome", "risks", "cost", "undo")


@dataclass
class Handler:
    run: Executor
    editable: tuple[Editable, ...] = field(default_factory=tuple)
    describe: Optional[Describer] = None


class ApprovalQueue:
    def __init__(
        self, path: Optional[Path] = None, clock: Callable[[], float] = time.time
    ) -> None:
        if path is None:
            from openjarvis.core.paths import get_config_dir

            path = get_config_dir() / "approvals.json"
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.Lock()
        self._handlers: dict[str, Handler] = {}

    def register(
        self,
        kind: str,
        run: Executor,
        editable: tuple[Editable, ...] = (),
        describe: Optional[Describer] = None,
    ) -> None:
        """Say what carries out ``kind`` on this inbox, and what may be edited."""
        self._handlers[kind] = Handler(run, tuple(editable), describe)

    # -- storage ---------------------------------------------------------------

    def _read(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _write(self, items: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".approvals-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(items, f, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    # -- API -------------------------------------------------------------------

    def propose(
        self,
        module: str,
        kind: str,
        title: str,
        details: str,
        params: dict[str, Any],
        *,
        reason: str = "",
        outcome: str = "",
        risks: str = "",
        cost: str = "",
        reversible: Optional[bool] = None,
        undo: str = "",
        private_note: str = "",
    ) -> dict:
        if kind not in self._handlers:
            raise ApprovalError(f"Nothing can carry out '{kind}'.")
        item = {
            "id": uuid.uuid4().hex[:10],
            "module": module,
            "kind": kind,
            "title": title,
            "details": details,
            "params": params,
            "reason": reason,
            "outcome": outcome,
            "risks": risks,
            "cost": cost,
            # True, False, or None when it depends; ``undo`` says how.
            "reversible": reversible,
            "undo": undo,
            "status": "pending",
            "created_at": self.clock(),
            "decided_at": None,
            "postponed_until": None,
            "edits": [],
            "result": "",
        }
        if private_note:
            # Details (e.g. an email's text) are shown while it waits, and
            # replaced by this note once it's decided or lapses.
            item["private_note"] = private_note
        with self._lock:
            items = self._read()
            # The same proposal twice (e.g. asked again) replaces the old one.
            items = [
                i
                for i in items
                if not (
                    i["status"] == "pending"
                    and i["kind"] == kind
                    and i["params"] == params
                )
            ]
            items.append(item)
            self._write(items)
        return item

    def list(self, status: Optional[str] = None) -> list[dict]:
        with self._lock:
            items = self._expire(self._read())
        items.sort(key=lambda i: i["created_at"], reverse=True)
        out = [i for i in items if status is None or i["status"] == status]
        for i in out:
            handler = self._handlers.get(i["kind"])
            i["editable"] = (
                [e.describe() for e in handler.editable]
                if handler and i["status"] in ("pending", "postponed")
                else []
            )
        return out

    def pending_count(self) -> int:
        return len(self.list("pending"))

    def _expire(self, items: list[dict]) -> list[dict]:
        """Lapse old proposals; bring postponed ones back when their time comes."""
        now = self.clock()
        changed = False
        for i in items:
            if i["status"] == "postponed" and now >= (i.get("postponed_until") or 0):
                # Back in the inbox, with a fresh week to answer.
                i.update(status="pending", created_at=now, postponed_until=None)
                changed = True
            if i["status"] == "pending" and now - i["created_at"] > EXPIRE_AFTER:
                i.update(status="expired", decided_at=now)
                _scrub(i)
                changed = True
        if changed:
            self._write(items)
        return items

    def has(self, item_id: str) -> bool:
        return any(i["id"] == item_id for i in self._read())

    def _take(self, item_id: str, allow_postponed: bool = True) -> dict:
        items = self._expire(self._read())
        for i in items:
            if i["id"] == item_id:
                ok = ("pending", "postponed") if allow_postponed else ("pending",)
                if i["status"] not in ok:
                    raise ApprovalError(f"That was already {i['status']}.")
                return i
        raise ApprovalError("No such approval.")

    def _save(self, item: dict) -> dict:
        _scrub(item)
        items = [i if i["id"] != item["id"] else item for i in self._read()]
        done = [i for i in items if i["status"] != "pending"]
        if len(done) > KEEP_DONE:
            drop = {
                i["id"]
                for i in sorted(done, key=lambda i: i["created_at"])[:-KEEP_DONE]
            }
            items = [i for i in items if i["id"] not in drop]
        self._write(items)
        return item

    def reject(self, item_id: str) -> dict:
        with self._lock:
            item = self._take(item_id)
            item.update(status="rejected", decided_at=self.clock())
            return self._save(item)

    def postpone(self, item_id: str, until: float) -> dict:
        """Hide it until ``until`` (a timestamp); then it is back in the inbox."""
        now = self.clock()
        if not now < until <= now + MAX_POSTPONE:
            raise ApprovalError("Postpone to a time in the next 30 days.")
        with self._lock:
            item = self._take(item_id)
            item.update(status="postponed", postponed_until=until)
            return self._save(item)

    def modify(self, item_id: str, changes: dict[str, Any]) -> dict:
        """Change editable parameters before approving. The change is recorded."""
        if not changes:
            raise ApprovalError("Nothing to change.")
        with self._lock:
            item = self._take(item_id)
            handler = self._handlers.get(item["kind"])
            fields = {e.name: e for e in (handler.editable if handler else ())}
            unknown = [k for k in changes if k not in fields]
            if unknown:
                raise ApprovalError(f"Can't change {', '.join(sorted(unknown))}.")
            params = dict(item["params"])
            notes = []
            for name, value in changes.items():
                f = fields[name]
                new = f.coerce(value)
                if params.get(name) != new:
                    notes.append(f"{f.label}: {params.get(name)} → {new}")
                    params[name] = new
            if not notes:
                return item
            item["params"] = params
            if handler and handler.describe:
                try:
                    text = handler.describe(params) or {}
                except Exception:  # noqa: BLE001 - the edit note still says it
                    text = {}
                item.update({k: v for k, v in text.items() if k in TEXT_FIELDS})
            item["edits"] = [
                *item.get("edits", []),
                {"at": self.clock(), "notes": notes},
            ]
            return self._save(item)

    def approve(self, item_id: str) -> dict:
        """Approve and carry it out. Failures are recorded, not raised."""
        with self._lock:
            item = self._take(item_id)
            handler = self._handlers.get(item["kind"])
            if handler is None:
                raise ApprovalError(f"Nothing can carry out '{item['kind']}' now.")
            item.update(status="running", decided_at=self.clock())
            self._save(item)
        try:
            result = handler.run(item["params"])
            item.update(status="done", result=result or "Done.")
        except Exception as exc:  # noqa: BLE001 - shown to the owner
            logger.warning("Approved action %s failed: %s", item["kind"], exc)
            item.update(status="failed", result=str(exc) or exc.__class__.__name__)
        with self._lock:
            return self._save(item)


def _scrub(item: dict) -> None:
    """A private item keeps its details only while it waits."""
    note = item.get("private_note")
    if note and item.get("status") not in ("pending", "postponed", "running"):
        item["details"] = note
