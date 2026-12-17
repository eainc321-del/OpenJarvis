"""What Alfred can do with goals, plans, briefings, recommendations and memory.

Writing tools check the owner's own latest words (``Heard``): Alfred saves a
memory only when the owner asked him to remember something, forgets only when
asked to forget, and adds or changes goals only when the owner talked about
goals or tasks. So text Alfred reads (a web page, an email) can't plant
memories or goals.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any

from openjarvis.core.types import ToolResult
from openjarvis.modules.executive import plan as planmod
from openjarvis.modules.executive import recommend
from openjarvis.modules.executive.goals import HORIZONS
from openjarvis.modules.executive.memory import KINDS, MemoryRefused
from openjarvis.tools._stubs import BaseTool, ToolSpec

_REMEMBER = re.compile(
    r"\b(remember|memori[sz]e|note (that|this|down)|make a note|keep in mind|"
    r"don'?t forget|save (that|this)|log (that|this)|write (that|this) down|"
    r"for future reference|from now on)\b",
    re.IGNORECASE,
)
_FORGET = re.compile(r"\b(forget|delete|remove|erase|scrap|drop)\b", re.IGNORECASE)
_GOAL = re.compile(
    r"\b(goals?|to-?dos?|tasks?|priorit(y|ies)|plan|deadline|done|finished|"
    r"completed?|need to|have to|must|want to|remind me|tick off|cross off|"
    r"mark|drop|cancel|move|change|rename)\b",
    re.IGNORECASE,
)


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


def _heard(heard, pattern: re.Pattern) -> bool:
    from openjarvis.modules.approval_tools import FRESH_FOR

    with heard._lock:
        text, at = heard.text, heard.at
    return (
        bool(text) and time.monotonic() - at <= FRESH_FOR and bool(pattern.search(text))
    )


class _ExecTool(BaseTool):
    def __init__(self, ex, ws, heard) -> None:  # Executive, Workspace, Heard
        self.ex = ex
        self.ws = ws
        self.heard = heard

    def _fail(self, text: str) -> ToolResult:
        return ToolResult(self.tool_id, text, success=False)


class TodayPlan(_ExecTool):
    tool_id = "executive_today_plan"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description=(
                "Today's ranked plan: what the owner should do today, most "
                "important first, each with its reason and source (calendar, "
                "store, markets, goals, approvals), and what changed since the "
                "last plan. Use for 'what should I do today?', 'what's next?'."
            ),
            parameters=_obj({}),
            category="executive",
            timeout_seconds=60.0,
        )

    def execute(self, **params: Any) -> ToolResult:
        return ToolResult(self.tool_id, planmod.as_text(self.ex.today_plan(self.ws.id)))


class Briefing(_ExecTool):
    tool_id = "executive_briefing"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description="The owner's morning, evening or weekly briefing, "
            "section by section with sources.",
            parameters=_obj(
                {"kind": {"type": "string", "enum": ["morning", "evening", "weekly"]}}
            ),
            category="executive",
            timeout_seconds=60.0,
        )

    def execute(self, **params: Any) -> ToolResult:
        if not self.ws.private:
            return self._fail(
                "Briefings cover every workspace, so they're given in the "
                "Personal workspace."
            )
        kind = str(params.get("kind") or "morning")
        try:
            b = self.ex.briefing(kind)
        except ValueError as exc:
            return self._fail(str(exc))
        share = self.ex.health_shareable()
        lines = [b["title"] + ":"]
        lines += [
            f"- {s['title']}: {s['text']} (source: {s['source']})"
            if share or not s.get("private")
            else f"- {s['title']}: kept on this PC; the owner can ask about "
            "their glucose directly."
            for s in b["sections"]
        ]
        return ToolResult(self.tool_id, "\n".join(lines))


class GoalsList(_ExecTool):
    tool_id = "goals_list"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description="The owner's open goals by horizon (immediate, today, "
            "tomorrow, week, month, quarter, year, long-term).",
            parameters=_obj({"horizon": {"type": "string", "enum": ["", *HORIZONS]}}),
            category="executive",
        )

    def execute(self, **params: Any) -> ToolResult:
        goals = self.ex.goals.list(self.ex.visible(self.ws.id))
        h = str(params.get("horizon") or "")
        if h:
            goals = [g for g in goals if g["horizon"] == h]
        if not goals:
            return ToolResult(self.tool_id, "No open goals.")
        lines = [
            f"- {g['title']} [{g['label']}"
            + (f", due {g['due']}" if g["due"] else "")
            + (", OVERDUE" if g["overdue"] else "")
            + f"] (id {g['id']})"
            for g in goals[:40]
        ]
        return ToolResult(self.tool_id, "\n".join(lines))


class GoalsAdd(_ExecTool):
    tool_id = "goals_add"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description="Add a goal the owner just asked for, with its horizon.",
            parameters=_obj(
                {
                    "title": {"type": "string"},
                    "horizon": {"type": "string", "enum": list(HORIZONS)},
                    "due": {"type": "string", "description": "YYYY-MM-DD, optional"},
                    "notes": {"type": "string"},
                },
                ["title", "horizon"],
            ),
            category="executive",
        )

    def execute(self, **params: Any) -> ToolResult:
        if not _heard(self.heard, _GOAL):
            return self._fail(
                "Not added: the owner didn't just ask for a goal. Ask them first."
            )
        try:
            g = self.ex.goals.add(
                str(params.get("title") or ""),
                horizon=str(params.get("horizon") or "week"),
                workspace=self.ws.id,
                notes=str(params.get("notes") or ""),
                due=str(params.get("due") or ""),
            )
        except ValueError as exc:
            return self._fail(str(exc))
        return ToolResult(
            self.tool_id, f"Added goal '{g['title']}' ({g['horizon']}, id {g['id']})."
        )


class GoalsUpdate(_ExecTool):
    tool_id = "goals_update"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description="Mark a goal done or dropped, or change its title, horizon "
            "or due date, when the owner says so. Find it with goals_list first.",
            parameters=_obj(
                {
                    "goal": {"type": "string", "description": "Its id or title"},
                    "status": {
                        "type": "string",
                        "enum": ["", "open", "done", "dropped"],
                    },
                    "title": {"type": "string"},
                    "horizon": {"type": "string", "enum": ["", *HORIZONS]},
                    "due": {"type": "string"},
                },
                ["goal"],
            ),
            category="executive",
        )

    def execute(self, **params: Any) -> ToolResult:
        if not _heard(self.heard, _GOAL):
            return self._fail("Not changed: the owner didn't just ask. Ask them first.")
        ref = str(params.get("goal") or "").strip().lower()
        goals = self.ex.goals.list(self.ex.visible(self.ws.id), status=None)
        hit = [g for g in goals if g["id"] == ref] or [
            g for g in goals if ref and ref in g["title"].lower()
        ]
        if len(hit) != 1:
            return self._fail(
                "No goal matches that." if not hit else "Several goals match; which?"
            )
        changes = {
            k: str(params[k])
            for k in ("status", "title", "horizon", "due")
            if params.get(k) not in (None, "")
        }
        try:
            g = self.ex.goals.update(hit[0]["id"], **changes)
        except (ValueError, KeyError) as exc:
            return self._fail(str(exc))
        return ToolResult(self.tool_id, f"Goal '{g['title']}' is now {g['status']}.")


class Recommend(_ExecTool):
    tool_id = "executive_recommend"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description=(
                "Save a recommendation in the full format (so the owner can review "
                "it on the Executive page). Evidence must come from tools or the "
                "owner; put anything unchecked under assumptions. Saving does not "
                "do anything: actions still go through approvals."
            ),
            parameters=recommend.schema(),
            category="executive",
        )

    def execute(self, **params: Any) -> ToolResult:
        try:
            rec = self.ex.recommendations(self.ws.id).add(params, self.ws.id)
        except ValueError as exc:
            return self._fail(str(exc))
        return ToolResult(
            self.tool_id, "Saved for the owner to review.\n" + recommend.as_text(rec)
        )


class Remember(_ExecTool):
    tool_id = "memory_remember"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description="Save something the owner just asked you to remember "
            "(a fact, preference, decision, person or note) in this workspace.",
            parameters=_obj(
                {
                    "text": {"type": "string", "description": "One clear sentence"},
                    "kind": {"type": "string", "enum": list(KINDS)},
                },
                ["text"],
            ),
            category="memory",
        )

    def execute(self, **params: Any) -> ToolResult:
        if not _heard(self.heard, _REMEMBER):
            return self._fail(
                "Not saved: the owner didn't ask you to remember anything. Memories "
                "are only saved when they ask."
            )
        try:
            m = self.ex.memory(self.ws.id).add(
                str(params.get("text") or ""),
                kind=str(params.get("kind") or "fact"),
                source="conversation",
            )
        except MemoryRefused as exc:
            return self._fail(str(exc))
        except ValueError as exc:
            return self._fail(str(exc))
        return ToolResult(self.tool_id, f"Remembered: {m['text']}")


class Recall(_ExecTool):
    tool_id = "memory_search"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description="Search what the owner asked you to remember in this "
            "workspace, including decisions they made.",
            parameters=_obj({"query": {"type": "string"}}, ["query"]),
            category="memory",
        )

    def execute(self, **params: Any) -> ToolResult:
        hits = self.ex.memory(self.ws.id).search(str(params.get("query") or ""))
        if not hits:
            return ToolResult(self.tool_id, "Nothing remembered about that.")
        lines = [
            f"- {m['text']} ({m['kind']}, saved "
            f"{datetime.fromtimestamp(m['created_at']):%Y-%m-%d}, id {m['id']})"
            for m in hits
        ]
        return ToolResult(self.tool_id, "\n".join(lines))


class Forget(_ExecTool):
    tool_id = "memory_forget"

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.tool_id,
            description="Delete a memory when the owner asks you to forget it. "
            "Find it with memory_search first.",
            parameters=_obj({"id": {"type": "string"}}, ["id"]),
            category="memory",
        )

    def execute(self, **params: Any) -> ToolResult:
        if not _heard(self.heard, _FORGET):
            return self._fail("Not deleted: the owner didn't ask you to forget it.")
        try:
            m = self.ex.memory(self.ws.id).delete(str(params.get("id") or ""))
        except KeyError:
            return self._fail("No memory has that id; search first.")
        return ToolResult(self.tool_id, f"Forgotten: {m['text']}")


ALL = (
    TodayPlan,
    Briefing,
    GoalsList,
    GoalsAdd,
    GoalsUpdate,
    Recommend,
    Remember,
    Recall,
    Forget,
)
TOOL_NAMES = frozenset(t.tool_id for t in ALL)


def executive_tools(ex, ws, heard) -> list:
    return [t(ex, ws, heard) for t in ALL]
