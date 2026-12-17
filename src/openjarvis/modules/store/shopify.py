"""A small Shopify Admin GraphQL client for the owner's own store.

Two ways to sign in:

* **Client ID and secret** of an app made in Shopify's Dev Dashboard (the way
  Shopify now asks store owners to connect their own tools). They are swapped
  for an access token that lasts 24 hours, renewed here automatically.
* **An Admin API access token** (``shpat_…``) from an older custom app made
  in the Shopify admin. These still work and don't expire.

Every query and mutation is named, which keeps logs readable and lets tests
answer by operation name.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Optional

import httpx

API_VERSION = "2026-10"
TIMEOUT = 20.0

# The access the Dev Dashboard app needs (shown in the setup guide).
SCOPES = [
    "read_orders",
    "read_products",
    "write_products",
    "read_inventory",
    "write_inventory",
    "read_locations",
    "write_discounts",
    "read_merchant_managed_fulfillment_orders",
    "write_merchant_managed_fulfillment_orders",
]
# Optional: payouts on the Store page (net profit works without it).
OPTIONAL_SCOPES = ["read_shopify_payments_payouts"]


class ShopifyError(RuntimeError):
    """Something went wrong talking to Shopify; the message is for people."""


def normalise_shop(shop: str) -> str:
    """'My Store', 'mystore', 'https://mystore.myshopify.com/admin' → domain."""
    s = shop.strip().lower()
    s = re.sub(r"^https?://", "", s)
    # The new admin address: admin.shopify.com/store/<handle>/...
    m = re.match(r"admin\.shopify\.com/store/([^/?#]+)", s)
    s = m.group(1) if m else s.split("/")[0]
    if s.endswith(".myshopify.com"):
        s = s[: -len(".myshopify.com")]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", s):
        raise ShopifyError(
            "That doesn't look like a store address. Use the part before "
            "“.myshopify.com”, e.g. my-store."
        )
    return f"{s}.myshopify.com"


@dataclass
class Credentials:
    shop: str  # my-store.myshopify.com
    access_token: str = ""  # legacy admin token
    client_id: str = ""
    client_secret: str = ""

    @property
    def complete(self) -> bool:
        return bool(self.shop) and bool(
            self.access_token or (self.client_id and self.client_secret)
        )


class ShopifyClient:
    def __init__(
        self,
        creds: Credentials,
        transport: Optional[httpx.BaseTransport] = None,
        api_version: str = API_VERSION,
    ) -> None:
        if not creds.complete:
            raise ShopifyError("The store isn't connected yet.")
        self.creds = creds
        self.api_version = api_version
        self._http = httpx.Client(timeout=TIMEOUT, transport=transport)
        self._token = creds.access_token
        self._token_until = float("inf") if creds.access_token else 0.0
        self._lock = threading.Lock()

    # -- auth ----------------------------------------------------------------

    def _access_token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._token_until:
                return self._token
            try:
                r = self._http.post(
                    f"https://{self.creds.shop}/admin/oauth/access_token",
                    data={
                        "grant_type": "client_credentials",
                        "client_id": self.creds.client_id,
                        "client_secret": self.creds.client_secret,
                    },
                    headers={"Accept": "application/json"},
                )
            except httpx.HTTPError as exc:
                raise ShopifyError(f"Couldn't reach Shopify ({exc}).") from exc
            body = _json(r)
            if r.status_code != 200 or "access_token" not in body:
                detail = body.get("error_description") or body.get("error") or ""
                if "shop_not_permitted" in str(body.get("error", "")):
                    detail = (
                        "the app and the store must be in the same Shopify "
                        "organization (create the app from the store's own admin)"
                    )
                raise ShopifyError(
                    "Shopify didn't accept the client ID and secret"
                    + (f": {detail}." if detail else ".")
                )
            self._token = body["access_token"]
            # Renew a few minutes early.
            self._token_until = time.time() + int(body.get("expires_in", 3600)) - 300
            return self._token

    # -- transport -----------------------------------------------------------

    def graphql(self, query: str, variables: Optional[dict] = None) -> dict:
        from openjarvis.modules.integrations import HEALTH, shopify_key

        key = shopify_key(self.creds.shop)
        try:
            data = self._graphql(query, variables)
        except ShopifyError as exc:
            HEALTH.failed(key, str(exc))
            raise
        HEALTH.ok(key)
        return data

    def _graphql(self, query: str, variables: Optional[dict] = None) -> dict:
        url = f"https://{self.creds.shop}/admin/api/{self.api_version}/graphql.json"
        try:
            r = self._http.post(
                url,
                json={"query": query, "variables": variables or {}},
                headers={"X-Shopify-Access-Token": self._access_token()},
            )
        except httpx.HTTPError as exc:
            raise ShopifyError(f"Couldn't reach Shopify ({exc}).") from exc
        if r.status_code in (401, 403):
            raise ShopifyError(
                "Shopify refused the key. Check that the app is installed on the "
                "store and has the access Alfred needs."
            )
        if r.status_code == 404:
            raise ShopifyError("Shopify doesn't know that store address.")
        if r.status_code >= 400:
            raise ShopifyError(f"Shopify answered with an error ({r.status_code}).")
        body = _json(r)
        if body.get("errors"):
            first = body["errors"][0]
            msg = first.get("message", str(first)) if isinstance(first, dict) else first
            if "access" in str(msg).lower() and "denied" in str(msg).lower():
                raise ShopifyError(
                    "The Shopify app is missing some access. Add the access "
                    "listed in Alfred's setup guide, then release the app again."
                )
            raise ShopifyError(f"Shopify: {msg}")
        return body.get("data") or {}

    # -- reads ---------------------------------------------------------------

    def shop(self) -> dict:
        data = self.graphql(
            "query AlfredShop { shop { name currencyCode ianaTimezone "
            "myshopifyDomain } }"
        )
        return data.get("shop") or {}

    def orders(self, search: str, limit: int = 250) -> list[dict]:
        """Orders matching a Shopify search, newest first (up to ``limit``)."""
        out: list[dict] = []
        after = None
        while len(out) < limit:
            data = self.graphql(
                ORDERS_QUERY,
                {"first": min(100, limit - len(out)), "after": after, "q": search},
            )
            conn = data.get("orders") or {}
            out.extend(conn.get("nodes") or [])
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            after = page.get("endCursor")
        return out

    def order_details(self, search: str, limit: int = 5) -> list[dict]:
        """Orders with customer, shipments and tracking (for email replies)."""
        data = self.graphql(ORDER_DETAIL_QUERY, {"first": min(limit, 20), "q": search})
        return (data.get("orders") or {}).get("nodes") or []

    def order_fees(self, search: str, limit: int = 1000) -> dict[str, float]:
        """Payment processing fees per order id, for orders matching ``search``."""
        out: dict[str, float] = {}
        after = None
        while len(out) < limit:
            data = self.graphql(
                FEES_QUERY,
                {"first": min(100, limit - len(out)), "after": after, "q": search},
            )
            conn = data.get("orders") or {}
            for o in conn.get("nodes") or []:
                total = 0.0
                for t in o.get("transactions") or []:
                    if t.get("status") != "SUCCESS":
                        continue
                    for f in t.get("fees") or []:
                        try:
                            total += float((f.get("amount") or {}).get("amount") or 0)
                        except (TypeError, ValueError):
                            pass
                out[o["id"]] = total
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            after = page.get("endCursor")
        return out

    def payouts(self, limit: int = 10) -> list[dict]:
        """Recent Shopify Payments payouts (needs read_shopify_payments_payouts)."""
        data = self.graphql(PAYOUTS_QUERY, {"first": limit})
        account = data.get("shopifyPaymentsAccount") or {}
        return (account.get("payouts") or {}).get("nodes") or []

    def products(self, limit: int = 250) -> list[dict]:
        out: list[dict] = []
        after = None
        while len(out) < limit:
            data = self.graphql(
                PRODUCTS_QUERY, {"first": min(50, limit - len(out)), "after": after}
            )
            conn = data.get("products") or {}
            out.extend(conn.get("nodes") or [])
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            after = page.get("endCursor")
        return out

    # -- writes (only ever run from an approved item) ------------------------

    def set_variant_price(self, product_id: str, variant_id: str, price: str) -> dict:
        data = self.graphql(
            """mutation AlfredSetPrice(
  $productId: ID!, $variants: [ProductVariantsBulkInput!]!
) {
  productVariantsBulkUpdate(productId: $productId, variants: $variants) {
    productVariants { id price }
    userErrors { field message }
  }
}""",
            {"productId": product_id, "variants": [{"id": variant_id, "price": price}]},
        )
        payload = data.get("productVariantsBulkUpdate") or {}
        _raise_user_errors(payload)
        return payload

    def create_discount_code(
        self,
        code: str,
        percent: float,
        ends_at: Optional[str] = None,
        usage_limit: Optional[int] = None,
    ) -> dict:
        discount: dict[str, Any] = {
            "title": code,
            "code": code,
            "startsAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "context": {"all": "ALL"},
            "customerGets": {
                "value": {"percentage": round(percent / 100.0, 4)},
                "items": {"all": True},
            },
        }
        if ends_at:
            discount["endsAt"] = ends_at
        if usage_limit:
            discount["usageLimit"] = usage_limit
        data = self.graphql(
            """mutation AlfredDiscount($discount: DiscountCodeBasicInput!) {
  discountCodeBasicCreate(basicCodeDiscount: $discount) {
    codeDiscountNode { id }
    userErrors { field message }
  }
}""",
            {"discount": discount},
        )
        payload = data.get("discountCodeBasicCreate") or {}
        _raise_user_errors(payload)
        return payload

    def stock_levels(self, variant_id: str) -> dict:
        """Where a variant is stocked: inventory item and 'available' per location."""
        data = self.graphql(
            """query AlfredStockLevels($id: ID!) {
  productVariant(id: $id) {
    inventoryItem {
      id
      inventoryLevels(first: 20) {
        nodes {
          location { id name }
          quantities(names: ["available"]) { name quantity }
        }
      }
    }
  }
}""",
            {"id": variant_id},
        )
        item = (data.get("productVariant") or {}).get("inventoryItem") or {}
        levels = []
        for n in (item.get("inventoryLevels") or {}).get("nodes", []):
            qty = next(
                (
                    q["quantity"]
                    for q in n.get("quantities") or []
                    if q["name"] == "available"
                ),
                0,
            )
            levels.append(
                {
                    "location_id": n["location"]["id"],
                    "location": n["location"]["name"],
                    "available": qty,
                }
            )
        return {"inventory_item_id": item.get("id"), "levels": levels}

    def set_stock(
        self,
        inventory_item_id: str,
        location_id: str,
        quantity: int,
        expected: Optional[int],
    ) -> dict:
        """Set 'available' stock; Shopify refuses if it changed from ``expected``."""
        data = self.graphql(
            """mutation AlfredSetStock($input: InventorySetQuantitiesInput!) {
  inventorySetQuantities(input: $input) @idempotent(key: "%s") {
    userErrors { field message }
  }
}"""
            % uuid.uuid4(),
            {
                "input": {
                    "name": "available",
                    "reason": "correction",
                    "quantities": [
                        {
                            "inventoryItemId": inventory_item_id,
                            "locationId": location_id,
                            "quantity": int(quantity),
                            "changeFromQuantity": expected,
                        }
                    ],
                }
            },
        )
        payload = data.get("inventorySetQuantities") or {}
        _raise_user_errors(payload)
        return payload

    def fulfill_order(
        self,
        order_id: str,
        tracking_number: str = "",
        company: str = "",
        notify: bool = True,
    ) -> dict:
        data = self.graphql(
            """query AlfredFulfillmentOrders($id: ID!) {
  order(id: $id) { name fulfillmentOrders(first: 10) { nodes { id status } } }
}""",
            {"id": order_id},
        )
        order = data.get("order") or {}
        open_ids = [
            n["id"]
            for n in (order.get("fulfillmentOrders") or {}).get("nodes", [])
            if n.get("status") in ("OPEN", "IN_PROGRESS")
        ]
        if not open_ids:
            raise ShopifyError(
                f"{order.get('name', 'That order')} has nothing left to ship."
            )
        fulfillment: dict[str, Any] = {
            "lineItemsByFulfillmentOrder": [
                {"fulfillmentOrderId": i} for i in open_ids
            ],
            "notifyCustomer": notify,
        }
        if tracking_number:
            fulfillment["trackingInfo"] = {"number": tracking_number}
            if company:
                fulfillment["trackingInfo"]["company"] = company
        data = self.graphql(
            """mutation AlfredFulfill($fulfillment: FulfillmentInput!) {
  fulfillmentCreate(fulfillment: $fulfillment) {
    fulfillment { id status }
    userErrors { field message }
  }
}""",
            {"fulfillment": fulfillment},
        )
        payload = data.get("fulfillmentCreate") or {}
        _raise_user_errors(payload)
        return payload


ORDERS_QUERY = """query AlfredOrders($first: Int!, $after: String, $q: String) {
  orders(first: $first, after: $after, query: $q, sortKey: CREATED_AT, reverse: true) {
    nodes {
      id name createdAt cancelledAt test
      displayFinancialStatus displayFulfillmentStatus returnStatus
      currentTotalPriceSet { shopMoney { amount currencyCode } }
      totalRefundedSet { shopMoney { amount } }
      currentSubtotalLineItemsQuantity
      lineItems(first: 30) {
        nodes {
          title variantTitle quantity sku
          discountedTotalSet { shopMoney { amount } }
          product { id }
          variant { id inventoryItem { unitCost { amount } } }
        }
      }
    }
    pageInfo { hasNextPage endCursor }
  }
}"""

ORDER_DETAIL_QUERY = """query AlfredOrderDetail($first: Int!, $q: String) {
  orders(first: $first, query: $q, sortKey: CREATED_AT, reverse: true) {
    nodes {
      id name createdAt cancelledAt email
      displayFinancialStatus displayFulfillmentStatus returnStatus
      customer { displayName email }
      currentTotalPriceSet { shopMoney { amount currencyCode } }
      totalRefundedSet { shopMoney { amount } }
      lineItems(first: 20) { nodes { title variantTitle quantity } }
      fulfillments(first: 10) {
        createdAt status displayStatus inTransitAt deliveredAt estimatedDeliveryAt
        trackingInfo(first: 5) { company number url }
      }
    }
  }
}"""

FEES_QUERY = """query AlfredOrderFees($first: Int!, $after: String, $q: String) {
  orders(first: $first, after: $after, query: $q) {
    nodes { id transactions(first: 10) { status fees { amount { amount } } } }
    pageInfo { hasNextPage endCursor }
  }
}"""

PAYOUTS_QUERY = """query AlfredPayouts($first: Int!) {
  shopifyPaymentsAccount {
    payouts(first: $first, reverse: true, sortKey: ISSUED_AT) {
      nodes { issuedAt status net { amount currencyCode } }
    }
  }
}"""

PRODUCTS_QUERY = """query AlfredProducts($first: Int!, $after: String) {
  products(first: $first, after: $after, sortKey: TITLE) {
    nodes {
      id title status totalInventory tracksInventory
      variants(first: 30) {
        nodes {
          id title sku price inventoryQuantity
          inventoryItem { tracked unitCost { amount } }
        }
      }
    }
    pageInfo { hasNextPage endCursor }
  }
}"""


def _json(r: httpx.Response) -> dict:
    try:
        body = r.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _raise_user_errors(payload: dict) -> None:
    errors = payload.get("userErrors") or []
    if errors:
        raise ShopifyError(
            "Shopify said: " + "; ".join(e.get("message", "") for e in errors)
        )
