"""The Store module's brain: turns Shopify data into answers.

Figures are worked out from orders (not Shopify's reports), so they match what
the owner sees on the Orders page: cancelled orders are left out, refunds are
subtracted, and profit uses each variant's "cost per item" where it's set.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from openjarvis.modules.store.shopify import (
    Credentials,
    ShopifyClient,
    ShopifyError,
    normalise_shop,
)

CACHE_SECONDS = 60
LATE_AFTER_DAYS = 2  # unshipped this long → an alert
TO_SHIP_SEARCH = (
    "status:open AND (fulfillment_status:unshipped OR fulfillment_status:partial)"
)

SECRET_TOKEN = "shopify_access_token"
SECRET_CLIENT_ID = "shopify_client_id"
SECRET_CLIENT_SECRET = "shopify_client_secret"


def _money(v) -> float:
    try:
        return float((v or {}).get("shopMoney", {}).get("amount") or 0)
    except (TypeError, ValueError):
        return 0.0


def _cost(line: dict) -> Optional[float]:
    try:
        amt = ((line.get("variant") or {}).get("inventoryItem") or {}).get("unitCost")
        return float(amt["amount"]) if amt and amt.get("amount") is not None else None
    except (TypeError, ValueError, KeyError):
        return None


@dataclass
class Period:
    label: str
    start: datetime


class StoreService:
    """One per server. Reads credentials when needed, caches briefly."""

    def __init__(
        self,
        modules,  # ModuleStore
        secrets,  # PersonalStore (get_secret / set_secret)
        client_factory: Callable[[Credentials], ShopifyClient] = ShopifyClient,
        key: str = "",  # "" is the workspace's first store; others have an id
    ) -> None:
        self.modules = modules
        self.secrets = secrets
        self.key = key
        self.client_factory = client_factory
        self._client: Optional[ShopifyClient] = None
        self._client_key: tuple = ()
        self._cache: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()

    # -- where this store's settings and keys live --------------------------------

    def _cfg(self) -> dict:
        cfg = self.modules.get("store")
        if not self.key:
            return cfg
        extra = (cfg.get("stores") or {}).get(self.key) or {}
        # Shared settings (like the low-stock level) come from the workspace.
        return {"low_stock_threshold": cfg.get("low_stock_threshold", 5), **extra}

    def _update(self, **values) -> None:
        if not self.key:
            self.modules.update("store", **values)
            return
        stores = dict(self.modules.get("store").get("stores") or {})
        stores[self.key] = {**(stores.get(self.key) or {}), **values}
        self.modules.update("store", stores=stores)

    def _secret(self, name: str) -> str:
        return name if not self.key else f"{name}:{self.key}"

    # -- connection ------------------------------------------------------------

    def credentials(self) -> Credentials:
        cfg = self._cfg()
        return Credentials(
            shop=cfg.get("shop", ""),
            access_token=self.secrets.get_secret(self._secret(SECRET_TOKEN)),
            client_id=self.secrets.get_secret(self._secret(SECRET_CLIENT_ID)),
            client_secret=self.secrets.get_secret(self._secret(SECRET_CLIENT_SECRET)),
        )

    def connected(self) -> bool:
        return self.credentials().complete

    def client(self) -> ShopifyClient:
        creds = self.credentials()
        key = (creds.shop, creds.access_token, creds.client_id, creds.client_secret)
        with self._lock:
            if self._client is None or key != self._client_key:
                self._client = self.client_factory(creds)
                self._client_key = key
                self._cache.clear()
            return self._client

    def connect(
        self,
        shop: str,
        access_token: str = "",
        client_id: str = "",
        client_secret: str = "",
    ) -> dict:
        """Check the details with Shopify, then save them. Returns the shop."""
        creds = Credentials(
            shop=normalise_shop(shop),
            access_token=access_token.strip(),
            client_id=client_id.strip(),
            client_secret=client_secret.strip(),
        )
        if not creds.complete:
            raise ShopifyError(
                "Add the client ID and secret from your Shopify app (or an "
                "Admin API access token)."
            )
        info = self.client_factory(creds).shop()  # raises if wrong
        self.secrets.set_secret(self._secret(SECRET_TOKEN), creds.access_token)
        self.secrets.set_secret(self._secret(SECRET_CLIENT_ID), creds.client_id)
        self.secrets.set_secret(self._secret(SECRET_CLIENT_SECRET), creds.client_secret)
        extra = {} if self.key else {"enabled": True}
        self._update(
            shop=creds.shop,
            shop_name=info.get("name", ""),
            currency=info.get("currencyCode", "USD"),
            timezone=info.get("ianaTimezone", "UTC"),
            connected_at=time.time(),
            **extra,
        )
        self.forget()
        return info

    def disconnect(self) -> None:
        for name in (SECRET_TOKEN, SECRET_CLIENT_ID, SECRET_CLIENT_SECRET):
            self.secrets.set_secret(self._secret(name), "")
        self._update(shop="", shop_name="", connected_at=None)
        self.forget()

    def forget(self) -> None:
        with self._lock:
            self._client = None
            self._cache.clear()

    # -- helpers ---------------------------------------------------------------

    def _cached(self, key: str, fn):
        now = time.monotonic()
        hit = self._cache.get(key)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
        value = fn()
        self._cache[key] = (now, value)
        return value

    def settings(self) -> dict:
        cfg = self._cfg()
        return {
            "key": self.key,
            "shop": cfg.get("shop", ""),
            "shop_name": cfg.get("shop_name", ""),
            "currency": cfg.get("currency", "USD"),
            "timezone": cfg.get("timezone", "UTC"),
            "low_stock_threshold": int(cfg.get("low_stock_threshold", 5)),
        }

    def tz(self):
        try:
            return ZoneInfo(self.settings()["timezone"])
        except Exception:  # noqa: BLE001 - unknown zone name
            return timezone.utc

    def now(self) -> datetime:
        return datetime.now(self.tz())

    def money(self, amount: float) -> str:
        cur = self.settings()["currency"]
        sym = {"USD": "$", "CAD": "$", "AUD": "$", "GBP": "£", "EUR": "€"}.get(cur)
        text = f"{amount:,.2f}"
        return f"{sym}{text}" if sym else f"{text} {cur}"

    def period(self, name: str) -> Period:
        now = self.now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if name == "today":
            return Period("today", midnight)
        if name == "yesterday":
            return Period("yesterday", midnight - timedelta(days=1))
        if name == "month":
            return Period("the last 30 days", midnight - timedelta(days=29))
        return Period("the last 7 days", midnight - timedelta(days=6))

    def _orders_since(self, start: datetime) -> list[dict]:
        iso = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return self._cached(
            f"orders:{iso}",
            lambda: self.client().orders(f"created_at:>='{iso}'", limit=1000),
        )

    # -- figures ---------------------------------------------------------------

    def sales(self, period_name: str = "week") -> dict:
        p = self.period(period_name)
        orders = [o for o in self._orders_since(p.start) if not o.get("cancelledAt")]
        if period_name == "yesterday":
            end = p.start + timedelta(days=1)
            orders = [o for o in orders if _parse(o["createdAt"]) < end]
        revenue = sum(_money(o.get("currentTotalPriceSet")) for o in orders)
        refunded = sum(_money(o.get("totalRefundedSet")) for o in orders)
        units: dict[str, int] = defaultdict(int)
        product_sales: dict[str, float] = defaultdict(float)
        profit = 0.0
        costed_sales = 0.0
        item_sales = 0.0
        for o in orders:
            for li in (o.get("lineItems") or {}).get("nodes", []):
                title = li.get("title", "?")
                qty = int(li.get("quantity") or 0)
                total = _money(li.get("discountedTotalSet"))
                units[title] += qty
                product_sales[title] += total
                item_sales += total
                cost = _cost(li)
                if cost is not None:
                    profit += total - cost * qty
                    costed_sales += total
        best = sorted(units.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        return {
            "period": p.label,
            "orders": len(orders),
            "revenue": round(revenue, 2),
            "refunded": round(refunded, 2),
            "average_order": round(revenue / len(orders), 2) if orders else 0.0,
            "best_sellers": [
                {"title": t, "units": n, "sales": round(product_sales[t], 2)}
                for t, n in best
            ],
            # Gross profit on items with a cost set (before ads, fees, shipping).
            "gross_profit": round(profit, 2) if costed_sales else None,
            "profit_coverage": round(costed_sales / item_sales, 2)
            if item_sales
            else 0.0,
        }

    def to_ship(self) -> list[dict]:
        orders = self._cached(
            "to_ship",
            lambda: self.client().orders(
                TO_SHIP_SEARCH,
                limit=250,
            ),
        )
        now = self.now()
        out = []
        for o in orders:
            if o.get("cancelledAt") or o.get("displayFulfillmentStatus") in (
                "FULFILLED",
                "RESTOCKED",
            ):
                continue
            created = _parse(o["createdAt"])
            age_days = (now - created).total_seconds() / 86400
            out.append(
                {
                    "id": o["id"],
                    "name": o["name"],
                    "created_at": o["createdAt"],
                    "age_days": round(age_days, 1),
                    "late": age_days >= LATE_AFTER_DAYS,
                    "total": _money(o.get("currentTotalPriceSet")),
                    "status": o.get("displayFulfillmentStatus"),
                    "paid": o.get("displayFinancialStatus"),
                    "items": [
                        f"{li.get('quantity')}× {li.get('title')}"
                        + (f" ({li['variantTitle']})" if li.get("variantTitle") else "")
                        for li in (o.get("lineItems") or {}).get("nodes", [])
                    ],
                }
            )
        out.sort(key=lambda o: o["created_at"])
        return out

    def returns(self) -> list[dict]:
        orders = self._orders_since(self.period("month").start)
        return [
            {"id": o["id"], "name": o["name"], "status": o.get("returnStatus")}
            for o in orders
            if o.get("returnStatus") in ("RETURN_REQUESTED", "IN_PROGRESS")
        ]

    def units_sold(self, days: int = 30) -> dict[str, int]:
        """Units sold per product title in the last ``days`` (not cancelled)."""
        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        since = now - timedelta(days=days)  # whole hours, so it caches
        units: dict[str, int] = defaultdict(int)
        for o in self._orders_since(since):
            if o.get("cancelledAt"):
                continue
            for li in (o.get("lineItems") or {}).get("nodes", []):
                units[li.get("title", "?")] += int(li.get("quantity") or 0)
        return dict(units)

    def products(self) -> list[dict]:
        raw = self._cached("products", lambda: self.client().products(limit=500))
        out = []
        for p in raw:
            for v in (p.get("variants") or {}).get("nodes", []):
                price = float(v.get("price") or 0)
                inv = v.get("inventoryItem") or {}
                cost = inv.get("unitCost")
                cost_f = float(cost["amount"]) if cost and cost.get("amount") else None
                out.append(
                    {
                        "product_id": p["id"],
                        "variant_id": v["id"],
                        "product": p.get("title", ""),
                        "variant": v.get("title", ""),
                        "name": p.get("title", "")
                        + (
                            f" ({v['title']})"
                            if v.get("title") and v["title"] != "Default Title"
                            else ""
                        ),
                        "status": p.get("status"),
                        "sku": v.get("sku") or "",
                        "price": price,
                        "cost": cost_f,
                        "margin": round(price - cost_f, 2)
                        if cost_f is not None
                        else None,
                        "margin_pct": round((price - cost_f) / price * 100, 1)
                        if cost_f is not None and price
                        else None,
                        "stock": v.get("inventoryQuantity"),
                        "tracked": bool(inv.get("tracked")),
                    }
                )
        return out

    def low_stock(self) -> list[dict]:
        limit = self.settings()["low_stock_threshold"]
        return [
            p
            for p in self.products()
            if p["status"] == "ACTIVE"
            and p["tracked"]
            and p["stock"] is not None
            and p["stock"] <= limit
        ]

    def find_products(self, text: str) -> list[dict]:
        words = [w for w in text.lower().split() if w]
        found = [
            p for p in self.products() if all(w in p["name"].lower() for w in words)
        ]
        return found

    def find_order(self, text: str) -> Optional[dict]:
        digits = "".join(ch for ch in text if ch.isdigit())
        if not digits:
            return None
        orders = self.client().orders(f"name:{digits}", limit=5)
        for o in orders:
            if o["name"].lstrip("#") == digits:
                return o
        return orders[0] if orders else None

    # -- words -------------------------------------------------------------

    def overview(self) -> dict:
        today = self.sales("today")
        week = self.sales("week")
        ship = self.to_ship()
        return {
            "store": self.settings(),
            "today": today,
            "week": week,
            "to_ship": ship,
            "returns": self.returns(),
            "low_stock": self.low_stock(),
        }

    def briefing(self) -> str:
        """The store part of the spoken briefing (a few sentences)."""
        y = self.sales("yesterday")
        t = self.sales("today")
        ship = self.to_ship()
        late = [o for o in ship if o["late"]]
        returns = self.returns()
        low = self.low_stock()
        parts = []
        if y["orders"]:
            parts.append(
                f"Yesterday you made {self.money(y['revenue'])} from "
                f"{_n(y['orders'], 'order')}."
            )
        else:
            parts.append("There were no orders yesterday.")
        if t["orders"]:
            parts.append(
                f"So far today, {_n(t['orders'], 'order')} "
                f"for {self.money(t['revenue'])}."
            )
        if ship:
            verb = "needs" if len(ship) == 1 else "need"
            s = f"{_n(len(ship), 'order')} {verb} shipping"
            if late:
                s += f", {len(late)} of them more than {LATE_AFTER_DAYS} days old"
            parts.append(s + ".")
        else:
            parts.append("Everything has shipped.")
        if returns:
            parts.append(f"{_n(len(returns), 'customer')} asked to return something.")
        if low:
            names = ", ".join(p["name"] for p in low[:3])
            parts.append(f"Running low on {names}.")
        return " ".join(parts)

    def order_spike(self, days: int = 14) -> Optional[dict]:
        """Orders so far today against the usual count by this time of day.

        A spike is at least 5 orders and at least twice the average of the
        last ``days`` days up to the same time. None when there's no spike.
        """
        now = self.now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        since = now - midnight
        orders = [
            o
            for o in self._orders_since(midnight - timedelta(days=days))
            if not o.get("cancelledAt")
        ]
        today = 0
        before = 0
        for o in orders:
            at = _parse(o["createdAt"]).astimezone(now.tzinfo)
            if at >= midnight:
                today += 1
                continue
            start = at.replace(hour=0, minute=0, second=0, microsecond=0)
            if at - start <= since:
                before += 1
        usual = before / days
        if today < 5 or today < 2 * usual:
            return None
        return {"today": today, "usual": round(usual, 1), "days": days}

    def alerts(self) -> list[dict]:
        out = []
        spike = self.order_spike()
        if spike:
            day = self.now().date().isoformat()
            out.append(
                {
                    "id": f"store:spike:{day}",
                    "title": f"Orders are up today: {spike['today']} so far",
                    "body": f"Usually about {spike['usual']:g} by this time "
                    f"(average of the last {spike['days']} days).",
                    "link": "/store",
                    "category": "store.spike",
                }
            )
        for o in self.to_ship():
            if o["late"]:
                out.append(
                    {
                        "id": f"store:late:{o['id']}",
                        "title": f"Order {o['name']} still not shipped",
                        "body": f"Placed {o['age_days']:.0f} days ago: "
                        + ", ".join(o["items"][:2]),
                        "link": "/store",
                    }
                )
        for r in self.returns():
            out.append(
                {
                    "id": f"store:return:{r['id']}",
                    "title": f"Return requested on {r['name']}",
                    "body": "A customer asked to send something back.",
                    "link": "/store",
                }
            )
        for p in self.low_stock():
            out.append(
                {
                    "id": f"store:low:{p['variant_id']}:{p['stock']}",
                    "title": f"Low stock: {p['name']}",
                    "body": f"{p['stock']} left.",
                    "link": "/store",
                }
            )
        return out


def _parse(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _n(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"
