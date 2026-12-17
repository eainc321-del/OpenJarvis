"""What the owner asked ALFRED to remember, one book per workspace.

Saved only when the owner asks ("remember that…") or types it on the Memory
page. Each entry keeps where it came from and when. Deleting is real: the
entry is gone from the file. Keys, passwords and card numbers are refused.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from openjarvis.modules.executive.jsonfile import JsonFile

KINDS = ("fact", "preference", "decision", "person", "note")
KIND_LABEL = {
    "fact": "Fact",
    "preference": "Preference",
    "decision": "Decision",
    "person": "Person",
    "note": "Note",
}
MAX_ITEMS = 2000
MAX_TEXT = 1000
PROMPT_ITEMS = 40
PROMPT_CHARS = 3000

# Keys upstream's scanner doesn't know, plus anything that looks like one.
_EXTRA_SECRETS = (
    r"shp(?:at|ss|ca|pa)_[A-Fa-f0-9]{20,}",  # Shopify tokens and secrets
    r"\b(?:xi|el)[-_]?[A-Za-z0-9]{30,}\b",  # ElevenLabs-style keys
    r"\b(?=[A-Za-z0-9_\-]{32,}\b)(?=\S*\d)(?=\S*[A-Za-z])[A-Za-z0-9_\-]{32,}\b",
    r"(?i)\b(?:password|passcode|pin|api[ _-]?key|secret|token)\b\s*(?:is|:|=)\s*\S+",
)
_BLOCKED_PII = ("credit_card", "ssn", "iban")


class MemoryRefused(ValueError):
    pass


def check_text(text: str) -> None:
    """Refuse keys, passwords and card numbers: they don't belong in memory."""
    for pattern in _EXTRA_SECRETS:
        if re.search(pattern, text):
            raise MemoryRefused(
                "That looks like a key or password. Keys belong in Settings, "
                "where they're stored safely, not in memory."
            )
    try:
        from openjarvis.security.scanner import PIIScanner, SecretScanner

        if SecretScanner().scan(text).findings:
            raise MemoryRefused(
                "That looks like a key or password. Keys belong in Settings, "
                "not in memory."
            )
        for f in PIIScanner().scan(text).findings:
            name = str(getattr(f, "pattern_name", "") or "")
            if any(name.startswith(b) for b in _BLOCKED_PII):
                raise MemoryRefused(
                    "That looks like a card or account number. I won't keep those."
                )
    except MemoryRefused:
        raise
    except Exception:  # noqa: BLE001 - the scanner is extra; our patterns ran
        pass


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2}


class MemoryBook:
    """``<workspace folder>/memory.json``."""

    def __init__(self, path: Path, clock: Callable[[], datetime] = datetime.now):
        self.file = JsonFile(path, [])
        self.clock = clock

    def list(self, kind: Optional[str] = None) -> list[dict]:
        items = [m for m in self.file.read() if kind is None or m["kind"] == kind]
        items.sort(key=lambda m: (not m.get("pinned"), -m["updated_at"]))
        return items

    def search(self, query: str, limit: int = 20) -> list[dict]:
        q = _words(query)
        if not q:
            return self.list()[:limit]
        scored = []
        for m in self.file.read():
            hits = len(q & _words(m["text"] + " " + m["kind"]))
            if hits or query.lower() in m["text"].lower():
                scored.append(
                    (hits + (2 if query.lower() in m["text"].lower() else 0), m)
                )
        scored.sort(key=lambda s: (-s[0], -s[1]["updated_at"]))
        return [m for _, m in scored[:limit]]

    def add(
        self,
        text: str,
        kind: str = "fact",
        source: str = "manual",
        detail: str = "",
        pinned: bool = False,
    ) -> dict:
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            raise ValueError("Say what to remember.")
        if len(text) > MAX_TEXT:
            raise ValueError(f"Keep it under {MAX_TEXT} characters.")
        if kind not in KINDS:
            raise ValueError(f"Kind must be one of: {', '.join(KINDS)}.")
        check_text(text)
        now = self.clock().timestamp()
        with self.file.lock:
            items = self.file.read()
            for m in items:  # the same thing again: refresh, don't duplicate
                if m["text"].lower() == text.lower():
                    m.update(updated_at=now, kind=kind)
                    self.file.write(items)
                    return m
            if len(items) >= MAX_ITEMS:
                raise ValueError("Memory is full; delete some old entries first.")
            item = {
                "id": uuid.uuid4().hex[:10],
                "text": text,
                "kind": kind,
                "source": source,
                "detail": str(detail or "")[:200],
                "pinned": bool(pinned),
                "created_at": now,
                "updated_at": now,
            }
            items.append(item)
            self.file.write(items)
        return item

    def update(self, item_id: str, **changes) -> dict:
        with self.file.lock:
            items = self.file.read()
            for m in items:
                if m["id"] != item_id:
                    continue
                if changes.get("text") is not None:
                    text = re.sub(r"\s+", " ", str(changes["text"])).strip()
                    if not text or len(text) > MAX_TEXT:
                        raise ValueError("Text must be 1 to 1000 characters.")
                    check_text(text)
                    m["text"] = text
                if changes.get("kind") is not None:
                    if changes["kind"] not in KINDS:
                        raise ValueError("Unknown kind.")
                    m["kind"] = changes["kind"]
                if changes.get("pinned") is not None:
                    m["pinned"] = bool(changes["pinned"])
                m["updated_at"] = self.clock().timestamp()
                self.file.write(items)
                return m
        raise KeyError(item_id)

    def delete(self, item_id: str) -> dict:
        with self.file.lock:
            items = self.file.read()
            for m in items:
                if m["id"] == item_id:
                    self.file.write([x for x in items if x["id"] != item_id])
                    return m
        raise KeyError(item_id)

    def clear(self) -> int:
        with self.file.lock:
            n = len(self.file.read())
            self.file.write([])
        return n

    def prompt_note(self, workspace_name: str) -> str:
        items = self.list()[:PROMPT_ITEMS]
        if not items:
            return ""
        lines, size = [], 0
        for m in items:
            line = f"- ({KIND_LABEL[m['kind']].lower()}) {m['text']}"
            size += len(line)
            if size > PROMPT_CHARS:
                break
            lines.append(line)
        more = len(self.file.read()) - len(lines)
        tail = f" ({more} more: use memory_search.)" if more > 0 else ""
        return (
            f"What the owner asked you to remember in {workspace_name}:{tail}\n"
            + "\n".join(lines)
        )
