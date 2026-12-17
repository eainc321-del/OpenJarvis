"""A pretend Shopify shop for tests and demos: no real store is ever touched.

``FakeShop().transport()`` gives an ``httpx.MockTransport`` that answers the
Admin GraphQL operations Alfred sends (matched by operation name) from an
in-memory shop, and records every mutation so tests can check what changed.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

SHOP = "alfred-demo.myshopify.com"


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _money(amount: float) -> dict:
    return {"shopMoney": {"amount": f"{amount:.2f}", "currencyCode": "USD"}}


class FakeShop:
    def __init__(
        self,
        now: Optional[datetime] = None,
        domain: str = SHOP,
        name: str = "Alfred Demo Store",
    ) -> None:
        self.now = now or datetime.now(timezone.utc)
        self.domain = domain
        self.name = name
        self.payouts_allowed = True
        self.client_id = "demo-client-id"
        self.client_secret = "demo-client-secret"
        self.token = "fake-token-123"
        self.calls: list[str] = []
        self.mutations: list[tuple[str, dict]] = []
        self.queries: list[str] = []
        self.fail_next: Optional[str] = None
        self.products = [
            self._product(1, "Galaxy Star Projector", 39.99, 11.20, 42),
            self._product(2, "Posture Corrector", 24.99, 6.10, 3),
            self._product(3, "Pet Hair Remover Roller", 19.99, 4.35, 0),
            self._product(4, "Magnetic Phone Mount", 17.99, None, 120),
        ]
        h = timedelta(hours=1)
        self.orders: list[dict] = []
        self._order(1001, self.now - 3 * 24 * h, [(1, 2)], shipped=False)
        self._order(1002, self.now - 30 * h, [(2, 1), (3, 1)], shipped=True)
        self._order(1003, self.now - 26 * h, [(1, 1)], shipped=True, refund=39.99)
        self._order(1004, self.now - 2 * h, [(4, 3)], shipped=False)
        self._order(1005, self.now - 1 * h, [(1, 1), (2, 1)], shipped=False)
        self._order(1006, self.now - 10 * 24 * h, [(3, 2)], shipped=True)
        self.orders[-1]["returnStatus"] = "RETURN_REQUESTED"

    # -- data ------------------------------------------------------------------

    def _product(self, n, title, price, cost, stock):
        return {
            "id": f"gid://shopify/Product/{n}",
            "title": title,
            "status": "ACTIVE",
            "totalInventory": stock,
            "tracksInventory": True,
            "variants": {
                "nodes": [
                    {
                        "id": f"gid://shopify/ProductVariant/{n}0",
                        "title": "Default Title",
                        "sku": f"SKU-{n}",
                        "price": f"{price:.2f}",
                        "inventoryQuantity": stock,
                        "inventoryItem": {
                            "tracked": True,
                            "unitCost": {"amount": f"{cost:.2f}"} if cost else None,
                        },
                    }
                ]
            },
        }

    def product(self, n: int) -> dict:
        return self.products[n - 1]

    def _order(self, number, created, lines, shipped, refund=0.0):
        items = []
        total = 0.0
        for pid, qty in lines:
            p = self.product(pid)
            v = p["variants"]["nodes"][0]
            line_total = float(v["price"]) * qty
            total += line_total
            items.append(
                {
                    "title": p["title"],
                    "variantTitle": None,
                    "quantity": qty,
                    "sku": v["sku"],
                    "discountedTotalSet": _money(line_total),
                    "product": {"id": p["id"]},
                    "variant": {"id": v["id"], "inventoryItem": v["inventoryItem"]},
                }
            )
        self.orders.append(
            {
                "id": f"gid://shopify/Order/{number}",
                "name": f"#{number}",
                "createdAt": _iso(created),
                "cancelledAt": None,
                "test": False,
                "displayFinancialStatus": "PAID",
                "displayFulfillmentStatus": "FULFILLED" if shipped else "UNFULFILLED",
                "returnStatus": "NO_RETURN",
                "currentTotalPriceSet": _money(total - refund),
                "totalRefundedSet": _money(refund),
                "currentSubtotalLineItemsQuantity": sum(q for _, q in lines),
                "lineItems": {"nodes": items},
            }
        )

    # -- search ----------------------------------------------------------------

    def _search(self, q: str) -> list[dict]:
        found = list(self.orders)
        m = re.search(r"created_at:>='([^']+)'", q)
        if m:
            since = datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
            found = [
                o
                for o in found
                if datetime.fromisoformat(o["createdAt"].replace("Z", "+00:00"))
                >= since
            ]
        m = re.search(r"name:(\d+)", q)
        if m:
            found = [o for o in found if o["name"] == f"#{m.group(1)}"]
        if "fulfillment_status:unshipped" in q:
            found = [o for o in found if o["displayFulfillmentStatus"] != "FULFILLED"]
        found.sort(key=lambda o: o["createdAt"], reverse=True)
        return found

    # -- HTTP ------------------------------------------------------------------

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != self.domain:
            return httpx.Response(404, json={"errors": "Not Found"})
        if request.url.path == "/admin/oauth/access_token":
            form = dict(
                pair.split("=", 1) for pair in request.content.decode().split("&")
            )
            if (
                form.get("client_id") != self.client_id
                or form.get("client_secret") != self.client_secret
            ):
                return httpx.Response(
                    400, json={"error": "invalid_client", "error_description": "bad"}
                )
            return httpx.Response(
                200, json={"access_token": self.token, "expires_in": 86399}
            )
        if request.headers.get("X-Shopify-Access-Token") != self.token:
            return httpx.Response(401, json={"errors": "Unauthorized"})
        body = json.loads(request.content)
        m = re.search(r"(?:query|mutation)\s+(\w+)", body["query"])
        self.queries.append(body["query"])
        op = m.group(1) if m else "?"
        self.calls.append(op)
        if self.fail_next == op:
            self.fail_next = None
            return httpx.Response(
                200, json={"errors": [{"message": "Access denied for orders field."}]}
            )
        data = getattr(self, f"op_{op}", None)
        if data is None:
            return httpx.Response(200, json={"errors": [{"message": f"unknown {op}"}]})
        try:
            out = data(body.get("variables") or {})
        except PermissionError as exc:
            return httpx.Response(200, json={"errors": [{"message": str(exc)}]})
        return httpx.Response(200, json={"data": out})

    # -- operations ------------------------------------------------------------

    def op_AlfredShop(self, v: dict) -> dict:
        return {
            "shop": {
                "name": self.name,
                "currencyCode": "USD",
                "ianaTimezone": "America/New_York",
                "myshopifyDomain": self.domain,
            }
        }

    def _page(self, items: list, v: dict) -> dict:
        start = int(v.get("after") or 0)
        first = int(v.get("first") or 50)
        chunk = items[start : start + first]
        more = start + first < len(items)
        return {
            "nodes": chunk,
            "pageInfo": {
                "hasNextPage": more,
                "endCursor": str(start + first) if more else None,
            },
        }

    def op_AlfredOrders(self, v: dict) -> dict:
        return {"orders": self._page(self._search(v.get("q") or ""), v)}

    def op_AlfredOrderFees(self, v: dict) -> dict:
        """Shopify Payments: 2.9% + $0.30 a paid order."""
        found = self._search(v.get("q") or "")
        page = self._page(found, v)
        page["nodes"] = [
            {
                "id": o["id"],
                "transactions": [
                    {
                        "status": "SUCCESS",
                        "fees": [
                            {
                                "amount": {
                                    "amount": f"{0.029 * self._gross(o) + 0.30:.2f}"
                                }
                            }
                        ],
                    }
                ],
            }
            for o in page["nodes"]
        ]
        return {"orders": page}

    def _gross(self, o: dict) -> float:
        return sum(
            float(li["discountedTotalSet"]["shopMoney"]["amount"])
            for li in o["lineItems"]["nodes"]
        )

    def op_AlfredPayouts(self, v: dict) -> dict:
        if not self.payouts_allowed:
            raise PermissionError("Access denied for shopifyPaymentsAccount field.")
        return {
            "shopifyPaymentsAccount": {
                "payouts": {
                    "nodes": [
                        {
                            "issuedAt": _iso(self.now - timedelta(days=2)),
                            "status": "PAID",
                            "net": {"amount": "182.40", "currencyCode": "USD"},
                        }
                    ]
                }
            }
        }

    def op_AlfredOrderDetail(self, v: dict) -> dict:
        q = v.get("q") or ""
        found = self._search(q)
        m = re.search(r"email:(\S+)", q)
        if m:
            found = [o for o in found if o.get("email") == m.group(1)]
        return {"orders": {"nodes": found[: v.get("first", 5)]}}

    def op_AlfredProducts(self, v: dict) -> dict:
        return {"products": self._page(self.products, v)}

    def op_AlfredSetPrice(self, v: dict) -> dict:
        self.mutations.append(("set_price", v))
        for p in self.products:
            if p["id"] == v["productId"]:
                for var in p["variants"]["nodes"]:
                    for change in v["variants"]:
                        if var["id"] == change["id"]:
                            var["price"] = change["price"]
        return {
            "productVariantsBulkUpdate": {
                "productVariants": v["variants"],
                "userErrors": [],
            }
        }

    def op_AlfredDiscount(self, v: dict) -> dict:
        self.mutations.append(("discount", v))
        return {
            "discountCodeBasicCreate": {
                "codeDiscountNode": {"id": "gid://shopify/DiscountCodeNode/1"},
                "userErrors": [],
            }
        }

    def _variant(self, variant_id: str) -> Optional[dict]:
        for p in self.products:
            for v in p["variants"]["nodes"]:
                if v["id"] == variant_id:
                    return v
        return None

    def op_AlfredStockLevels(self, v: dict) -> dict:
        var = self._variant(v["id"])
        if var is None:
            return {"productVariant": None}
        n = var["id"].rsplit("/", 1)[1]
        return {
            "productVariant": {
                "inventoryItem": {
                    "id": f"gid://shopify/InventoryItem/{n}",
                    "inventoryLevels": {
                        "nodes": [
                            {
                                "location": {
                                    "id": f"gid://shopify/Location/{i}",
                                    "name": name,
                                },
                                "quantities": [{"name": "available", "quantity": qty}],
                            }
                            for i, (name, qty) in enumerate(
                                self.locations(var), start=1
                            )
                        ]
                    },
                }
            }
        }

    def locations(self, var: dict) -> list[tuple[str, int]]:
        extra = var.get("_warehouse")
        main = [("Home", var["inventoryQuantity"])]
        return main + ([("Warehouse", extra)] if extra is not None else [])

    def op_AlfredSetStock(self, v: dict) -> dict:
        self.mutations.append(("set_stock", v))
        q = v["input"]["quantities"][0]
        n = q["inventoryItemId"].rsplit("/", 1)[1]
        var = self._variant(f"gid://shopify/ProductVariant/{n}")
        if q["locationId"].endswith("/1"):
            if q["changeFromQuantity"] != var["inventoryQuantity"]:
                return {
                    "inventorySetQuantities": {
                        "userErrors": [
                            {
                                "field": [
                                    "input",
                                    "quantities",
                                    "0",
                                    "changeFromQuantity",
                                ],
                                "message": "The compareQuantity value does not "
                                "match the persisted value.",
                            }
                        ]
                    }
                }
            var["inventoryQuantity"] = q["quantity"]
        else:
            var["_warehouse"] = q["quantity"]
        return {"inventorySetQuantities": {"userErrors": []}}

    def op_AlfredFulfillmentOrders(self, v: dict) -> dict:
        order = next((o for o in self.orders if o["id"] == v["id"]), None)
        if order is None:
            return {"order": None}
        status = (
            "CLOSED" if order["displayFulfillmentStatus"] == "FULFILLED" else "OPEN"
        )
        number = order["id"].rsplit("/", 1)[1]
        return {
            "order": {
                "name": order["name"],
                "fulfillmentOrders": {
                    "nodes": [
                        {
                            "id": f"gid://shopify/FulfillmentOrder/{number}",
                            "status": status,
                        }
                    ]
                },
            }
        }

    def op_AlfredFulfill(self, v: dict) -> dict:
        self.mutations.append(("fulfill", v))
        ids = {
            x["fulfillmentOrderId"].rsplit("/", 1)[1]
            for x in v["fulfillment"]["lineItemsByFulfillmentOrder"]
        }
        for o in self.orders:
            if o["id"].rsplit("/", 1)[1] in ids:
                o["displayFulfillmentStatus"] = "FULFILLED"
        return {
            "fulfillmentCreate": {
                "fulfillment": {
                    "id": "gid://shopify/Fulfillment/1",
                    "status": "SUCCESS",
                },
                "userErrors": [],
            }
        }


def client_factory(shop: FakeShop):
    """A ``StoreService`` client factory that talks to ``shop``."""
    from openjarvis.modules.store.shopify import ShopifyClient

    return lambda creds: ShopifyClient(creds, transport=shop.transport())


def shops_factory(*shops: FakeShop):
    """A client factory for several pretend shops (picked by domain)."""
    from openjarvis.modules.store.shopify import ShopifyClient

    by_host = {s.domain: s for s in shops}

    def handle(request: httpx.Request) -> httpx.Response:
        shop = by_host.get(request.url.host)
        if shop is None:
            return httpx.Response(404, json={"errors": "Not Found"})
        return shop.handle(request)

    return lambda creds: ShopifyClient(creds, transport=httpx.MockTransport(handle))
