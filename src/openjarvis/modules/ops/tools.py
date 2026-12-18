"""Tools Alfred uses to read the business system (all read-only)."""

from __future__ import annotations

import json
from typing import Any

from openjarvis.core.types import ToolResult
from openjarvis.modules.ops.client import OpsError
from openjarvis.modules.ops.service import OpsService
from openjarvis.tools._stubs import BaseTool, ToolSpec


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


class _OpsTool(BaseTool):
    name = ""
    description = ""
    parameters: dict = _obj({})

    def __init__(self, service: OpsService) -> None:
        self.service = service
        self.tool_id = self.name

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
            category="operations",
            timeout_seconds=60.0,
        )

    def execute(self, **params: Any) -> ToolResult:
        try:
            out = self.run(**params)
        except (OpsError, ValueError) as exc:
            return ToolResult(self.name, str(exc), success=False)
        except Exception as exc:  # noqa: BLE001 - reported to the model
            return ToolResult(
                self.name, f"Reading the business failed: {exc}", success=False
            )
        text = out if isinstance(out, str) else json.dumps(out, default=str)
        return ToolResult(self.name, text)

    def run(self, **params: Any) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError


def _money_note(svc: OpsService) -> str:
    return "Amounts ending in Cents are in cents: divide by 100."


class OpsToday(_OpsTool):
    name = "ops_today"
    description = (
        "The business at a glance: orders today and this week, today's and "
        "tomorrow's delivery runs (and which are not confirmed), runs past their "
        "date, money owed, unanswered inquiries, oversold stock and open alerts. "
        "Use for 'how's the business?', 'what's going on today?'."
    )

    def run(self, **_: Any) -> dict:
        o = self.service.overview()
        return {
            "briefing": self.service.briefing(),
            "summary": o["summary"],
            "today": o["today"],
            "tomorrow": o["tomorrow"],
            "past_due": o["past_due"],
            "owed_total": None
            if o["owed"] is None
            else self.service.money(o["owed"]["total_cents"], o["currency"]),
            "owed_overdue": None if o["owed"] is None else o["owed"]["overdue"],
            "inquiries_waiting": [i for i in o["inquiries"] if not i.get("answered")],
            "oversold": o["oversold"],
            "alerts": o["alerts"],
            "not_available": o["missing"],
            "note": _money_note(self.service),
        }


class OpsOrders(_OpsTool):
    name = "ops_orders"
    description = (
        "Orders from the business system, by order number (no customer names). "
        "Optional status filter and a since date (YYYY-MM-DD)."
    )
    parameters = _obj({"status": {"type": "string"}, "since": {"type": "string"}})

    def run(self, status: str = "", since: str = "", **_: Any) -> dict:
        data = self.service.get("orders", status=status, since=since)
        orders = data.get("orders") or []
        return {
            "count": len(orders),
            "orders": orders[:60],
            "note": _money_note(self.service),
        }


class OpsDispatch(_OpsTool):
    name = "ops_dispatch"
    description = (
        "Delivery and pickup runs for one day (YYYY-MM-DD, default today): "
        "driver, AM/PM, order numbers, whether the customer confirmed, whether "
        "delivered, and earlier runs not marked delivered."
    )
    parameters = _obj({"date": {"type": "string"}})

    def run(self, date: str = "", **_: Any) -> dict:
        return self.service.get("dispatch", date=date)


class OpsStock(_OpsTool):
    name = "ops_stock"
    description = (
        "Stock by yard and style: the system's count, the depot's latest count "
        "and date, the difference, and anything oversold. Also stock on its way "
        "(boats and rail, with ETAs)."
    )

    def run(self, **_: Any) -> dict:
        out = {"stock": self.service.get("stock").get("items") or []}
        try:
            out["on_the_way"] = self.service.get("pipeline").get("items") or []
        except OpsError as exc:
            out["on_the_way"] = f"Not available: {exc}"
        return out


class OpsInquiries(_OpsTool):
    name = "ops_inquiries"
    description = (
        "Inquiries not answered yet: channel, when received and how long waiting."
    )

    def run(self, **_: Any) -> dict:
        items = self.service.get("inquiries", unanswered="true").get("items") or []
        return {"items": [self.service._inquiry(i) for i in items]}


class OpsMoneyOwed(_OpsTool):
    name = "ops_money_owed"
    description = (
        "Money customers still owe, by order number: amount, days since delivery, "
        "invoice status, and whether the invoice and order totals differ."
    )

    def run(self, **_: Any) -> dict:
        data = self.service.get("money/owed")
        items = data.get("items") or []
        total = sum(int(i.get("owedCents") or 0) for i in items)
        return {
            "total": self.service.money(total, data.get("currency", "")),
            "items": items,
            "note": _money_note(self.service),
        }


TOOL_CLASSES = (OpsToday, OpsOrders, OpsDispatch, OpsStock, OpsInquiries, OpsMoneyOwed)
TOOL_NAMES = frozenset(c.name for c in TOOL_CLASSES)


def ops_tools(service: OpsService) -> list[BaseTool]:
    return [cls(service) for cls in TOOL_CLASSES]
