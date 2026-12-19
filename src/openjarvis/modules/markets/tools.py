"""Tools Alfred uses for the owner's watchlist. Research only: no trading.

These only change Alfred's own watchlist and alerts on this computer, so they
need no approval.
"""

from __future__ import annotations

import json
from typing import Any

from openjarvis.core.types import ToolResult
from openjarvis.modules.markets.service import DISCLAIMER, MarketsService, usd
from openjarvis.modules.markets.sources import MarketDataError
from openjarvis.tools._stubs import BaseTool, ToolSpec


def _obj(props: dict[str, Any], required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


_SYMBOL = {
    "type": "string",
    "description": "Ticker or name, e.g. AAPL, Nvidia, BTC, Solana, EUR/USD, "
    "S&P 500, gold",
}


class _MarketsTool(BaseTool):
    name = ""
    description = ""
    parameters: dict = _obj({})

    def __init__(self, service: MarketsService) -> None:
        self.service = service
        self.tool_id = self.name

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
            category="markets",
            timeout_seconds=45.0,
        )

    def execute(self, **params: Any) -> ToolResult:
        try:
            out = self.run(**params)
        except (MarketDataError, ValueError) as exc:
            return ToolResult(self.name, str(exc), success=False)
        except Exception as exc:  # noqa: BLE001 - reported to the model
            return ToolResult(self.name, f"Market data failed: {exc}", success=False)
        text = out if isinstance(out, str) else json.dumps(out, default=str)
        return ToolResult(self.name, text)

    def run(self, **params: Any) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError


class MarketsWatchlist(_MarketsTool):
    name = "markets_watchlist"
    description = (
        "Prices on the user's stock and crypto watchlist: price, today's change, "
        "7- and 30-day change (crypto), and their price alerts."
    )

    def run(self, **_: Any) -> dict:
        rows = self.service.quotes()
        if not rows:
            return {"watchlist": [], "note": "The watchlist is empty."}
        return {
            "watchlist": [
                {
                    "name": q["name"],
                    "symbol": q["symbol"],
                    "kind": q["kind"],
                    "price": usd(q["price"]) if q["price"] is not None else None,
                    "change_today_pct": q["change_day"],
                    "change_7d_pct": q["change_7d"],
                    "change_30d_pct": q["change_30d"],
                    **({"problem": q["error"]} if q["error"] else {}),
                }
                for q in rows
            ],
            "alerts": [
                f"{r['name']} {r['direction']} {usd(r['price'])}"
                for r in self.service.rules()
            ],
            "note": DISCLAIMER,
        }


class MarketsResearch(_MarketsTool):
    name = "markets_research"
    description = (
        "Research one stock or coin: what it is, key numbers (valuation, "
        "52-week range, returns), analyst ratings, next earnings and recent "
        "news for stocks; rank, supply and distance from its high for coins. "
        "Works for symbols not on the watchlist too."
    )
    parameters = _obj({"symbol": _SYMBOL}, ["symbol"])

    def run(self, symbol: str = "", **_: Any) -> dict:
        r = self.service.research(symbol)
        return {k: v for k, v in r.items() if v not in (None, [], "")}


class MarketsAdd(_MarketsTool):
    name = "markets_watchlist_add"
    description = "Add a stock or coin to the user's watchlist."
    parameters = _obj(
        {
            "symbol": _SYMBOL,
            "kind": {
                "type": "string",
                "enum": ["stock", "crypto"],
                "description": "Only if it could be either",
            },
        },
        ["symbol"],
    )

    def run(self, symbol: str = "", kind: str = "", **_: Any) -> str:
        w = self.service.add(symbol, kind)
        name = w.get("name") or w["symbol"]
        return f"Added {name} ({w['symbol']}, {w['kind']}) to the watchlist."


class MarketsRemove(_MarketsTool):
    name = "markets_watchlist_remove"
    description = "Take a stock or coin off the user's watchlist (and its alerts)."
    parameters = _obj({"symbol": _SYMBOL}, ["symbol"])

    def run(self, symbol: str = "", **_: Any) -> str:
        w = self.service.remove(symbol)
        if w is None:
            return f"'{symbol}' isn't on the watchlist."
        return f"Removed {w.get('name') or w['symbol']} from the watchlist."


class MarketsSetAlert(_MarketsTool):
    name = "markets_set_alert"
    description = (
        "Pop up an alert when a stock or coin goes above or below a price "
        "(adds it to the watchlist if needed)."
    )
    parameters = _obj(
        {
            "symbol": _SYMBOL,
            "direction": {"type": "string", "enum": ["above", "below"]},
            "price": {"type": "number"},
        },
        ["symbol", "direction", "price"],
    )

    def run(
        self, symbol: str = "", direction: str = "", price: float = 0, **_: Any
    ) -> str:
        r = self.service.add_rule(symbol, str(direction).lower(), price)
        return (
            f"I'll alert you when {r['name']} goes {r['direction']} {usd(r['price'])}."
        )


class MarketsTechnicals(_MarketsTool):
    name = "markets_technicals"
    description = (
        "Price history analysis for a stock, fund, currency pair or coin: 50- "
        "and 200-day averages, RSI, MACD, volatility, largest fall, 1-year "
        "range, support and resistance. Describes the past; never a prediction."
    )
    parameters = _obj({"symbol": _SYMBOL}, ["symbol"])

    def run(self, symbol: str = "", **_: Any) -> dict:
        t = self.service.technicals(symbol)
        return {
            k: t[k]
            for k in ("symbol", "name", "tracks", "source", "as_of", "summary", "note")
        }


class MarketsFundamentals(_MarketsTool):
    name = "markets_fundamentals"
    description = (
        "A US company's reported figures from its SEC filings: revenue, profit, "
        "cash flow, debt, ratios and recent 10-K, 10-Q and 8-K filings with links."
    )
    parameters = _obj({"symbol": _SYMBOL}, ["symbol"])

    def run(self, symbol: str = "", **_: Any) -> dict:
        f = self.service.fundamentals(symbol)
        if not f.get("available"):
            return f
        years = [
            {
                k: y.get(k)
                for k in (
                    "year_end",
                    "revenue",
                    "net_income",
                    "eps_diluted",
                    "free_cash_flow",
                )
            }
            for y in f["years"]
        ]
        return {
            "company": f["company"],
            "years": years,
            "ratios": f["ratios"],
            "market_cap": f["market_cap"],
            "filings": f["filings"][:5],
            "source": f["source"],
            "fetched": f["fetched"],
        }


class MarketsScreen(_MarketsTool):
    name = "markets_sharia_screen"
    description = (
        "Run the owner's Sharia screen on a stock: business activity and "
        "financial ratios against their chosen standard, each test shown. A "
        "screen, not a ruling."
    )
    parameters = _obj({"symbol": _SYMBOL}, ["symbol"])

    def run(self, symbol: str = "", **_: Any) -> dict:
        return self.service.screen(symbol)


class MarketsReport(_MarketsTool):
    name = "markets_report"
    description = (
        "An opportunity report: thesis, bull, neutral and bear cases, risks and "
        "what's uncertain, written only from dated, sourced facts. Takes up to a "
        "minute. Research, not advice."
    )
    parameters = _obj({"symbol": _SYMBOL}, ["symbol"])

    def run(self, symbol: str = "", **_: Any) -> dict:
        r = self.service.report(symbol)
        return {
            k: r.get(k)
            for k in (
                "name",
                "made",
                "narrative",
                "problems",
                "gaps",
                "sources",
                "message",
                "note",
            )
        }


class MarketsPortfolio(_MarketsTool):
    name = "markets_portfolio"
    description = (
        "The owner's holdings as they entered them: value, gain since cost, "
        "weights and concentration. Read-only."
    )

    def run(self, **_: Any) -> dict:
        p = self.service.portfolio()
        return {
            "holdings": [
                {
                    k: r.get(k)
                    for k in (
                        "name",
                        "symbol",
                        "quantity",
                        "price",
                        "value",
                        "gain_pct",
                        "weight",
                    )
                }
                for r in p["rows"]
            ],
            **{k: p[k] for k in ("total", "gain", "missing", "concentration", "note")},
        }


TOOL_CLASSES = (
    MarketsWatchlist,
    MarketsResearch,
    MarketsAdd,
    MarketsRemove,
    MarketsSetAlert,
    MarketsTechnicals,
    MarketsFundamentals,
    MarketsScreen,
    MarketsReport,
    MarketsPortfolio,
)
TOOL_NAMES = frozenset(c.name for c in TOOL_CLASSES)


def markets_tools(service: MarketsService) -> list[BaseTool]:
    return [cls(service) for cls in TOOL_CLASSES]
