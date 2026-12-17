"""Pretend CoinGecko and Finnhub, so tests never touch the real services."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from openjarvis.modules.markets.sources import CoinGecko, Finnhub

GOOD_KEY = "demo-finnhub-key"

COINS = {
    "bitcoin": {
        "symbol": "btc",
        "name": "Bitcoin",
        "rank": 1,
        "price": 45000.0,
        "day": 2.5,
        "w": 6.0,
        "m": -3.0,
    },
    "solana": {
        "symbol": "sol",
        "name": "Solana",
        "rank": 7,
        "price": 57.09,
        "day": -6.2,
        "w": -9.0,
        "m": 12.0,
    },
    "apple-token": {
        "symbol": "aapl",
        "name": "Apple Token",
        "rank": None,
        "price": 0.0001,
        "day": 0.0,
        "w": 0.0,
        "m": 0.0,
    },
}

STOCKS = {
    "AAPL": {"name": "Apple Inc", "c": 200.0, "dp": 1.2, "industry": "Technology"},
    "NVDA": {"name": "NVIDIA Corp", "c": 900.0, "dp": -7.5, "industry": "Semis"},
}


class FakeMarkets:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.crypto_down = False

    # -- CoinGecko ---------------------------------------------------------------

    def _gecko(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v3")
        q = request.url.params
        if self.crypto_down:
            return httpx.Response(429)
        if path == "/search":
            text = q["query"].lower()
            coins = [
                {
                    "id": cid,
                    "symbol": c["symbol"].upper(),
                    "name": c["name"],
                    "market_cap_rank": c["rank"],
                }
                for cid, c in COINS.items()
                if text in (c["symbol"], c["name"].lower()) or text in cid
            ]
            return httpx.Response(200, json={"coins": coins})
        if path == "/coins/markets":
            out = []
            for cid in q["ids"].split(","):
                c = COINS[cid]
                out.append(
                    {
                        "id": cid,
                        "symbol": c["symbol"],
                        "name": c["name"],
                        "current_price": c["price"],
                        "market_cap_rank": c["rank"],
                        "price_change_percentage_24h": c["day"],
                        "price_change_percentage_7d_in_currency": c["w"],
                        "price_change_percentage_30d_in_currency": c["m"],
                        "sparkline_in_7d": {
                            "price": [c["price"] + i for i in range(168)]
                        },
                    }
                )
            return httpx.Response(200, json=out)
        if path.startswith("/coins/"):
            cid = path.split("/")[2]
            c = COINS[cid]
            return httpx.Response(
                200,
                json={
                    "name": c["name"],
                    "market_cap_rank": c["rank"],
                    "categories": ["Layer 1"],
                    "genesis_date": "2009-01-03",
                    "description": {
                        "en": "<b>Bitcoin</b> is a coin. It is old. Third. "
                        "Fourth sentence."
                    },
                    "links": {"homepage": ["https://bitcoin.org"]},
                    "market_data": {
                        "current_price": {"usd": c["price"]},
                        "market_cap": {"usd": 9e11},
                        "ath": {"usd": 69000},
                        "ath_change_percentage": {"usd": -34.8},
                        "price_change_percentage_24h": c["day"],
                        "circulating_supply": 19.5e6,
                        "max_supply": 21e6,
                    },
                },
            )
        return httpx.Response(404)

    # -- Finnhub -------------------------------------------------------------------

    def _finnhub(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("X-Finnhub-Token") != GOOD_KEY:
            return httpx.Response(401, json={"error": "Invalid API key"})
        path = request.url.path.removeprefix("/api/v1")
        q = request.url.params
        sym = q.get("symbol", "")
        s = STOCKS.get(sym)
        if path == "/quote":
            if not s:
                return httpx.Response(200, json={"c": 0, "dp": None})
            return httpx.Response(200, json={"c": s["c"], "dp": s["dp"], "pc": 1})
        if path == "/stock/profile2":
            if not s:
                return httpx.Response(200, json={})
            return httpx.Response(
                200,
                json={
                    "name": s["name"],
                    "finnhubIndustry": s["industry"],
                    "exchange": "NASDAQ",
                    "country": "US",
                    "marketCapitalization": 3e6,
                    "weburl": "https://example.com",
                    "ipo": "1980-12-12",
                },
            )
        if path == "/stock/metric":
            return httpx.Response(
                200,
                json={
                    "metric": {
                        "peTTM": 30.123,
                        "52WeekHigh": 260,
                        "52WeekLow": 160,
                        "52WeekPriceReturnDaily": 12.5,
                    }
                },
            )
        if path == "/stock/recommendation":
            return httpx.Response(
                200,
                json=[
                    {
                        "period": "2026-12-01",
                        "strongBuy": 10,
                        "buy": 20,
                        "hold": 8,
                        "sell": 1,
                        "strongSell": 0,
                    },
                ],
            )
        if path == "/calendar/earnings":
            return httpx.Response(
                200,
                json={
                    "earningsCalendar": [
                        {"date": "2027-02-01"},
                        {"date": "2027-01-28"},
                    ]
                },
            )
        if path == "/company-news":
            ts = int(datetime(2026, 12, 16, tzinfo=timezone.utc).timestamp())
            return httpx.Response(
                200,
                json=[
                    {
                        "headline": "Apple does a thing",
                        "source": "Wire",
                        "url": "https://news.example/1",
                        "datetime": ts,
                    },
                ],
            )
        if path == "/search":
            text = q["q"].lower()
            return httpx.Response(
                200,
                json={
                    "result": [
                        {
                            "symbol": k,
                            "description": v["name"].upper(),
                            "type": "Common Stock",
                        }
                        for k, v in STOCKS.items()
                        if text in v["name"].lower()
                    ]
                },
            )
        return httpx.Response(404)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if request.url.host == "api.coingecko.com":
            return self._gecko(request)
        if request.url.host == "finnhub.io":
            return self._finnhub(request)
        return httpx.Response(404)

    def crypto_factory(self):
        def make():
            gecko = CoinGecko(transport=httpx.MockTransport(self.handler))
            gecko.RETRY_AFTER = 0  # no waiting in tests
            return gecko

        return make

    def stocks_factory(self):
        return lambda key: Finnhub(key, transport=httpx.MockTransport(self.handler))
