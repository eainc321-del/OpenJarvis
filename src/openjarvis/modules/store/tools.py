"""Store tools Alfred can call while talking, and what runs once approved.

Reading tools answer straight away. Anything that changes the shop (prices,
discount codes, marking an order shipped) is only *proposed*: it lands in the
approvals inbox and runs when the owner approves it there.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from openjarvis.core.types import ToolResult
from openjarvis.modules.approvals import ApprovalQueue, Editable
from openjarvis.modules.store.service import StoreService
from openjarvis.tools._stubs import BaseTool, ToolSpec

KIND_PRICE = "store.set_price"
KIND_DISCOUNT = "store.discount"
KIND_FULFILL = "store.fulfill"
KIND_STOCK = "store.set_stock"

MAX_DISCOUNT_PERCENT = 90


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


class _StoreTool(BaseTool):
    """Shared plumbing: errors become a plain sentence for the model."""

    name = ""
    description = ""
    parameters: dict = _obj({})

    def __init__(self, service: StoreService, queue: ApprovalQueue) -> None:
        self.service = service
        self.queue = queue
        self.tool_id = self.name

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
            category="store",
            timeout_seconds=45.0,
        )

    def execute(self, **params: Any) -> ToolResult:
        if not self.service.connected():
            return ToolResult(
                self.name,
                "The store is not connected yet. The owner can connect it on the "
                "Store page.",
                success=False,
            )
        try:
            out = self.run(**params)
        except Exception as exc:  # noqa: BLE001 - reported to the model
            return ToolResult(
                self.name, f"Could not reach the store: {exc}", success=False
            )
        text = out if isinstance(out, str) else json.dumps(out, default=str)
        return ToolResult(self.name, text)

    def run(self, **params: Any) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError

    def money(self, amount: float | None) -> str | None:
        return None if amount is None else self.service.money(amount)


# -- reading -------------------------------------------------------------------


class StoreOverview(_StoreTool):
    name = "store_overview"
    description = (
        "Sales figures for the owner's Shopify store: orders, revenue, refunds, "
        "average order, gross profit and best sellers for a period, plus how many "
        "orders need shipping, open returns and low-stock items."
    )
    parameters = _obj(
        {
            "period": {
                "type": "string",
                "enum": ["today", "yesterday", "week", "month"],
                "description": "week = last 7 days, month = last 30 days",
            }
        }
    )

    def run(self, period: str = "today", **_: Any) -> dict:
        if period not in ("today", "yesterday", "week", "month"):
            period = "today"
        s = self.service.sales(period)
        ship = self.service.to_ship()
        return {
            "store": self.service.settings()["shop_name"],
            "period": s["period"],
            "orders": s["orders"],
            "revenue": self.money(s["revenue"]),
            "refunded": self.money(s["refunded"]),
            "average_order": self.money(s["average_order"]),
            "gross_profit": self.money(s["gross_profit"]),
            "gross_profit_note": "before ad spend, fees and shipping; only items "
            "with a cost set in Shopify",
            "best_sellers": s["best_sellers"],
            "orders_to_ship": len(ship),
            "late_orders": sum(1 for o in ship if o["late"]),
            "open_returns": len(self.service.returns()),
            "low_stock": [p["name"] for p in self.service.low_stock()],
        }


class StoreOrdersToShip(_StoreTool):
    name = "store_orders_to_ship"
    description = "Paid orders that have not been shipped yet, oldest first."

    def run(self, **_: Any) -> dict:
        ship = self.service.to_ship()
        return {
            "count": len(ship),
            "orders": [
                {
                    "order": o["name"],
                    "days_waiting": o["age_days"],
                    "late": o["late"],
                    "items": o["items"],
                    "total": self.money(o["total"]),
                }
                for o in ship[:25]
            ],
        }


class StoreFindOrder(_StoreTool):
    name = "store_find_order"
    description = "Look up one order by its number, e.g. 1042 or #1042."
    parameters = _obj(
        {"order": {"type": "string", "description": "The order number"}},
        ["order"],
    )

    def run(self, order: str = "", **_: Any) -> Any:
        o = self.service.find_order(order)
        if not o:
            return f"No order found for '{order}'."
        return {
            "order": o["name"],
            "placed": o["createdAt"],
            "cancelled": bool(o.get("cancelledAt")),
            "payment": o.get("displayFinancialStatus"),
            "shipping": o.get("displayFulfillmentStatus"),
            "return": o.get("returnStatus"),
            "total": (o.get("currentTotalPriceSet") or {})
            .get("shopMoney", {})
            .get("amount"),
            "items": [
                f"{li.get('quantity')}× {li.get('title')}"
                for li in (o.get("lineItems") or {}).get("nodes", [])
            ],
        }


class StoreProducts(_StoreTool):
    name = "store_products"
    description = (
        "Products with price, cost, margin and stock. Give a search to narrow it "
        "down, or leave it empty for everything."
    )
    parameters = _obj(
        {"search": {"type": "string", "description": "Words from the product name"}}
    )

    def run(self, search: str = "", **_: Any) -> dict:
        items = (
            self.service.find_products(search) if search else self.service.products()
        )
        return {
            "count": len(items),
            "products": [
                {
                    "name": p["name"],
                    "status": p["status"],
                    "price": self.money(p["price"]),
                    "cost": self.money(p["cost"]),
                    "margin_pct": p["margin_pct"],
                    "stock": p["stock"] if p["tracked"] else "not tracked",
                }
                for p in items[:40]
            ],
        }


class StoreLowStock(_StoreTool):
    name = "store_low_stock"
    description = "Active products that are running low on stock."

    def run(self, **_: Any) -> dict:
        low = self.service.low_stock()
        return {
            "threshold": self.service.settings()["low_stock_threshold"],
            "items": [{"name": p["name"], "stock": p["stock"]} for p in low],
        }


# -- proposing (needs the owner's approval) -----------------------------------

_APPROVAL_NOTE = (
    " Nothing changes until the owner approves it in the Approvals inbox; tell "
    "them it is waiting there."
)


def _one_product(service: StoreService, text: str) -> dict:
    found = service.find_products(text)
    if not found:
        raise LookupError(f"No product matches '{text}'.")
    exact = [p for p in found if p["name"].lower() == text.strip().lower()]
    if len(exact) == 1:
        return exact[0]
    if len(found) > 1:
        names = "; ".join(p["name"] for p in found[:8])
        raise LookupError(f"'{text}' matches several products: {names}. Which one?")
    return found[0]


class StoreProposePrice(_StoreTool):
    name = "store_propose_price_change"
    description = (
        "Propose a new price for one product (or one variant)." + _APPROVAL_NOTE
    )
    parameters = _obj(
        {
            "product": {"type": "string", "description": "Product name"},
            "new_price": {"type": "number", "description": "New price"},
        },
        ["product", "new_price"],
    )

    def run(self, product: str = "", new_price: float = 0, **_: Any) -> str:
        try:
            price = round(float(new_price), 2)
        except (TypeError, ValueError):
            return "The new price must be a number."
        if price <= 0:
            return "The new price must be more than zero."
        try:
            p = _one_product(self.service, product)
        except LookupError as exc:
            return str(exc)
        text = price_text(self.money, p["name"], p["price"], price, p["cost"])
        item = self.queue.propose(
            "store",
            KIND_PRICE,
            text["title"],
            text["details"],
            {
                "product_id": p["product_id"],
                "variant_id": p["variant_id"],
                "name": p["name"],
                "price": f"{price:.2f}",
                "was": p["price"],
                "cost": p["cost"],
            },
            reason="You asked for it.",
            outcome=text["outcome"],
            risks=text["risks"],
            cost=text["cost"],
            reversible=True,
            undo=text["undo"],
        )
        details = text["details"]
        return f"Proposed: {item['title']}, {details}. Waiting for approval."


class StoreProposeDiscount(_StoreTool):
    name = "store_propose_discount"
    description = (
        "Propose a percentage-off discount code for the whole store." + _APPROVAL_NOTE
    )
    parameters = _obj(
        {
            "code": {"type": "string", "description": "e.g. SPRING15"},
            "percent": {"type": "number", "description": "Percent off, 1 to 90"},
            "days": {
                "type": "integer",
                "description": "How many days it lasts (leave out for no end)",
            },
            "usage_limit": {
                "type": "integer",
                "description": "Total uses allowed (leave out for unlimited)",
            },
        },
        ["code", "percent"],
    )

    def run(
        self,
        code: str = "",
        percent: float = 0,
        days: int | None = None,
        usage_limit: int | None = None,
        **_: Any,
    ) -> str:
        code = "".join(ch for ch in str(code).upper() if ch.isalnum() or ch in "-_")
        if not code:
            return "The code needs letters or numbers, e.g. SPRING15."
        try:
            pct = float(percent)
        except (TypeError, ValueError):
            return "The percentage must be a number."
        if not 1 <= pct <= MAX_DISCOUNT_PERCENT:
            return f"The percentage must be between 1 and {MAX_DISCOUNT_PERCENT}."
        ends_at = None
        if days:
            end = datetime.now(timezone.utc) + timedelta(days=int(days))
            ends_at = end.strftime("%Y-%m-%dT%H:%M:%SZ")
        params = {
            "code": code,
            "percent": pct,
            "ends_at": ends_at,
            "usage_limit": int(usage_limit) if usage_limit else None,
            "days": int(days) if days else None,
        }
        text = discount_text(params)
        item = self.queue.propose(
            "store",
            KIND_DISCOUNT,
            text["title"],
            text["details"],
            params,
            reason="You asked for it.",
            outcome=text["outcome"],
            risks="Codes get shared on coupon sites; each use cuts your margin.",
            cost=text["cost"],
            reversible=True,
            undo="Delete or end the code in Shopify; orders already made keep it.",
        )
        details = text["details"]
        return f"Proposed: {item['title']} ({details}). Waiting for approval."


class StoreProposeStock(_StoreTool):
    name = "store_propose_stock_change"
    description = (
        "Propose setting how many of a product are available (e.g. after a "
        "restock or a stock count)." + _APPROVAL_NOTE
    )
    parameters = _obj(
        {
            "product": {"type": "string", "description": "Product name"},
            "quantity": {"type": "integer", "description": "New number available"},
            "location": {
                "type": "string",
                "description": "Only if the shop has several locations",
            },
        },
        ["product", "quantity"],
    )

    def run(
        self, product: str = "", quantity: int = -1, location: str = "", **_: Any
    ) -> str:
        try:
            qty = int(quantity)
        except (TypeError, ValueError):
            return "The quantity must be a whole number."
        if qty < 0:
            return "The quantity can't be below zero."
        try:
            p = _one_product(self.service, product)
        except LookupError as exc:
            return str(exc)
        info = self.service.client().stock_levels(p["variant_id"])
        levels = info["levels"]
        if not info["inventory_item_id"] or not levels:
            return f"{p['name']} isn't stocked at any location."
        if len(levels) > 1:
            want = str(location or "").strip().lower()
            picked = [lv for lv in levels if want and want in lv["location"].lower()]
            if len(picked) != 1:
                names = ", ".join(lv["location"] for lv in levels)
                return f"{p['name']} is stocked at several places: {names}. Which one?"
            levels = picked
        lv = levels[0]
        where = f" at {lv['location']}" if len(info["levels"]) > 1 else ""
        params = {
            "inventory_item_id": info["inventory_item_id"],
            "location_id": lv["location_id"],
            "name": p["name"],
            "quantity": qty,
            "expected": lv["available"],
            "where": where,
        }
        text = stock_text(params)
        item = self.queue.propose(
            "store",
            KIND_STOCK,
            text["title"],
            text["details"],
            params,
            reason="You asked for it.",
            outcome=text["outcome"],
            risks=(
                "Too high and you sell what you don't have; too low and sales stop."
            ),
            cost="None.",
            reversible=True,
            undo=text["undo"],
        )
        details = text["details"]
        return f"Proposed: {item['title']}, {details}. Waiting for approval."


class StoreProposeFulfillment(_StoreTool):
    name = "store_propose_mark_shipped"
    description = (
        "Propose marking an order as shipped, with its tracking number. The "
        "customer gets Shopify's shipping email." + _APPROVAL_NOTE
    )
    parameters = _obj(
        {
            "order": {"type": "string", "description": "Order number, e.g. 1042"},
            "tracking_number": {"type": "string"},
            "carrier": {
                "type": "string",
                "description": "e.g. USPS, UPS, FedEx, DHL Express, YunExpress",
            },
        },
        ["order"],
    )

    def run(
        self, order: str = "", tracking_number: str = "", carrier: str = "", **_: Any
    ) -> str:
        o = self.service.find_order(order)
        if not o:
            return f"No order found for '{order}'."
        if o.get("displayFulfillmentStatus") == "FULFILLED":
            return f"Order {o['name']} is already shipped."
        tracking_number = str(tracking_number or "").strip()
        carrier = str(carrier or "").strip()
        params = {
            "order_id": o["id"],
            "name": o["name"],
            "tracking_number": tracking_number,
            "carrier": carrier,
        }
        text = fulfil_text(params)
        item = self.queue.propose(
            "store",
            KIND_FULFILL,
            text["title"],
            text["details"],
            params,
            reason="You said it has shipped.",
            outcome="The order is marked shipped and the customer gets "
            "Shopify's shipping email with the tracking number.",
            risks="A wrong tracking number confuses the customer; check it.",
            cost="None.",
            reversible=False,
            undo="The email can't be unsent; Shopify can cancel the fulfilment.",
        )
        details = text["details"]
        return f"Proposed: {item['title']}, {details}. Waiting for approval."


# -- wording of proposals (also rebuilt after the owner edits one) ------------


def price_text(money, name, was, price, cost) -> dict:
    price = float(price)
    details = money(price)
    if was is not None:
        details = f"{money(float(was))} → {details}"
    below = cost is not None and price <= float(cost)
    if cost is not None:
        margin = (price - float(cost)) / price * 100
        details += f" (margin {margin:.0f}%, cost {money(float(cost))})"
        if below:
            details += ". Warning: this is at or below cost"
    return {
        "title": f"Change price of {name}",
        "details": details,
        "outcome": f"Customers see {money(price)} on the store straight away.",
        "risks": (
            "At or below cost: every sale loses money."
            if below
            else "A higher price can lower sales; a lower one cuts margin."
        ),
        "cost": "None to change it.",
        "undo": f"Set it back to {money(float(was))}." if was is not None else "",
    }


def _clean_code(code) -> str:
    """Discount codes as Shopify takes them: letters, digits, - and _."""
    return "".join(ch for ch in str(code).upper() if ch.isalnum() or ch in "-_")


def discount_text(params: dict) -> dict:
    pct = float(params["percent"])
    parts = [f"{pct:g}% off everything"]
    days = params.get("days")
    if days:
        parts.append(f"for {int(days)} day{'s' if int(days) != 1 else ''}")
    if params.get("usage_limit"):
        parts.append(f"up to {int(params['usage_limit'])} uses")
    return {
        "title": f"Create discount code {params['code']}",
        "details": ", ".join(parts),
        "outcome": f"Anyone with the code gets {pct:g}% off at checkout.",
        "cost": f"{pct:g}% of the price of every order that uses it.",
    }


def stock_text(params: dict) -> dict:
    where = params.get("where") or ""
    qty, was = params["quantity"], params.get("expected")
    return {
        "title": f"Set stock of {params['name']}",
        "details": f"{was} → {qty} available{where}",
        "outcome": f"The store shows {qty} available{where}.",
        "undo": f"Set it back to {was}.",
    }


def fulfil_text(params: dict) -> dict:
    tracking = str(params.get("tracking_number") or "").strip()
    carrier = str(params.get("carrier") or "").strip()
    details = (
        f"Tracking {tracking}" + (f" ({carrier})" if carrier else "")
        if tracking
        else "No tracking number"
    )
    return {
        "title": f"Mark order {params['name']} as shipped",
        "details": details + ". The customer is emailed.",
    }


TOOL_CLASSES = (
    StoreOverview,
    StoreOrdersToShip,
    StoreFindOrder,
    StoreProducts,
    StoreLowStock,
    StoreProposePrice,
    StoreProposeDiscount,
    StoreProposeStock,
    StoreProposeFulfillment,
)
TOOL_NAMES = frozenset(c.name for c in TOOL_CLASSES)


def store_tools(service: StoreService, queue: ApprovalQueue) -> list[BaseTool]:
    return [cls(service, queue) for cls in TOOL_CLASSES]


# -- what runs once approved ---------------------------------------------------


def register_store_executors(
    queue: ApprovalQueue, get_service: Callable[[], StoreService]
) -> None:
    """Hook the store's approval kinds up to the live service, on one inbox."""

    def set_price(params: dict) -> str:
        svc = get_service()
        svc.client().set_variant_price(
            params["product_id"], params["variant_id"], params["price"]
        )
        svc.forget()
        return f"{params['name']} now costs {svc.money(float(params['price']))}."

    def discount(params: dict) -> str:
        svc = get_service()
        # The owner may have edited the code: keep it to what Shopify accepts.
        code = _clean_code(params["code"])
        if not code:
            raise ValueError("The code needs letters or numbers.")
        params = {**params, "code": code}
        svc.client().create_discount_code(
            params["code"],
            float(params["percent"]),
            ends_at=params.get("ends_at"),
            usage_limit=params.get("usage_limit"),
        )
        return f"Discount code {params['code']} is live."

    def fulfill(params: dict) -> str:
        svc = get_service()
        svc.client().fulfill_order(
            params["order_id"],
            tracking_number=params.get("tracking_number", ""),
            company=params.get("carrier", ""),
        )
        svc.forget()
        return f"Order {params['name']} is marked as shipped."

    def set_stock(params: dict) -> str:
        svc = get_service()
        try:
            svc.client().set_stock(
                params["inventory_item_id"],
                params["location_id"],
                int(params["quantity"]),
                params.get("expected"),
            )
        except Exception as exc:
            if "changeFromQuantity" in str(exc) or "compare" in str(exc).lower():
                raise RuntimeError(
                    "Stock changed since this was proposed (a sale, probably). "
                    "Ask Alfred again."
                ) from exc
            raise
        svc.forget()
        return f"{params['name']} now has {params['quantity']} available."

    def describe_price(params: dict) -> dict:
        if "was" not in params:  # proposed before this was recorded
            return {"details": f"New price {params['price']}"}
        money = get_service().money
        return price_text(
            money, params["name"], params["was"], params["price"], params.get("cost")
        )

    queue.register(
        KIND_PRICE,
        set_price,
        (Editable("price", "New price", "money", minimum=0.01, maximum=1_000_000),),
        describe_price,
    )
    queue.register(
        KIND_DISCOUNT,
        discount,
        (
            Editable("code", "Code", "text", max_length=40),
            Editable(
                "percent", "Percent off", "number", 1, float(MAX_DISCOUNT_PERCENT)
            ),
        ),
        lambda params: discount_text({**params, "code": _clean_code(params["code"])}),
    )
    queue.register(
        KIND_FULFILL,
        fulfill,
        (
            Editable("tracking_number", "Tracking number", "text", max_length=60),
            Editable("carrier", "Carrier", "text", max_length=60),
        ),
        fulfil_text,
    )
    queue.register(
        KIND_STOCK,
        set_stock,
        (Editable("quantity", "Available", "integer", 0, 1_000_000),),
        stock_text,
    )


# -- across the workspace's stores (Phase D) ------------------------------------


class _InsightTool(BaseTool):
    name = ""
    description = ""
    parameters: dict = _obj({})

    def __init__(self, stores: Callable[[], list], modules) -> None:
        self.stores = stores
        self.modules = modules
        self.tool_id = self.name

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
            category="store",
            timeout_seconds=60.0,
        )

    def execute(self, **params: Any) -> ToolResult:
        from openjarvis.modules.store import insights

        try:
            out = self.run(insights, **params)
        except Exception as exc:  # noqa: BLE001 - reported to the model
            return ToolResult(self.name, f"Store figures failed: {exc}", success=False)
        return ToolResult(self.name, json.dumps(out, default=str))

    def run(self, insights, **params: Any) -> Any:  # pragma: no cover
        raise NotImplementedError


class StoreProfit(_InsightTool):
    name = "store_profit"
    description = (
        "Net profit for each of the workspace's stores (sales minus refunds, cost "
        "of items, payment fees and ad spend), with the change on the period "
        "before. Say when a figure is incomplete and why."
    )
    parameters = _obj({"period": {"type": "string", "enum": ["week", "month"]}})

    def run(self, insights, period: str = "week", **_: Any) -> Any:
        return insights.compare(self.stores(), self.modules, period)


class StoreOpportunities(_InsightTool):
    name = "store_opportunities"
    description = (
        "Products rising or falling, low-margin products, products often bought "
        "together (bundle ideas) and multipack ideas, from the last 28 days."
    )
    parameters = _obj({"store": {"type": "string", "description": "Store name"}})

    def run(self, insights, store: str = "", **_: Any) -> Any:
        stores = self.stores()
        if store:
            want = store.lower()
            stores = [
                s
                for s in stores
                if want in (s.settings()["shop_name"] or s.settings()["shop"]).lower()
            ] or stores
        return [insights.opportunities(s) for s in stores[:3]]


INSIGHT_TOOL_NAMES = frozenset({StoreProfit.name, StoreOpportunities.name})


def insight_tools(stores: Callable[[], list], modules) -> list[BaseTool]:
    return [StoreProfit(stores, modules), StoreOpportunities(stores, modules)]
