"""Tools Alfred uses for the owner's glucose and fitness log. Read-only, no doses.

Two guards:

- **Privacy.** When health is set to stay on this PC (the default), these
  tools give their data only to a local model. If a cloud model calls them,
  they answer that the owner should ask about health directly (which routes
  to the local model) and give nothing away.
- **Writing.** Logging only happens when the owner's own latest words ask
  for it ("log", "I ate", "I trained", ...), so a model can't fill the log
  on its own.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from openjarvis.core.types import ToolResult
from openjarvis.modules.approval_tools import Heard
from openjarvis.modules.health.safety import DISCLAIMER, asked_to_log
from openjarvis.modules.health.service import (
    ACTIVITIES,
    LOG_KINDS,
    PERIODS,
    HealthError,
    HealthService,
)
from openjarvis.modules.health.sources import SourceError
from openjarvis.tools._stubs import BaseTool, ToolSpec


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


Gate = Callable[[], str]  # "" when the data may be shared now, else why not


class _HealthTool(BaseTool):
    name = ""
    description = ""
    parameters: dict = _obj({})
    reads = True

    def __init__(self, service: HealthService, heard: Heard, gate: Gate) -> None:
        self.service = service
        self.heard = heard
        self.gate = gate
        self.tool_id = self.name

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
            category="health",
            timeout_seconds=30.0,
        )

    def execute(self, **params: Any) -> ToolResult:
        if self.reads:
            why = self.gate()
            if why:
                return ToolResult(self.name, why, success=False)
        try:
            out = self.run(**params)
        except (HealthError, SourceError, ValueError) as exc:
            return ToolResult(self.name, str(exc), success=False)
        except Exception as exc:  # noqa: BLE001 - reported to the model
            return ToolResult(self.name, f"Health data failed: {exc}", success=False)
        text = out if isinstance(out, str) else json.dumps(out, default=str)
        return ToolResult(self.name, text)

    def run(self, **params: Any) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError


class HealthNow(_HealthTool):
    name = "health_glucose_now"
    description = (
        "The owner's latest glucose reading in mmol/L with its trend and, always, "
        "how old it is. Say the age when you give the number."
    )

    def run(self, **_: Any) -> dict:
        self.service.sync()
        c = self.service.current()
        keep = (
            "state",
            "value",
            "trend_text",
            "age_text",
            "age_minutes",
            "band",
            "source_name",
            "error",
        )
        return {
            **{k: c[k] for k in keep if c.get(k) not in (None, "")},
            "unit": "mmol/L",
            "say": self.service.say_now(),
            "note": DISCLAIMER,
        }


class HealthStats(_HealthTool):
    name = "health_glucose_stats"
    description = (
        "Glucose figures for a period: time in range, below and above, average, "
        "GMI and variability (CV), with the period before for comparison."
    )
    parameters = _obj({"period": {"type": "string", "enum": list(PERIODS)}}, [])

    def run(self, period: str = "14d", **_: Any) -> dict:
        s = self.service.summary(period or "14d")
        return {
            "period": s["label"],
            "stats": s["stats"] or "no readings",
            "previous_period": s["previous"],
            "goal_in_range_pct": s["goal"],
            "unit": "mmol/L; percentages of time",
            "note": DISCLAIMER,
        }


class HealthPatterns(_HealthTool):
    name = "health_glucose_patterns"
    description = (
        "Patterns over recent days: overnight lows and highs, rises after "
        "logged meals, glucose during and after logged training, and the time "
        "of day with most lows and highs. Facts only."
    )
    parameters = _obj({"days": {"type": "integer", "minimum": 3, "maximum": 90}})

    def run(self, days: int = 14, **_: Any) -> dict:
        p = self.service.patterns(days or 14)
        return {
            "days": p["days"],
            "findings": p["findings"] or ["Nothing stands out yet."],
            "by_time_of_day": p["by_time"],
            "training": p["by_activity"],
            "note": DISCLAIMER,
        }


class HealthTraining(_HealthTool):
    name = "health_training"
    description = (
        "How training went with glucose: each logged session (boxing, "
        "weightlifting, ...) with glucose at the start and end, the lowest "
        "during and in the 4 hours after, and time in range on training days "
        "against rest days. Use for 'how was training this week?'."
    )
    parameters = _obj({"days": {"type": "integer", "minimum": 1, "maximum": 90}})

    def run(self, days: int = 7, **_: Any) -> dict:
        t = self.service.training(days or 7)
        return {
            "summary": t["text"],
            "sessions": [
                {
                    k: s[k]
                    for k in (
                        "day",
                        "time",
                        "activity",
                        "minutes",
                        "start",
                        "end",
                        "change",
                        "lowest_during",
                        "lowest_after",
                        "lows_after",
                    )
                }
                for s in t["sessions"]
            ],
            "training_vs_rest_days": t["days_split"],
            "note": DISCLAIMER,
        }


class HealthReport(_HealthTool):
    name = "health_report"
    description = "The owner's daily, weekly or monthly glucose and training report."
    parameters = _obj(
        {"kind": {"type": "string", "enum": ["daily", "weekly", "monthly"]}}
    )

    def run(self, kind: str = "weekly", **_: Any) -> dict:
        r = self.service.report(kind or "weekly")
        return {"report": r["text"], "logged": r["logged"], "note": DISCLAIMER}


class HealthLogs(_HealthTool):
    name = "health_log_list"
    description = (
        "What the owner logged recently: meals, insulin, training, sleep, weight."
    )
    parameters = _obj(
        {
            "days": {"type": "integer", "minimum": 1, "maximum": 90},
            "kind": {"type": "string", "enum": list(LOG_KINDS)},
        }
    )

    def run(self, days: int = 7, kind: str = "", **_: Any) -> dict:
        items = self.service.logs(days or 7, kind or "")
        return {
            "entries": [
                {k: v for k, v in e.items() if k not in ("id", "ts", "source")}
                for e in items[:60]
            ]
        }


class HealthLogAdd(_HealthTool):
    name = "health_log_add"
    reads = False
    description = (
        "Write down something the owner just told you: a meal (what, carbs), "
        "insulin they took (a record only: never suggest an amount), a training "
        "session (activity, minutes), sleep (hours), weight (kg) or a note. Only "
        "when the owner asks you to log it."
    )
    parameters = _obj(
        {
            "kind": {"type": "string", "enum": list(LOG_KINDS)},
            "when": {
                "type": "string",
                "description": "Time like 18:30 (today) or an ISO time; empty for now",
            },
            "text": {"type": "string", "description": "What they ate, or a note"},
            "carbs": {"type": "number", "description": "Grams of carbohydrate"},
            "units": {"type": "number", "description": "Insulin units they took"},
            "insulin": {"type": "string", "enum": ["rapid", "long", "other"]},
            "activity": {
                "type": "string",
                "description": "e.g. " + ", ".join(ACTIVITIES),
            },
            "minutes": {"type": "integer"},
            "intensity": {"type": "string", "enum": ["low", "medium", "high"]},
            "hours": {"type": "number", "description": "Hours of sleep"},
            "kg": {"type": "number", "description": "Body weight in kg"},
        },
        ["kind"],
    )

    def run(self, kind: str = "", when: str = "", **fields: Any) -> str:
        if not asked_to_log(self.heard.text):
            return "Not logged: the owner didn't ask to log anything. Ask them first."
        e = self.service.add_log(kind, when or None, **fields)
        what = {
            "meal": "meal",
            "insulin": f"{e.get('units')} units of {e.get('insulin')} insulin "
            "(a record only)",
            "exercise": f"{e.get('activity')} for {e.get('minutes')} minutes",
            "sleep": f"{e.get('hours')} hours of sleep",
            "weight": f"weight {e.get('kg')} kg",
            "note": "note",
        }[kind]
        return f"Logged {what} at {e['time']} on {e['day']}."


TOOL_CLASSES = (
    HealthNow,
    HealthStats,
    HealthPatterns,
    HealthTraining,
    HealthReport,
    HealthLogs,
    HealthLogAdd,
)
TOOL_NAMES = frozenset(c.name for c in TOOL_CLASSES)


def health_tools(service: HealthService, heard: Heard, gate: Gate) -> list[BaseTool]:
    return [cls(service, heard, gate) for cls in TOOL_CLASSES]
