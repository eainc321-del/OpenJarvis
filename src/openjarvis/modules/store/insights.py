"""Net profit, store comparison, payouts and opportunities (Phase D).

Net profit = item sales - refunds - cost of the items - payment fees - ad
spend. Each part comes from Shopify except ad spend, which the owner enters
(the Meta and TikTok APIs need their app review first). When a part is
missing, the figure says so ("incomplete") instead of looking better than it
is: items without a "cost per item", days without ad spend entered, or fees
Shopify wouldn't give.

Opportunities are worked out from the last 28 days of orders by fixed rules,
with the numbers behind each one.
"""

from __future__ import annotations

import statistics
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
from typing import Optional

from openjarvis.modules.store.service import StoreService, _cost, _money, _parse

PLATFORMS = ("meta", "tiktok", "google", "other")
PERIOD_DAYS = {"week": 7, "month": 30}


class InsightError(ValueError):
    pass


# -- ad spend, entered by the owner -------------------------------------------------


def ad_entries(modules) -> list[dict]:
    return list(modules.get("store").get("ad_spend") or [])


def add_ad_spend(
    modules, store: str, platform: str, start: str, end: str, amount: float
) -> dict:
    if platform not in PLATFORMS:
        raise InsightError("Platform is Meta, TikTok, Google or other.")
    try:
        d0, d1 = date.fromisoformat(start), date.fromisoformat(end or start)
    except ValueError:
        raise InsightError("Dates look like 2026-12-17.") from None
    if d1 < d0 or (d1 - d0).days > 92:
        raise InsightError("Enter up to three months at a time, start before end.")
    if not 0 <= float(amount) <= 10_000_000:
        raise InsightError("That amount doesn't look right.")
    entry = {
        "id": uuid.uuid4().hex[:8],
        "store": store,
        "platform": platform,
        "start": d0.isoformat(),
        "end": d1.isoformat(),
        "amount": round(float(amount), 2),
    }
    modules.update("store", ad_spend=[*ad_entries(modules), entry][-500:])
    return entry


def delete_ad_spend(modules, entry_id: str) -> bool:
    items = ad_entries(modules)
    keep = [e for e in items if e["id"] != entry_id]
    modules.update("store", ad_spend=keep)
    return len(keep) != len(items)


def _ad_spend(modules, store: str, d0: date, d1: date) -> tuple[float, int]:
    """Spend falling in [d0, d1) (spread evenly over each entry's days), and
    how many of those days have any entry."""
    total = 0.0
    covered: set[date] = set()
    for e in ad_entries(modules):
        if e.get("store", "") != store:
            continue
        s, f = date.fromisoformat(e["start"]), date.fromisoformat(e["end"])
        days = (f - s).days + 1
        per_day = float(e["amount"]) / days
        for i in range(days):
            day = s + timedelta(days=i)
            if d0 <= day < d1:
                total += per_day
                covered.add(day)
    return round(total, 2), len(covered)


# -- net profit -----------------------------------------------------------------------


def _window(svc: StoreService, period: str, back: int = 0):
    days = PERIOD_DAYS.get(period)
    if days is None:
        raise InsightError("Period is week or month.")
    now = svc.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = midnight + timedelta(days=1) - timedelta(days=days * back)
    start = end - timedelta(days=days)
    return start, min(end, now) if back == 0 else end


def _orders_in(svc: StoreService, start: datetime, end: datetime) -> list[dict]:
    orders = svc._orders_since(start)
    return [
        o
        for o in orders
        if not o.get("cancelledAt") and start <= _parse(o["createdAt"]) < end
    ]


def _fees(svc: StoreService, start: datetime, end: datetime) -> Optional[dict]:
    a = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    b = end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        return svc._cached(
            f"fees:{a}:{b}",
            lambda: svc.client().order_fees(
                f"created_at:>='{a}' AND created_at:<'{b}'"
            ),
        )
    except Exception:  # noqa: BLE001 - shown as "incomplete"
        return None


def profit(svc: StoreService, modules, period: str = "week", back: int = 0) -> dict:
    start, end = _window(svc, period, back)
    orders = _orders_in(svc, start, end)
    item_sales = refunds = cogs = costed = 0.0
    for o in orders:
        refunds += _money(o.get("totalRefundedSet"))
        for li in (o.get("lineItems") or {}).get("nodes", []):
            total = _money(li.get("discountedTotalSet"))
            item_sales += total
            cost = _cost(li)
            if cost is not None:
                cogs += cost * int(li.get("quantity") or 0)
                costed += total
    fee_map = _fees(svc, start, end) if orders else {}
    fees = (
        sum(fee_map.get(o["id"], 0.0) for o in orders) if fee_map is not None else 0.0
    )
    d0, d1 = start.date(), (end - timedelta(microseconds=1)).date() + timedelta(days=1)
    ads, ad_days = _ad_spend(modules, svc.key, d0, d1)
    span = (d1 - d0).days
    missing = []
    if item_sales and costed < item_sales - 0.005:
        share = round(100 * (1 - costed / item_sales))
        missing.append(
            f"No cost per item on {share}% of sales, so their cost isn't taken off."
        )
    if ad_days < span:
        missing.append(
            "No ad spend entered for "
            + (
                "these days."
                if not ad_days
                else f"{span - ad_days} of the {span} days."
            )
        )
    if fee_map is None:
        missing.append("Shopify didn't give the payment fees.")
    net = item_sales - refunds - cogs - fees - ads
    return {
        "store": svc.settings()["shop_name"] or svc.settings()["shop"],
        "key": svc.key,
        "period": period,
        "from": d0.isoformat(),
        "to": (d1 - timedelta(days=1)).isoformat(),
        "orders": len(orders),
        "item_sales": round(item_sales, 2),
        "refunds": round(refunds, 2),
        "cost_of_items": round(cogs, 2),
        "fees": round(fees, 2),
        "ad_spend": ads,
        "net_profit": round(net, 2),
        "margin_pct": round(100 * net / item_sales, 1) if item_sales else None,
        "incomplete": missing,
        "currency": svc.settings()["currency"],
    }


def _change(now: float, before: float) -> Optional[float]:
    if not before:
        return None
    return round(100 * (now - before) / abs(before), 1)


def compare(stores: list[StoreService], modules, period: str = "week") -> dict:
    rows = []
    for svc in stores:
        try:
            cur = profit(svc, modules, period)
            prev = profit(svc, modules, period, back=1)
        except Exception as exc:  # noqa: BLE001 - one shop down shouldn't hide others
            rows.append(
                {
                    "store": svc.settings()["shop_name"] or svc.settings()["shop"],
                    "key": svc.key,
                    "error": str(exc),
                }
            )
            continue
        rows.append(
            {
                **cur,
                "previous": prev,
                "sales_change_pct": _change(cur["item_sales"], prev["item_sales"]),
                "orders_change_pct": _change(cur["orders"], prev["orders"]),
                "net_change_pct": _change(cur["net_profit"], prev["net_profit"]),
            }
        )
    currencies = {r.get("currency") for r in rows if r.get("currency")}
    total = None
    if len(currencies) == 1 and all("error" not in r for r in rows):
        total = {
            k: round(sum(r[k] for r in rows), 2)
            for k in (
                "item_sales",
                "refunds",
                "cost_of_items",
                "fees",
                "ad_spend",
                "net_profit",
            )
        }
        total["orders"] = sum(r["orders"] for r in rows)
        total["incomplete"] = any(r["incomplete"] for r in rows)
    return {
        "period": period,
        "stores": rows,
        "total": total,
        "mixed_currencies": len(currencies) > 1,
    }


# -- payouts ------------------------------------------------------------------------------  # noqa: E501


def payouts(svc: StoreService) -> dict:
    try:
        items = svc._cached("payouts", lambda: svc.client().payouts(10))
    except Exception as exc:  # noqa: BLE001 - explained to the owner
        text = str(exc)
        if (
            "access" in text.lower()
            or "scope" in text.lower()
            or "denied" in text.lower()
        ):
            return {
                "available": False,
                "message": "Add the read_shopify_payments_payouts access to your "
                "Shopify app (Dev Dashboard), release it and update it in Shopify, "
                "to see payouts here.",
            }
        return {"available": False, "message": f"Couldn't read payouts: {text}"}
    return {
        "available": True,
        "payouts": [
            {
                "date": p.get("issuedAt"),
                "status": str(p.get("status") or "").lower(),
                "amount": float((p.get("net") or {}).get("amount") or 0),
                "currency": (p.get("net") or {}).get("currencyCode"),
            }
            for p in items
        ],
    }


# -- opportunities ----------------------------------------------------------------------  # noqa: E501


def opportunities(svc: StoreService) -> dict:
    now = svc.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    split = midnight + timedelta(days=1) - timedelta(days=14)
    start = split - timedelta(days=14)
    orders = [o for o in svc._orders_since(start) if not o.get("cancelledAt")]
    recent: Counter = Counter()
    before: Counter = Counter()
    sales: dict[str, float] = defaultdict(float)
    qty_lines: dict[str, list[int]] = defaultdict(list)
    pairs: Counter = Counter()
    for o in orders:
        when = _parse(o["createdAt"])
        titles = set()
        for li in (o.get("lineItems") or {}).get("nodes", []):
            t = li.get("title", "?")
            q = int(li.get("quantity") or 0)
            (recent if when >= split else before)[t] += q
            sales[t] += _money(li.get("discountedTotalSet"))
            qty_lines[t].append(q)
            titles.add(t)
        for a, b in combinations(sorted(titles), 2):
            pairs[(a, b)] += 1
    rising, falling = [], []
    for t in set(recent) | set(before):
        n, p = recent[t], before[t]
        if n >= 3 and n >= 1.5 * p:
            rising.append(
                {
                    "product": t,
                    "last_14_days": n,
                    "previous_14_days": p,
                    "why": f"{n} sold in the last 14 days, {p} in the 14 before.",
                }
            )
        elif p >= 3 and n <= 0.5 * p:
            falling.append(
                {
                    "product": t,
                    "last_14_days": n,
                    "previous_14_days": p,
                    "why": f"{n} sold in the last 14 days, down from {p}.",
                }
            )
    rising.sort(key=lambda r: -r["last_14_days"])
    falling.sort(key=lambda r: r["last_14_days"] - r["previous_14_days"])
    products = [
        p
        for p in svc.products()
        if p["status"] == "ACTIVE" and p["margin_pct"] is not None
    ]
    margins = [p["margin_pct"] for p in products]
    median = statistics.median(margins) if margins else None
    outliers = []
    for p in products:
        if p["margin_pct"] < 15 or (
            median is not None and p["margin_pct"] < median - 25
        ):
            outliers.append(
                {
                    "product": p["name"],
                    "margin_pct": p["margin_pct"],
                    "price": p["price"],
                    "cost": p["cost"],
                    "why": f"Margin {p['margin_pct']}% (your products' median is "
                    f"{round(median, 1)}%).",
                }
            )
    outliers.sort(key=lambda r: r["margin_pct"])
    bundles = [
        {
            "products": [a, b],
            "orders_together": n,
            "why": f"Bought together in {n} orders in the last 28 days.",
        }
        for (a, b), n in pairs.most_common(5)
        if n >= 2
    ]
    multipacks = [
        {
            "product": t,
            "average_quantity": round(statistics.fmean(qs), 1),
            "why": f"Customers buy {round(statistics.fmean(qs), 1)} at a time on "
            f"average ({len(qs)} orders): a multipack could suit them.",
        }
        for t, qs in qty_lines.items()
        if len(qs) >= 3 and statistics.fmean(qs) >= 1.5
    ]
    return {
        "store": svc.settings()["shop_name"] or svc.settings()["shop"],
        "rising": rising[:5],
        "falling": falling[:5],
        "low_margin": outliers[:5],
        "bundles": bundles,
        "multipacks": multipacks[:5],
        "based_on": f"{len(orders)} orders in the last 28 days",
    }
