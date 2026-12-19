"""Where market data comes from.

- Crypto: CoinGecko's public API (no key needed).
- Stocks: Finnhub's free API (a free key from finnhub.io).

Both are read-only. Alfred never places trades.
"""

from __future__ import annotations

import threading
import time
from datetime import date, timedelta
from typing import Any, Optional

import httpx

TIMEOUT = 20.0
COINGECKO = "https://api.coingecko.com/api/v3"
FINNHUB = "https://finnhub.io/api/v1"


class MarketDataError(RuntimeError):
    pass


def _get(http: httpx.Client, url: str, params: dict, headers: dict, who: str) -> Any:
    from openjarvis.modules.integrations import HEALTH

    try:
        out = _call(http, url, params, headers, who)
    except MarketDataError as exc:
        HEALTH.failed(who.lower(), str(exc))
        raise
    HEALTH.ok(who.lower())
    return out


def _call(http: httpx.Client, url: str, params: dict, headers: dict, who: str) -> Any:
    try:
        r = http.get(url, params=params, headers=headers)
    except httpx.HTTPError as exc:
        raise MarketDataError(f"Couldn't reach {who} ({exc}).") from exc
    if r.status_code in (401, 403):
        raise MarketDataError(f"{who} didn't accept the key.")
    if r.status_code == 429:
        raise MarketDataError(f"{who} says too many requests; try again in a minute.")
    if r.status_code >= 400:
        raise MarketDataError(f"{who} answered with an error ({r.status_code}).")
    try:
        return r.json()
    except ValueError as exc:
        raise MarketDataError(f"{who} sent something unreadable.") from exc


class CoinGecko:
    """Crypto prices, history and coin facts.

    The free API allows only a few calls a minute, so a refusal for too many
    requests is tried once more after a short pause.
    """

    RETRY_AFTER = 3.0

    def __init__(self, transport: Optional[httpx.BaseTransport] = None) -> None:
        self._http = httpx.Client(timeout=TIMEOUT, transport=transport)

    def _get(self, path: str, **params: Any) -> Any:
        try:
            return _get(self._http, COINGECKO + path, params, {}, "CoinGecko")
        except MarketDataError as exc:
            if "too many requests" not in str(exc) or not self.RETRY_AFTER:
                raise
        time.sleep(self.RETRY_AFTER)
        return _get(self._http, COINGECKO + path, params, {}, "CoinGecko")

    def search(self, text: str) -> list[dict]:
        """Coins matching ``text``, biggest first: [{id, symbol, name, rank}]."""
        data = self._get("/search", query=text)
        out = [
            {
                "id": c["id"],
                "symbol": str(c.get("symbol", "")).upper(),
                "name": c.get("name", ""),
                "rank": c.get("market_cap_rank"),
            }
            for c in (data.get("coins") or [])
        ]
        return sorted(out, key=lambda c: c["rank"] or 10**9)

    def markets(self, ids: list[str], currency: str = "usd") -> list[dict]:
        if not ids:
            return []
        return self._get(
            "/coins/markets",
            vs_currency=currency,
            ids=",".join(ids),
            price_change_percentage="24h,7d,30d",
            sparkline="true",
        )

    def coin(self, coin_id: str) -> dict:
        return self._get(
            f"/coins/{coin_id}",
            localization="false",
            tickers="false",
            community_data="false",
            developer_data="false",
            sparkline="false",
        )


class Finnhub:
    """Stock quotes, company facts, analyst views, earnings dates and news."""

    def __init__(
        self, api_key: str, transport: Optional[httpx.BaseTransport] = None
    ) -> None:
        if not api_key:
            raise MarketDataError("Add a free Finnhub key to see stocks.")
        self.api_key = api_key
        self._http = httpx.Client(timeout=TIMEOUT, transport=transport)
        self._lock = threading.Lock()
        self._last = 0.0

    def _get(self, path: str, **params: Any) -> Any:
        # The free plan allows about one call a second in bursts; pace a little.
        with self._lock:
            wait = 0.05 - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
        return _get(
            self._http,
            FINNHUB + path,
            params,
            {"X-Finnhub-Token": self.api_key},
            "Finnhub",
        )

    def quote(self, symbol: str) -> dict:
        """{c: price, d: change, dp: change %, h, l, o, pc: previous close, t}."""
        return self._get("/quote", symbol=symbol)

    def profile(self, symbol: str) -> dict:
        return self._get("/stock/profile2", symbol=symbol)

    def metrics(self, symbol: str) -> dict:
        return (self._get("/stock/metric", symbol=symbol, metric="all") or {}).get(
            "metric"
        ) or {}

    def recommendations(self, symbol: str) -> list[dict]:
        return self._get("/stock/recommendation", symbol=symbol) or []

    def earnings(self, symbol: str, today: date) -> list[dict]:
        data = self._get(
            "/calendar/earnings",
            symbol=symbol,
            **{
                "from": today.isoformat(),
                "to": (today + timedelta(days=120)).isoformat(),
            },
        )
        return (data or {}).get("earningsCalendar") or []

    def news(self, symbol: str, today: date, days: int = 7) -> list[dict]:
        return (
            self._get(
                "/company-news",
                symbol=symbol,
                **{
                    "from": (today - timedelta(days=days)).isoformat(),
                    "to": today.isoformat(),
                },
            )
            or []
        )

    def search(self, text: str) -> list[dict]:
        data = self._get("/search", q=text)
        return (data or {}).get("result") or []


# -- daily history --------

TWELVE = "https://api.twelvedata.com"


class TwelveData:
    """Daily price history for US stocks, ETFs and forex (free key).

    The free plan allows 8 calls a minute and 800 a day, for personal use. The
    key goes in a header, never in the address, so it stays out of logs.
    Twelve Data reports most errors inside a normal 200 answer.
    """

    def __init__(
        self, api_key: str, transport: Optional[httpx.BaseTransport] = None
    ) -> None:
        if not api_key:
            raise MarketDataError("Add a free Twelve Data key to see price history.")
        self._http = httpx.Client(timeout=TIMEOUT, transport=transport)
        self._headers = {"Authorization": f"apikey {api_key}"}

    def _get(self, path: str, **params: Any) -> Any:
        from openjarvis.modules.integrations import HEALTH

        data = _get(self._http, TWELVE + path, params, self._headers, "Twelve Data")
        if isinstance(data, dict) and data.get("status") == "error":
            # Twelve Data reports errors inside a normal answer: record the
            # real outcome so the Integrations light isn't green on a bad key.
            code = int(data.get("code") or 0)
            if code in (401, 403):
                HEALTH.failed("twelve data", "Twelve Data didn't accept the key.")
                raise MarketDataError("Twelve Data didn't accept the key.")
            if code == 429:
                HEALTH.failed("twelve data", "Too many requests (free limit).")
                raise MarketDataError(
                    "Twelve Data's free limit was reached (8 a minute, 800 a day); "
                    "try again in a minute."
                )
            if code == 404 or "symbol" in str(data.get("message", "")).lower():
                raise MarketDataError("Twelve Data has no prices for that symbol.")
            raise MarketDataError(
                f"Twelve Data: {str(data.get('message') or 'error')[:160]}"
            )
        return data

    def series(self, symbol: str, days: int = 400) -> list[dict]:
        """Daily candles, oldest first: [{date, open, high, low, close, volume}]."""
        data = self._get(
            "/time_series",
            symbol=symbol,
            interval="1day",
            outputsize=max(1, min(5000, days)),
            order="asc",
        )
        out = []
        for v in data.get("values") or []:
            try:
                out.append(
                    {
                        "date": str(v["datetime"])[:10],
                        "open": float(v["open"]),
                        "high": float(v["high"]),
                        "low": float(v["low"]),
                        "close": float(v["close"]),
                        "volume": float(v["volume"]) if v.get("volume") else None,
                    }
                )
            except (KeyError, TypeError, ValueError):
                continue
        return out

    def quote(self, symbol: str) -> dict:
        """{close, percent_change, previous_close, datetime, name} for one symbol."""
        return self._get("/quote", symbol=symbol)


def coin_history(cg: CoinGecko, coin_id: str, days: int = 365) -> list[dict]:
    """Daily closes for a coin, oldest first (free API: up to a year)."""
    data = cg._get(
        f"/coins/{coin_id}/market_chart",
        vs_currency="usd",
        days=max(1, min(365, days)),
        interval="daily",
    )
    vols = {int(t) // 86_400_000: v for t, v in (data.get("total_volumes") or [])}
    out: dict[str, dict] = {}
    for t, p in data.get("prices") or []:
        day = int(t) // 86_400_000
        d = date.fromtimestamp(day * 86400).isoformat()
        out[d] = {
            "date": d,
            "open": None,
            "high": None,
            "low": None,
            "close": float(p),
            "volume": vols.get(day),
        }
    return [out[k] for k in sorted(out)]


# -- SEC EDGAR --------

SEC_FILES = "https://www.sec.gov"
SEC_DATA = "https://data.sec.gov"


class Edgar:
    """US company filings and reported figures from the SEC (free, no key).

    The SEC asks every program to name itself with a contact email in the
    User-Agent; the owner types theirs on the Markets page, and it is sent
    only to sec.gov. Fair use is 10 requests a second.
    """

    def __init__(
        self, contact: str, transport: Optional[httpx.BaseTransport] = None
    ) -> None:
        contact = (contact or "").strip()
        if "@" not in contact:
            raise MarketDataError(
                "The SEC asks for a contact email: add yours under Markets → Settings."
            )
        self._http = httpx.Client(timeout=40.0, transport=transport)
        self._headers = {"User-Agent": f"ALFRED personal research {contact}"}

    def _get(self, url: str) -> Any:
        return _get(self._http, url, {}, self._headers, "SEC EDGAR")

    def tickers(self) -> dict[str, dict]:
        """{TICKER: {cik, name}} for every US-listed company."""
        data = self._get(SEC_FILES + "/files/company_tickers.json")
        return {
            str(v["ticker"]).upper(): {"cik": int(v["cik_str"]), "name": v["title"]}
            for v in (data or {}).values()
        }

    def facts(self, cik: int) -> dict:
        return self._get(f"{SEC_DATA}/api/xbrl/companyfacts/CIK{cik:010d}.json")

    def submissions(self, cik: int) -> dict:
        return self._get(f"{SEC_DATA}/submissions/CIK{cik:010d}.json")
