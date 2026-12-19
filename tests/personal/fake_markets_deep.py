"""Pretend Twelve Data, SEC EDGAR and CoinGecko history (never the real ones).

All companies and figures here are made up for tests.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta

import httpx

from openjarvis.modules.markets.sources import Edgar, TwelveData
from tests.personal.fake_markets import FakeMarkets

HISTORY_KEY = "demo-twelve-key"
END = date(2026, 12, 16)


def walk(n: int, end_price: float, seed: int) -> list[float]:
    rnd = random.Random(seed)
    p = [1.0]
    for _ in range(n - 1):
        p.append(p[-1] * math.exp(rnd.gauss(0.0005, 0.015)))
    scale = end_price / p[-1]
    return [x * scale for x in p]


def candles(symbol: str, n: int) -> list[dict]:
    end = {"AAPL": 200.0, "BUD": 60.0, "SPY": 600.0, "EUR/USD": 1.08}.get(symbol, 50.0)
    closes = walk(n, end, sum(map(ord, symbol)))
    out = []
    for i, c in enumerate(closes):
        d = END - timedelta(days=n - 1 - i)
        out.append(
            {
                "datetime": d.isoformat(),
                "open": f"{c * 0.995:.5f}",
                "high": f"{c * 1.01:.5f}",
                "low": f"{c * 0.99:.5f}",
                "close": f"{c:.5f}",
                "volume": "" if "/" in symbol else "1000000",
            }
        )
    return out


def fy(year: int, val: float, form: str = "10-K", days: int = 364) -> dict:
    end = date(year, 9, 28)
    return {
        "start": (end - timedelta(days=days)).isoformat(),
        "end": end.isoformat(),
        "val": val,
        "form": form,
        "fy": year,
        "fp": "FY" if form == "10-K" else "Q3",
        "filed": date(year, 11, 1).isoformat(),
        "accn": f"0000000001-{year % 100:02d}-000001",
    }


def point(year: int, val: float, month: int = 9) -> dict:
    return {
        "end": date(year, month, 28).isoformat(),
        "val": val,
        "form": "10-K" if month == 9 else "10-Q",
        "fy": year,
        "fp": "FY",
        "filed": date(year, month + 1, 30).isoformat(),
        "accn": f"0000000001-{year % 100:02d}-00000{month}",
    }


def flows(rows: list[dict]) -> dict:
    return {"units": {"USD": rows}}


COMPANIES = {
    # A made-up hardware maker: passes the screen.
    "AAPL": {
        "cik": 1111,
        "name": "Example Devices Inc.",
        "sic": "3571",
        "industry": "Electronic Computers",
        "facts": {
            "Revenues": flows(
                [
                    fy(2023, 380e9),
                    fy(2024, 390e9),
                    fy(2025, 410e9),
                    fy(2025, 95e9, "10-Q", 91),
                    fy(2026, 430e9),
                ]
            ),
            "NetIncomeLoss": flows([fy(2024, 95e9), fy(2025, 100e9), fy(2026, 108e9)]),
            "EarningsPerShareDiluted": {
                "units": {"USD/shares": [fy(2025, 6.5), fy(2026, 7.0)]}
            },
            "NetCashProvidedByUsedInOperatingActivities": flows([fy(2026, 120e9)]),
            "PaymentsToAcquirePropertyPlantAndEquipment": flows([fy(2026, 10e9)]),
            "InvestmentIncomeInterest": flows([fy(2026, 4e9)]),
            "Assets": flows(
                [point(2025, 350e9), point(2026, 360e9), point(2026, 355e9, 6)]
            ),
            "Liabilities": flows([point(2026, 280e9)]),
            "StockholdersEquity": flows([point(2026, 80e9)]),
            "CashAndCashEquivalentsAtCarryingValue": flows([point(2026, 30e9)]),
            "MarketableSecuritiesCurrent": flows([point(2026, 30e9)]),
            "AccountsReceivableNetCurrent": flows([point(2026, 33e9)]),
            "LongTermDebtNoncurrent": flows([point(2026, 90e9)]),
            "LongTermDebtCurrent": flows([point(2026, 10e9)]),
        },
        "shares": 15e9,
    },
    # A made-up brewer: fails on business activity.
    "BUD": {
        "cik": 2222,
        "name": "Example Brewing Co.",
        "sic": "2082",
        "industry": "Malt Beverages",
        "facts": {
            "Revenues": flows([fy(2025, 50e9), fy(2026, 52e9)]),
            "Assets": flows([point(2026, 200e9)]),
            "CashAndCashEquivalentsAtCarryingValue": flows([point(2026, 10e9)]),
            "LongTermDebtNoncurrent": flows([point(2026, 70e9)]),
        },
        "shares": 2e9,
    },
}


class FakeDeep(FakeMarkets):
    def __init__(self) -> None:
        super().__init__()
        self.twelve_calls = 0
        self.sec_agents: list[str] = []

    def _twelve(self, request: httpx.Request) -> httpx.Response:
        self.twelve_calls += 1
        if request.headers.get("Authorization") != f"apikey {HISTORY_KEY}":
            return httpx.Response(
                200, json={"code": 401, "message": "bad key", "status": "error"}
            )
        q = request.url.params
        sym = q["symbol"]
        if sym == "NOPE":
            return httpx.Response(
                200,
                json={"code": 404, "message": "symbol not found", "status": "error"},
            )
        if request.url.path == "/time_series":
            n = int(q.get("outputsize", 30))
            return httpx.Response(
                200, json={"meta": {"symbol": sym}, "values": candles(sym, n)}
            )
        if request.url.path == "/quote":
            return httpx.Response(
                200,
                json={"symbol": sym, "close": "1.08310", "percent_change": "0.42"},
            )
        return httpx.Response(404)

    def _sec(self, request: httpx.Request) -> httpx.Response:
        self.sec_agents.append(request.headers.get("User-Agent", ""))
        path = request.url.path
        if path == "/files/company_tickers.json":
            return httpx.Response(
                200,
                json={
                    str(i): {"cik_str": c["cik"], "ticker": t, "title": c["name"]}
                    for i, (t, c) in enumerate(COMPANIES.items())
                },
            )
        for c in COMPANIES.values():
            cik = f"CIK{c['cik']:010d}.json"
            if path == f"/api/xbrl/companyfacts/{cik}":
                return httpx.Response(
                    200,
                    json={
                        "cik": c["cik"],
                        "facts": {
                            "us-gaap": c["facts"],
                            "dei": {
                                "EntityCommonStockSharesOutstanding": {
                                    "units": {"shares": [point(2026, c["shares"], 10)]}
                                }
                            },
                        },
                    },
                )
            if path == f"/submissions/{cik}":
                return httpx.Response(
                    200,
                    json={
                        "name": c["name"],
                        "sic": c["sic"],
                        "sicDescription": c["industry"],
                        "fiscalYearEnd": "0928",
                        "filings": {
                            "recent": {
                                "form": ["8-K", "4", "10-K", "10-Q"],
                                "filingDate": [
                                    "2026-12-01",
                                    "2026-11-20",
                                    "2026-11-01",
                                    "2026-08-01",
                                ],
                                "reportDate": [
                                    "2026-12-01",
                                    "",
                                    "2026-09-28",
                                    "2026-06-28",
                                ],
                                "accessionNumber": [
                                    "0000000001-26-000009",
                                    "0000000001-26-000008",
                                    "0000000001-26-000001",
                                    "0000000001-26-000006",
                                ],
                                "primaryDocument": [
                                    "ex8k.htm",
                                    "x.xml",
                                    "ex10k.htm",
                                    "ex10q.htm",
                                ],
                                "items": ["2.02,9.01", "", "", ""],
                            }
                        },
                    },
                )
        return httpx.Response(404)

    def _gecko(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v3")
        if path.endswith("/market_chart"):
            days = int(request.url.params["days"])
            closes = walk(days + 1, 45000.0, 1)
            start = END - timedelta(days=days)
            ms = lambda d: int(  # noqa: E731
                (d - date(1970, 1, 1)).total_seconds() * 1000
            )
            return httpx.Response(
                200,
                json={
                    "prices": [
                        [ms(start + timedelta(days=i)), c] for i, c in enumerate(closes)
                    ],
                    "total_volumes": [
                        [ms(start + timedelta(days=i)), 1e9] for i in range(days + 1)
                    ],
                },
            )
        return super()._gecko(request)

    def handler(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "api.twelvedata.com":
            self.calls.append(request.url.path)
            return self._twelve(request)
        if host in ("www.sec.gov", "data.sec.gov"):
            self.calls.append(request.url.path)
            return self._sec(request)
        return super().handler(request)

    def history_factory(self):
        return lambda key: TwelveData(key, transport=httpx.MockTransport(self.handler))

    def edgar_factory(self):
        return lambda contact: Edgar(
            contact, transport=httpx.MockTransport(self.handler)
        )
