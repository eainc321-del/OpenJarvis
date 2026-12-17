"""The approvals inbox: anything that changes the outside world waits here.

Alfred proposes (``propose``), the owner approves or rejects, and only an
approved item runs, through the executor its module registered for its kind.
Kept in ``approvals.json`` in the config folder.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

# kind -> function(params) -> short result text for the owner
Executor = Callable[[dict], str]
_EXECUTORS: dict[str, Executor] = {}

KEEP_DONE = 200  # finished items kept for the history list
EXPIRE_AFTER = 7 * 24 * 3600  # unanswered proposals lapse after a week


def register_executor(kind: str, fn: Executor) -> None:
    _EXECUTORS[kind] = fn


class ApprovalError(RuntimeError):
    pass


class ApprovalQueue:
    def __init__(self, path: Optional[Path] = None) -> None:
        if path is None:
            from openjarvis.core.paths import get_config_dir

            path = get_config_dir() / "approvals.json"
        self.path = Path(path)
        self._lock = threading.Lock()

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
    ) -> dict:
        if kind not in _EXECUTORS:
            raise ApprovalError(f"Nothing can carry out '{kind}'.")
        item = {
            "id": uuid.uuid4().hex[:10],
            "module": module,
            "kind": kind,
            "title": title,
            "details": details,
            "params": params,
            "status": "pending",
            "created_at": time.time(),
            "decided_at": None,
            "result": "",
        }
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
        return [i for i in items if status is None or i["status"] == status]

    def pending_count(self) -> int:
        return len(self.list("pending"))

    def _expire(self, items: list[dict]) -> list[dict]:
        now = time.time()
        changed = False
        for i in items:
            if i["status"] == "pending" and now - i["created_at"] > EXPIRE_AFTER:
                i.update(status="expired", decided_at=now)
                changed = True
        if changed:
            self._write(items)
        return items

    def _take(self, item_id: str) -> dict:
        items = self._read()
        for i in items:
            if i["id"] == item_id:
                if i["status"] != "pending":
                    raise ApprovalError(f"That was already {i['status']}.")
                return i
        raise ApprovalError("No such approval.")

    def _save(self, item: dict) -> dict:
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
            item.update(status="rejected", decided_at=time.time())
            return self._save(item)

    def approve(self, item_id: str) -> dict:
        """Approve and carry it out. Failures are recorded, not raised."""
        with self._lock:
            item = self._take(item_id)
            item.update(status="running", decided_at=time.time())
            self._save(item)
        try:
            result = _EXECUTORS[item["kind"]](item["params"])
            item.update(status="done", result=result or "Done.")
        except Exception as exc:  # noqa: BLE001 - shown to the owner
            logger.warning("Approved action %s failed: %s", item["kind"], exc)
            item.update(status="failed", result=str(exc) or exc.__class__.__name__)
        with self._lock:
            return self._save(item)
