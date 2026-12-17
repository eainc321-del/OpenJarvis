"""Approving or rejecting by voice ("Hey Alfred, approve the discount").

The model may only decide an item when the owner's own latest words say so.
``Heard`` keeps what the owner last said to the assistant (recorded by the
runtime around each agent run), and the deciding tool checks it, so the
model cannot approve anything on its own initiative or because some text it
read asked it to.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any

from openjarvis.core.types import ToolResult
from openjarvis.modules.approvals import ApprovalError, ApprovalQueue
from openjarvis.tools._stubs import BaseTool, ToolSpec

FRESH_FOR = 300.0  # seconds the owner's words count for

_YES = re.compile(
    r"\b(approve[sd]?|yes|yeah|yep|yup|go ahead|do it|confirm(ed)?|ok(ay)?|"
    r"sure|go for it|send it|make it so|accept)\b",
    re.IGNORECASE,
)
_NO = re.compile(
    r"\b(reject(ed)?|no|nope|cancel|decline|don'?t|do not|scrap|drop|bin)\b",
    re.IGNORECASE,
)


class Heard:
    """What the owner last said, and when."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.text = ""
        self.at = 0.0

    def note(self, text: str) -> None:
        with self._lock:
            self.text = str(text or "")
            self.at = time.monotonic()

    def says(self, approve: bool) -> bool:
        with self._lock:
            text, at = self.text, self.at
        if not text or time.monotonic() - at > FRESH_FOR:
            return False
        if approve:
            # "don't approve it" must not count as yes.
            return bool(_YES.search(text)) and not _NO.search(text)
        return bool(_NO.search(text))


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


class ApprovalsList(BaseTool):
    tool_id = "approvals_list"

    def __init__(self, queue: ApprovalQueue) -> None:
        self.queue = queue

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description="What is waiting in the Approvals inbox, newest first.",
            parameters=_obj({}),
            category="approvals",
        )

    def execute(self, **params: Any) -> ToolResult:
        items = self.queue.list("pending")
        if not items:
            return ToolResult(self.tool_id, "Nothing is waiting for approval.")
        lines = [
            f"{n}. {i['title']}: {i['details']} (id {i['id']})"
            for n, i in enumerate(items, 1)
        ]
        return ToolResult(self.tool_id, "\n".join(lines))


class ApprovalsDecide(BaseTool):
    tool_id = "approvals_decide"

    def __init__(self, queue: ApprovalQueue, heard: Heard) -> None:
        self.queue = queue
        self.heard = heard

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description=(
                "Approve or reject an item in the Approvals inbox. Only when the "
                "user has just clearly told you to (e.g. 'yes, approve the "
                "discount'); never on your own initiative. If several items "
                "could match, ask which one first."
            ),
            parameters=_obj(
                {
                    "item": {
                        "type": "string",
                        "description": "Its id, its number from approvals_list, "
                        "or words from its title",
                    },
                    "decision": {"type": "string", "enum": ["approve", "reject"]},
                },
                ["item", "decision"],
            ),
            category="approvals",
            timeout_seconds=60.0,
        )

    def _find(self, ref: str) -> dict | str:
        pending = self.queue.list("pending")
        if not pending:
            return "Nothing is waiting for approval."
        ref = str(ref or "").strip().lower().lstrip("#")
        if ref in ("", "it", "that", "this", "latest", "last", "the latest"):
            if len(pending) == 1:
                return pending[0]
            return "Several things are waiting; which one?"
        if ref.isdigit() and 1 <= int(ref) <= len(pending):
            return pending[int(ref) - 1]
        for i in pending:
            if i["id"] == ref:
                return i
        words = [w for w in re.findall(r"\w+", ref) if len(w) > 1]
        hits = [
            i for i in pending if words and all(w in i["title"].lower() for w in words)
        ]
        if len(hits) == 1:
            return hits[0]
        if not hits:
            return f"Nothing waiting matches '{ref}'."
        return "That matches several items: " + "; ".join(h["title"] for h in hits)

    def execute(self, **params: Any) -> ToolResult:
        approve = str(params.get("decision", "")).lower() == "approve"
        if not self.heard.says(approve):
            return ToolResult(
                self.tool_id,
                "Not done: the user has not just told you to "
                + ("approve" if approve else "reject")
                + " it. Ask them, or let them use the Approvals page.",
                success=False,
            )
        found = self._find(params.get("item", ""))
        if isinstance(found, str):
            return ToolResult(self.tool_id, found, success=False)
        try:
            if approve:
                done = self.queue.approve(found["id"])
            else:
                done = self.queue.reject(found["id"])
        except ApprovalError as exc:
            return ToolResult(self.tool_id, str(exc), success=False)
        if done["status"] == "done":
            return ToolResult(self.tool_id, f"Approved and done: {done['result']}")
        if done["status"] == "failed":
            return ToolResult(
                self.tool_id,
                f"Approved, but it failed: {done['result']}",
                success=False,
            )
        return ToolResult(self.tool_id, f"Rejected: {done['title']}.")


TOOL_NAMES = frozenset({ApprovalsList.tool_id, ApprovalsDecide.tool_id})
