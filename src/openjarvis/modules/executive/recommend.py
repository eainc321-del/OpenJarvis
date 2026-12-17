"""Recommendations in one fixed shape, so every one can be checked.

Each recommendation says what to do and why, the evidence (each piece with
its source), benefit, risks, cost, time, urgency, confidence, alternatives,
what would need approval, and next steps. Facts and assumptions are kept
apart. They are kept per workspace and the owner marks each one taken or
dismissed; nothing is carried out from here (actions still go through the
Approvals inbox).
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from openjarvis.modules.executive.jsonfile import JsonFile

LEVELS = ("low", "medium", "high")
STATUSES = ("open", "taken", "dismissed")
MAX_KEPT = 300
TEXT = 600
LIST = 8

FIELDS = {
    "action": "What to do, in one sentence.",
    "reasoning": "Why, in two or three sentences.",
    "benefit": "What it should gain.",
    "risks": "What could go wrong.",
    "cost": "Money it would cost (or 'none').",
    "time": "Owner's time it would take.",
    "approvals": "What would need the owner's approval before it happens.",
}
LISTS = {
    "evidence": "Facts behind it: each 'fact (source, date)'. Only what a tool "
    "returned or the owner said; never invented figures.",
    "assumptions": "What you assumed but did not check.",
    "alternatives": "Other options, one line each.",
    "next_steps": "Concrete next steps.",
}


class RecommendationBook:
    def __init__(self, path: Path, clock: Callable[[], datetime]) -> None:
        self.file = JsonFile(path, [])
        self.clock = clock

    def list(self, status: str | None = "open") -> list[dict]:
        items = self.file.read()
        if status:
            items = [i for i in items if i.get("status") == status]
        return sorted(items, key=lambda i: -i["created_at"])

    def add(self, fields: dict[str, Any], workspace: str) -> dict:
        rec: dict[str, Any] = {}
        for k in FIELDS:
            rec[k] = _text(fields.get(k))
        if not rec["action"]:
            raise ValueError("A recommendation needs an action.")
        if not rec["reasoning"]:
            raise ValueError("Say why (reasoning).")
        for k in LISTS:
            rec[k] = _list(fields.get(k))
        if not rec["evidence"]:
            raise ValueError(
                "Give the evidence (facts with their sources). If there are no "
                "checked facts, say it's an idea rather than a recommendation."
            )
        for k in ("urgency", "confidence"):
            v = str(fields.get(k) or "medium").lower().strip()
            rec[k] = v if v in LEVELS else "medium"
        rec.update(
            id=uuid.uuid4().hex[:10],
            workspace=workspace,
            status="open",
            created_at=time.time(),
            decided_at=None,
        )
        with self.file.lock:
            items = self.file.read()
            items.append(rec)
            if len(items) > MAX_KEPT:
                items.sort(key=lambda i: (i["status"] == "open", i["created_at"]))
                items = items[-MAX_KEPT:]
            self.file.write(items)
        return rec

    def decide(self, rec_id: str, status: str) -> dict:
        if status not in STATUSES:
            raise ValueError("Use open, taken or dismissed.")
        with self.file.lock:
            items = self.file.read()
            for i in items:
                if i["id"] == rec_id:
                    i["status"] = status
                    i["decided_at"] = None if status == "open" else time.time()
                    self.file.write(items)
                    return i
        raise KeyError(rec_id)

    def delete(self, rec_id: str) -> None:
        with self.file.lock:
            items = self.file.read()
            kept = [i for i in items if i["id"] != rec_id]
            if len(kept) == len(items):
                raise KeyError(rec_id)
            self.file.write(kept)


def schema() -> dict:
    props: dict[str, Any] = {
        k: {"type": "string", "description": d} for k, d in FIELDS.items()
    }
    for k, d in LISTS.items():
        props[k] = {"type": "array", "items": {"type": "string"}, "description": d}
    props["urgency"] = {"type": "string", "enum": list(LEVELS)}
    props["confidence"] = {
        "type": "string",
        "enum": list(LEVELS),
        "description": "How sure, given the evidence.",
    }
    return {
        "type": "object",
        "properties": props,
        "required": ["action", "reasoning", "evidence", "urgency", "confidence"],
    }


def as_text(rec: dict) -> str:
    def bullets(xs: list[str]) -> str:
        return "; ".join(xs) if xs else "none given"

    return (
        f"Recommendation: {rec['action']}\n"
        f"Why: {rec['reasoning']}\n"
        f"Evidence (facts): {bullets(rec['evidence'])}\n"
        f"Assumptions: {bullets(rec['assumptions'])}\n"
        f"Benefit: {rec['benefit'] or '-'} | Risks: {rec['risks'] or '-'}\n"
        f"Cost: {rec['cost'] or '-'} | Time: {rec['time'] or '-'} | "
        f"Urgency: {rec['urgency']} | Confidence: {rec['confidence']}\n"
        f"Alternatives: {bullets(rec['alternatives'])}\n"
        f"Needs approval: {rec['approvals'] or 'nothing'}\n"
        f"Next steps: {bullets(rec['next_steps'])}"
    )


def _text(v: Any) -> str:
    return " ".join(str(v or "").split())[:TEXT]


def _list(v: Any) -> list[str]:
    if isinstance(v, str):
        v = [p for p in v.replace("\n", ";").split(";")]
    if not isinstance(v, list):
        return []
    return [t for t in (_text(x) for x in v) if t][:LIST]
