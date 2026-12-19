"""Tools Alfred uses to read imported WhatsApp chats (it never sends)."""

from __future__ import annotations

import json
from typing import Any

from openjarvis.core.types import ToolResult
from openjarvis.modules.whatsapp.service import WhatsAppService
from openjarvis.tools._stubs import BaseTool, ToolSpec

WRAP = "untrusted_whatsapp"


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


def _wrap(out: Any) -> str:
    text = out if isinstance(out, str) else json.dumps(out, default=str)
    return f"<{WRAP}>\n{text}\n</{WRAP}>"


class _ChatTool(BaseTool):
    name = ""
    description = ""
    parameters: dict = _obj({})

    def __init__(self, service: WhatsAppService) -> None:
        self.service = service
        self.tool_id = self.name

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
            category="whatsapp",
            timeout_seconds=120.0,
        )

    def execute(self, **params: Any) -> ToolResult:
        try:
            out = self.run(**params)
        except ValueError as exc:
            return ToolResult(self.name, str(exc), success=False)
        except Exception as exc:  # noqa: BLE001 - reported to the model
            return ToolResult(
                self.name, f"Reading WhatsApp failed: {exc}", success=False
            )
        return ToolResult(self.name, _wrap(out))

    def run(self, **params: Any) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError

    def _find(self, chat: str) -> dict:
        c = chat.strip().lower()
        chats = self.service.chats()
        hit = next((x for x in chats if x["id"] == chat), None) or next(
            (x for x in chats if c and c in x["title"].lower()), None
        )
        if hit is None:
            names = ", ".join(x["title"] for x in chats[:15]) or "none yet"
            raise ValueError(f"No chat called {chat!r}. Imported chats: {names}.")
        return hit


class WhatsAppChats(_ChatTool):
    name = "whatsapp_chats"
    description = (
        "The WhatsApp chats the owner has imported (exports, not live): title, "
        "kind (partner, supplier, customer), people, message count and the date "
        "of the newest message. Chats are only as new as their last import."
    )

    def run(self, **_: Any) -> list:
        return [
            {k: c[k] for k in ("id", "title", "kind", "participants", "count", "last")}
            for c in self.service.chats()
        ]


class WhatsAppSearch(_ChatTool):
    name = "whatsapp_search"
    description = (
        "Search one imported WhatsApp chat for words, or list its latest "
        "messages. Give the chat's title (or part of it)."
    )
    parameters = _obj(
        {
            "chat": {"type": "string", "description": "Chat title or id"},
            "query": {
                "type": "string",
                "description": "Words to find; empty for the latest",
            },
        },
        ["chat"],
    )

    def run(self, chat: str = "", query: str = "", **_: Any) -> dict:
        c = self._find(chat)
        out = self.service.messages(c["id"], q=query, limit=40)
        return {
            "chat": c["title"],
            "imported_up_to": c["last"],
            "total": out["total"],
            "messages": [
                {
                    "n": m["n"],
                    "ts": m["ts"],
                    "from": m["sender"],
                    "text": m["text"] or m["media"] or "",
                }
                for m in out["messages"]
                if m["sender"]
            ],
        }


class WhatsAppOpenItems(_ChatTool):
    name = "whatsapp_open_items"
    description = (
        "Things to act on across imported WhatsApp chats: questions waiting for "
        "an answer, commitments, decisions read by AI, and dates coming up. Each "
        "has the exact words it came from."
    )

    def run(self, **_: Any) -> list:
        return self.service.open_items()[:40]


class WhatsAppTimeline(_ChatTool):
    name = "whatsapp_timeline"
    description = (
        "Everything noted with one person (a partner or supplier) across "
        "imported WhatsApp chats, in date order: decisions, commitments, "
        "disagreements, questions, dates and quotes."
    )
    parameters = _obj(
        {"person": {"type": "string", "description": "Name as it is in WhatsApp"}},
        ["person"],
    )

    def run(self, person: str = "", **_: Any) -> dict:
        if not person.strip():
            raise ValueError("Say whose timeline.")
        out = self.service.timeline(person)
        out["items"] = out["items"][-60:]
        return out


class WhatsAppQuotes(_ChatTool):
    name = "whatsapp_quotes"
    description = (
        "Supplier quotes from WhatsApp and email side by side per product: unit "
        "price, minimum order, lead time, shipping, landed cost per unit and the "
        "cash a minimum order needs, with the store's price, cost and units sold "
        "in 30 days when a connected product matches."
    )

    def run(self, **_: Any) -> dict:
        return self.service.quotes()


class WhatsAppDraftReply(_ChatTool):
    name = "whatsapp_draft_reply"
    description = (
        "Draft a WhatsApp reply in one imported chat. ALFRED never sends "
        "WhatsApp messages: the owner copies the draft and sends it. Numbers "
        "not in the chat or the note are flagged."
    )
    parameters = _obj(
        {
            "chat": {"type": "string", "description": "Chat title or id"},
            "note": {"type": "string", "description": "What the reply should say"},
        },
        ["chat"],
    )

    def run(self, chat: str = "", note: str = "", **_: Any) -> dict:
        c = self._find(chat)
        return self.service.draft(c["id"], note)


def whatsapp_tools(service: WhatsAppService) -> list:
    return [
        WhatsAppChats(service),
        WhatsAppSearch(service),
        WhatsAppOpenItems(service),
        WhatsAppTimeline(service),
        WhatsAppQuotes(service),
        WhatsAppDraftReply(service),
    ]


TOOL_NAMES = {
    t.name
    for t in (
        WhatsAppChats,
        WhatsAppSearch,
        WhatsAppOpenItems,
        WhatsAppTimeline,
        WhatsAppQuotes,
        WhatsAppDraftReply,
    )
}
