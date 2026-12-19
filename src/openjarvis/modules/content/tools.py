"""Tools Alfred uses for content: research, scripts and the rules check."""

from __future__ import annotations

import json
from typing import Any

from openjarvis.core.types import ToolResult
from openjarvis.modules.content.service import ContentService
from openjarvis.tools._stubs import BaseTool, ToolSpec


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


class _ContentTool(BaseTool):
    name = ""
    description = ""
    parameters: dict = _obj({})

    def __init__(self, service: ContentService) -> None:
        self.service = service
        self.tool_id = self.name

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
            category="content",
            timeout_seconds=180.0,
        )

    def execute(self, **params: Any) -> ToolResult:
        try:
            out = self.run(**params)
        except (ValueError, RuntimeError) as exc:
            return ToolResult(self.name, str(exc), success=False)
        except Exception as exc:  # noqa: BLE001 - reported to the model
            return ToolResult(self.name, f"Content failed: {exc}", success=False)
        text = out if isinstance(out, str) else json.dumps(out, default=str)
        return ToolResult(self.name, text)

    def run(self, **params: Any) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError

    def _brand(self, brand: str) -> dict:
        b = brand.strip().lower()
        brands = self.service.brands()
        hit = next((x for x in brands if x["id"] == brand), None) or next(
            (x for x in brands if b and (b in x["name"].lower() or b == x["division"])),
            None,
        )
        if hit is None:
            if len(brands) == 1 and not b:
                return brands[0]
            names = ", ".join(x["name"] for x in brands) or "none yet"
            raise ValueError(f"Which brand? The brands are: {names}.")
        return hit


def _video(v: dict) -> dict:
    return {
        "id": v["id"],
        "platform": v["platform"],
        "title": v["title"],
        "creator": v.get("creator"),
        "url": v.get("url"),
        "views": v.get("views"),
        "followers": v.get("followers"),
        "posted": v.get("posted"),
        "numbers_read": f"{v.get('read_at')} from {v.get('read_from')}",
        "score": v["score"]["score"],
        "score_parts": {p["label"]: p["shown"] for p in v["score"]["parts"]},
        "analysis": v.get("analysis"),
    }


class ContentBrands(_ContentTool):
    name = "content_brands"
    description = (
        "The owner's content brands: audience, voice, topics, platforms, what to "
        "avoid, and whether the brand is regulated (research peptides)."
    )

    def run(self, **_: Any) -> list:
        return self.service.brands()


class ContentResearch(_ContentTool):
    name = "content_research"
    description = (
        "Research videos saved for a brand, best opportunity score first, with "
        "the date and source of every number. Set search to look up the most "
        "viewed recent YouTube videos on a topic (uses the free daily quota)."
    )
    parameters = _obj(
        {
            "brand": {"type": "string", "description": "Brand name"},
            "search": {"type": "string", "description": "Topic to search on YouTube"},
            "days": {"type": "integer", "description": "Posted in the last N days"},
        },
        ["brand"],
    )

    def run(self, brand: str = "", search: str = "", days: int = 30, **_: Any) -> dict:
        b = self._brand(brand)
        if search:
            out = self.service.trends(b["id"], search, days)
            return {"query": out["query"], "videos": [_video(v) for v in out["videos"]]}
        return {"videos": [_video(v) for v in self.service.videos(b["id"])[:20]]}


class ContentWriteScript(_ContentTool):
    name = "content_write_script"
    description = (
        "Write an original short-video script for a brand (three hooks, beats, "
        "filming notes, caption, up to 8 hashtags, call to action), saved as a "
        "draft in the library and checked against the content rules. Never "
        "copies: an example video only lends its idea."
    )
    parameters = _obj(
        {
            "brand": {"type": "string"},
            "idea": {"type": "string", "description": "What the video is about"},
            "video_id": {"type": "string", "description": "Optional research video"},
            "platform": {"type": "string"},
        },
        ["brand"],
    )

    def run(
        self,
        brand: str = "",
        idea: str = "",
        video_id: str = "",
        platform: str = "",
        **_: Any,
    ) -> dict:
        b = self._brand(brand)
        it = self.service.write_script(b["id"], idea, video_id, platform)
        return {
            "saved_as": it["id"],
            "title": it["title"],
            "script": it["script"],
            "rules": it["compliance"],
            "copy_check": it["copy_check"],
            "next": "Review it on the Content page. Regulated posts need a named "
            "reviewer in the Approvals inbox. ALFRED never posts.",
        }


class ContentCheck(_ContentTool):
    name = "content_check"
    description = (
        "Check a caption or script against the content rules (for a regulated "
        "brand: no health claims, diseases, doses, how to take it, personal use; "
        "for all: guarantees, before-and-after, income claims). A first pass, not "
        "legal advice."
    )
    parameters = _obj(
        {"text": {"type": "string"}, "brand": {"type": "string"}}, ["text"]
    )

    def run(self, text: str = "", brand: str = "", **_: Any) -> dict:
        bid = self._brand(brand)["id"] if brand else ""
        return self.service.check_text(text, bid)


class ContentLibrary(_ContentTool):
    name = "content_library"
    description = (
        "The content library and calendar: ideas, drafts, posts in review, "
        "approved, scheduled and posted, with their dates."
    )
    parameters = _obj({"status": {"type": "string"}})

    def run(self, status: str = "", **_: Any) -> list:
        return [
            {
                k: i[k]
                for k in (
                    "id",
                    "title",
                    "brand_id",
                    "platform",
                    "status",
                    "scheduled",
                    "review",
                )
            }
            for i in self.service.items(status=status)[:40]
        ]


def content_tools(service: ContentService) -> list:
    return [
        ContentBrands(service),
        ContentResearch(service),
        ContentWriteScript(service),
        ContentCheck(service),
        ContentLibrary(service),
    ]


TOOL_NAMES = {
    t.name
    for t in (
        ContentBrands,
        ContentResearch,
        ContentWriteScript,
        ContentCheck,
        ContentLibrary,
    )
}
