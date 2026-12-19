"""Watchlist, research and price alerts for stocks and crypto. Research only.

Settings live in ``modules.json`` under "markets": the watchlist, the owner's
price alerts and the size of daily move worth a pop-up. The optional Finnhub
key lives in the private secrets file.
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
import uuid
from datetime import date, datetime
from typing import Callable, Optional

from openjarvis.modules.markets import news as nw
from openjarvis.modules.markets.deep import DeepMixin
from openjarvis.modules.markets.sources import (
    CoinGecko,
    Edgar,
    Finnhub,
    MarketDataError,
    TwelveData,
)

SECRET_FINNHUB = "finnhub_api_key"
CACHE_SECONDS = 60
SEARCH_SECONDS = 24 * 3600
MAX_WATCHLIST = 40
DEFAULT_MOVE_ALERT = 5.0  # % in a day worth a pop-up
NEWS_ALERT_LEVELS = ("confirmed", "reported", "off")

DISCLAIMER = "Research only, not financial advice."


def usd(v: Optional[float]) -> str:
    """$45,498.00, $57.09, or $0.00001234 for very cheap coins."""
    if v is None:
        return "no price"
    v = float(v)
    if abs(v) >= 1:
        return f"${v:,.2f}"
    return f"${v:.8f}".rstrip("0").rstrip(".") if v else "$0"


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def _pct(v) -> Optional[float]:
    return None if v is None else round(float(v), 2)


class MarketsService(DeepMixin):
    def __init__(
        self,
        modules,  # ModuleStore
        secrets,  # PersonalStore
        crypto_factory: Callable[[], CoinGecko] = CoinGecko,
        stocks_factory: Callable[[str], Finnhub] = Finnhub,
        clock: Callable[[], datetime] = datetime.now,
        history_factory: Callable[[str], TwelveData] = TwelveData,
        edgar_factory: Callable[[str], Edgar] = Edgar,
        writer: Optional[Callable[[str, str], str]] = None,
    ) -> None:
        self.modules = modules
        self.secrets = secrets
        self.crypto_factory = crypto_factory
        self.stocks_factory = stocks_factory
        self.history_factory = history_factory
        self.edgar_factory = edgar_factory
        self.writer = writer
        self.clock = clock
        self._crypto: Optional[CoinGecko] = None
        self._stocks: Optional[Finnhub] = None
        self._stocks_key = ""
        self._cache: dict[str, tuple[float, object]] = {}
        # Last good CoinGecko row per coin, shown while it rate-limits us.
        self._last_coins: dict[str, dict] = {}
        self._lock = threading.RLock()

    # -- settings --------

    def _cfg(self) -> dict:
        return self.modules.get("markets")

    def watchlist(self) -> list[dict]:
        return list(self._cfg().get("watchlist") or [])

    def rules(self) -> list[dict]:
        return list(self._cfg().get("rules") or [])

    def move_alert(self) -> float:
        return float(self._cfg().get("move_alert", DEFAULT_MOVE_ALERT))

    def set_move_alert(self, pct: float) -> float:
        pct = max(0.0, min(50.0, float(pct)))
        self.modules.update("markets", move_alert=pct)
        return pct

    def news_alert(self) -> str:
        """Which watchlist headlines pop up: confirmed, reported (and up) or off."""
        v = self._cfg().get("news_alert", "confirmed")
        return v if v in NEWS_ALERT_LEVELS else "confirmed"

    def set_news_alert(self, level: str) -> str:
        if level not in NEWS_ALERT_LEVELS:
            raise ValueError("Choose confirmed, reported or off.")
        self.modules.update("markets", news_alert=level)
        return level

    def _news_alerts(self) -> list[dict]:
        """New headlines about watchlist companies, labelled (stocks only)."""
        level = self.news_alert()
        if level == "off" or not self.has_stock_key():
            return []
        wanted = {"confirmed"} if level == "confirmed" else {"confirmed", "reported"}
        today = self.clock().date()
        since = self.clock().timestamp() - 86400
        out = []
        for w in self.watchlist():
            if w.get("kind") != "stock":
                continue
            sym = w["symbol"]
            try:
                news = self._cached(
                    f"newsalert:{sym}:{today}",
                    lambda sym=sym: self.stocks().news(sym, today, days=1),
                )
            except MarketDataError:
                continue
            for n in news:
                if int(n.get("datetime") or 0) < since:
                    continue
                lab = nw.label(
                    n.get("headline", ""), n.get("source", ""), n.get("url", "")
                )
                if lab["label"] not in wanted:
                    continue
                key = (
                    n.get("id")
                    or hashlib.sha1(
                        (n.get("url") or n.get("headline") or "").encode()
                    ).hexdigest()[:12]
                )
                out.append(
                    {
                        "id": f"markets:news:{sym}:{key}",
                        "title": f"{w.get('name') or sym}: "
                        f"{nw.LABELS[lab['label']]} news",
                        "body": f"{n.get('headline', '')[:160]} ({lab['why']})",
                        "link": "/markets",
                        "category": "markets.news",
                    }
                )
        return out

    def has_stock_key(self) -> bool:
        return bool(self.secrets.get_secret(SECRET_FINNHUB))

    def set_stock_key(self, key: str) -> None:
        key = key.strip()
        if key:
            self.stocks_factory(key).quote("AAPL")  # raises if refused
        self.secrets.set_secret(SECRET_FINNHUB, key)
        self.forget()

    def forget(self) -> None:
        """Drop cached prices and research (coin lookups keep: they rarely change)."""
        with self._lock:
            for key in [k for k in self._cache if not k.startswith("search:")]:
                del self._cache[key]
            self._stocks = None

    # -- clients --------

    def crypto(self) -> CoinGecko:
        with self._lock:
            if self._crypto is None:
                self._crypto = self.crypto_factory()
            return self._crypto

    def stocks(self) -> Finnhub:
        key = self.secrets.get_secret(SECRET_FINNHUB)
        if not key:
            raise MarketDataError(
                "Stocks need a free Finnhub key: add it on the Markets page."
            )
        with self._lock:
            if self._stocks is None or key != self._stocks_key:
                self._stocks = self.stocks_factory(key)
                self._stocks_key = key
            return self._stocks

    def _cached(self, key: str, fn, seconds: float = CACHE_SECONDS):
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit and now - hit[0] < seconds:
                return hit[1]
        value = fn()
        with self._lock:
            self._cache[key] = (now, value)
        return value

    # -- the watchlist --------

    def find(self, text: str) -> Optional[dict]:
        """A watchlist entry by symbol or name."""
        t = text.strip().lower().lstrip("$")
        for w in self.watchlist():
            if t in (w["symbol"].lower(), w.get("name", "").lower(), w.get("id", "")):
                return w
        return None

    def resolve(self, text: str, kind: str = "") -> dict:
        """Turn 'btc', 'Bitcoin', 'AAPL' or 'apple' into a watchlist entry."""
        text = text.strip().lstrip("$")
        if not text:
            raise ValueError("Which symbol?")
        kind = kind.lower().strip()
        if kind not in ("", "stock", "crypto", "fx", "index", "commodity", "etf"):
            raise ValueError("Kind is stock, crypto, fx, index or commodity.")
        extra = self.resolve_extra(text, kind)
        if extra is not None:
            return extra
        if kind in ("index", "commodity"):
            raise ValueError(
                "ALFRED follows indices and commodities through a fund that tracks "
                "them: try S&P 500, Nasdaq, Dow, Russell 2000, gold, silver or oil."
            )
        if kind == "etf":
            kind = "stock"
        if kind in ("", "crypto"):
            try:
                coins = self._cached(
                    f"search:{text.lower()}",
                    lambda: self.crypto().search(text),
                    SEARCH_SECONDS,
                )
            except MarketDataError:
                if kind == "crypto":
                    raise
                coins = []  # CoinGecko is busy: try it as a stock
            exact = [
                c
                for c in coins
                if c["symbol"].lower() == text.lower()
                or c["name"].lower() == text.lower()
            ]
            # A ticker like "SOL" is crypto when a big coin has it; small coins
            # with stock-like tickers shouldn't win over the stock.
            big = [
                c for c in exact if c["rank"] and (kind == "crypto" or c["rank"] <= 200)
            ]
            if big:
                c = big[0]
                return {
                    "symbol": c["symbol"],
                    "kind": "crypto",
                    "id": c["id"],
                    "name": c["name"],
                }
            if kind == "crypto":
                if coins:
                    c = coins[0]
                    return {
                        "symbol": c["symbol"],
                        "kind": "crypto",
                        "id": c["id"],
                        "name": c["name"],
                    }
                raise ValueError(f"No coin called '{text}'.")
        # A stock.
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9.\-]{0,9}", text) and text.upper() == text:
            return {"symbol": text.upper(), "kind": "stock", "name": ""}
        if not self.has_stock_key():
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9.\-]{0,9}", text):
                return {"symbol": text.upper(), "kind": "stock", "name": ""}
            raise ValueError("Use the stock's ticker, e.g. AAPL.")
        found = [
            r
            for r in self.stocks().search(text)
            if r.get("type") in ("Common Stock", "ETP", "ADR", "")
            and "." not in r.get("symbol", "")
        ]
        if not found:
            raise ValueError(f"No stock found for '{text}'.")
        r = found[0]
        return {
            "symbol": r["symbol"].upper(),
            "kind": "stock",
            "name": r.get("description", ""),
        }

    def add(self, text: str, kind: str = "") -> dict:
        entry = self.resolve(text, kind)
        items = self.watchlist()
        if any(
            w["symbol"] == entry["symbol"] and w["kind"] == entry["kind"] for w in items
        ):
            return entry
        if len(items) >= MAX_WATCHLIST:
            raise ValueError(f"The watchlist holds up to {MAX_WATCHLIST}.")
        if entry["kind"] == "stock" and not entry["name"] and self.has_stock_key():
            try:
                entry["name"] = self.stocks().profile(entry["symbol"]).get("name", "")
            except MarketDataError:
                pass
        items.append(entry)
        self.modules.update("markets", watchlist=items)
        self.forget()
        return entry

    def remove(self, text: str) -> Optional[dict]:
        w = self.find(text)
        if w is None:
            return None
        items = [x for x in self.watchlist() if x != w]
        rules = [r for r in self.rules() if r["symbol"] != w["symbol"]]
        self.modules.update("markets", watchlist=items, rules=rules)
        self.forget()
        return w

    # -- prices --------

    def quotes(self) -> list[dict]:
        return self._cached("quotes", self._quotes)

    def _quotes(self) -> list[dict]:
        items = self.watchlist()
        rows: list[dict] = []
        coins = [w for w in items if w["kind"] == "crypto"]
        by_id: dict[str, dict] = {}
        crypto_error = ""
        if coins:
            try:
                for c in self.crypto().markets([w["id"] for w in coins]):
                    by_id[c["id"]] = c
                self._last_coins.update(by_id)
            except MarketDataError as exc:
                crypto_error = str(exc)
                by_id = dict(self._last_coins)  # a minute old beats nothing
        for w in items:
            row = {
                "symbol": w["symbol"],
                "kind": w["kind"],
                "name": w.get("name") or w["symbol"],
                "price": None,
                "change_day": None,
                "change_7d": None,
                "change_30d": None,
                "spark": [],
                "error": "",
                "tracks": w.get("tracks", ""),
            }
            if w["kind"] == "crypto":
                c = by_id.get(w["id"])
                if c:
                    spark = (c.get("sparkline_in_7d") or {}).get("price") or []
                    row.update(
                        price=c.get("current_price"),
                        change_day=_pct(c.get("price_change_percentage_24h")),
                        change_7d=_pct(c.get("price_change_percentage_7d_in_currency")),
                        change_30d=_pct(
                            c.get("price_change_percentage_30d_in_currency")
                        ),
                        spark=[round(p, 6) for p in spark[:: max(1, len(spark) // 42)]],
                        rank=c.get("market_cap_rank"),
                    )
                else:
                    row["error"] = crypto_error or "No price right now."
            elif w["kind"] == "fx":
                try:
                    row.update(self.fx_quote(w["symbol"]))
                except MarketDataError as exc:
                    row["error"] = str(exc)
            else:
                try:
                    q = self.stocks().quote(w["symbol"])
                    if not q.get("c"):
                        row["error"] = "No price: check the ticker."
                    else:
                        row.update(price=q.get("c"), change_day=_pct(q.get("dp")))
                except MarketDataError as exc:
                    row["error"] = str(exc)
            rows.append(row)
        return rows

    # -- research --------

    def research(self, text: str) -> dict:
        w = self.find(text) or self.resolve(text)
        key = f"research:{w['kind']}:{w['symbol']}"
        if w["kind"] == "crypto":
            return self._cached(key, lambda: self._crypto_research(w), 600)
        if w["kind"] == "fx":
            return self._cached(key, lambda: self._fx_research(w), 600)
        out = self._cached(key, lambda: self._stock_research(w), 600)
        if w.get("tracks"):
            out = {**out, "tracks": w["tracks"]}
        return out

    def _fx_research(self, w: dict) -> dict:
        q = self.fx_quote(w["symbol"])
        return {
            "symbol": w["symbol"],
            "kind": "fx",
            "name": w.get("name") or w["symbol"],
            "about": f"How many {w['symbol'][4:]} one {w['symbol'][:3]} buys.",
            "categories": ["Currency"],
            "homepage": "",
            "started": None,
            "facts": {"Rate": q["price"], "Change today %": q["change_day"]},
            "news": [],
            "analysts": None,
            "next_earnings": None,
            "note": DISCLAIMER,
        }

    def _crypto_research(self, w: dict) -> dict:
        c = self.crypto().coin(w["id"])
        md = c.get("market_data") or {}

        def in_usd(field: str):
            return (md.get(field) or {}).get("usd")

        about = re.sub(r"<[^>]+>", "", (c.get("description") or {}).get("en") or "")
        sentences = re.split(r"(?<=[.!?])\s+", about.strip())
        return {
            "symbol": w["symbol"],
            "kind": "crypto",
            "name": c.get("name") or w.get("name"),
            "about": _clip(" ".join(sentences[:3]), 600),
            "categories": (c.get("categories") or [])[:5],
            "homepage": next(iter((c.get("links") or {}).get("homepage") or []), ""),
            "started": c.get("genesis_date"),
            "facts": {
                "Price": in_usd("current_price"),
                "Market cap rank": c.get("market_cap_rank"),
                "Market cap": in_usd("market_cap"),
                "24h volume": in_usd("total_volume"),
                "Change 24h %": _pct(md.get("price_change_percentage_24h")),
                "Change 7d %": _pct(md.get("price_change_percentage_7d")),
                "Change 30d %": _pct(md.get("price_change_percentage_30d")),
                "Change 1y %": _pct(md.get("price_change_percentage_1y")),
                "All-time high": in_usd("ath"),
                "From all-time high %": _pct(
                    (md.get("ath_change_percentage") or {}).get("usd")
                ),
                "Circulating supply": md.get("circulating_supply"),
                "Max supply": md.get("max_supply"),
            },
            "news": [],
            "analysts": None,
            "next_earnings": None,
            "note": DISCLAIMER,
        }

    def _stock_research(self, w: dict) -> dict:
        s = self.stocks()
        sym = w["symbol"]
        today = self.clock().date()
        profile = s.profile(sym) or {}
        m = s.metrics(sym)
        q = s.quote(sym)
        recs = s.recommendations(sym)
        latest = recs[0] if recs else None
        try:
            upcoming = sorted(s.earnings(sym, today), key=lambda e: e.get("date", ""))
        except MarketDataError:
            upcoming = []
        try:
            news = s.news(sym, today)
        except MarketDataError:
            news = []
        news = sorted(news, key=lambda n: -int(n.get("datetime") or 0))[:6]
        cap = profile.get("marketCapitalization")
        return {
            "symbol": sym,
            "kind": "stock",
            "name": profile.get("name") or w.get("name") or sym,
            "about": ", ".join(
                x
                for x in (
                    profile.get("finnhubIndustry"),
                    profile.get("exchange"),
                    profile.get("country"),
                )
                if x
            ),
            "categories": [profile["finnhubIndustry"]]
            if profile.get("finnhubIndustry")
            else [],
            "homepage": profile.get("weburl", ""),
            "started": profile.get("ipo"),
            "facts": {
                "Price": q.get("c"),
                "Change today %": _pct(q.get("dp")),
                "Market cap": cap * 1_000_000 if cap else None,
                "P/E (trailing)": _pct(m.get("peTTM") or m.get("peBasicExclExtraTTM")),
                "EPS (trailing)": _pct(
                    m.get("epsTTM") or m.get("epsBasicExclExtraItemsTTM")
                ),
                "Dividend yield %": _pct(m.get("dividendYieldIndicatedAnnual")),
                "Beta": _pct(m.get("beta")),
                "52-week high": m.get("52WeekHigh"),
                "52-week low": m.get("52WeekLow"),
                "Change 5d %": _pct(m.get("5DayPriceReturnDaily")),
                "Change 13w %": _pct(m.get("13WeekPriceReturnDaily")),
                "Change 52w %": _pct(m.get("52WeekPriceReturnDaily")),
                "Year to date %": _pct(m.get("yearToDatePriceReturnDaily")),
            },
            "news": self.labelled_news(
                [
                    {
                        "headline": n.get("headline", ""),
                        "source": n.get("source", ""),
                        "url": n.get("url", ""),
                        "date": date.fromtimestamp(int(n["datetime"])).isoformat()
                        if n.get("datetime")
                        else "",
                    }
                    for n in news
                ]
            ),
            "analysts": {
                "period": latest.get("period"),
                "strong_buy": latest.get("strongBuy", 0),
                "buy": latest.get("buy", 0),
                "hold": latest.get("hold", 0),
                "sell": latest.get("sell", 0),
                "strong_sell": latest.get("strongSell", 0),
            }
            if latest
            else None,
            "next_earnings": upcoming[0].get("date") if upcoming else None,
            "note": DISCLAIMER,
        }

    # -- price alerts --------

    def add_rule(self, text: str, direction: str, price: float) -> dict:
        w = self.find(text)
        if w is None:
            w = self.add(text)
        if direction not in ("above", "below"):
            raise ValueError("Say above or below.")
        price = float(price)
        if price <= 0:
            raise ValueError("The price must be more than zero.")
        rule = {
            "id": uuid.uuid4().hex[:8],
            "symbol": w["symbol"],
            "kind": w["kind"],
            "name": w.get("name") or w["symbol"],
            "direction": direction,
            "price": price,
        }
        rules = [
            r
            for r in self.rules()
            if not (r["symbol"] == w["symbol"] and r["direction"] == direction)
        ]
        rules.append(rule)
        self.modules.update("markets", rules=rules)
        return rule

    def remove_rule(self, rule_id: str) -> bool:
        rules = self.rules()
        kept = [r for r in rules if r["id"] != rule_id]
        self.modules.update("markets", rules=kept)
        return len(kept) != len(rules)

    # -- words --------

    def alerts(self) -> list[dict]:
        if not self.watchlist():
            return []
        news = self._news_alerts()
        rows = {(q["symbol"], q["kind"]): q for q in self.quotes()}
        day = self.clock().date().isoformat()
        out = []
        for r in self.rules():
            q = rows.get((r["symbol"], r["kind"]))
            if not q or q["price"] is None:
                continue
            hit = (
                q["price"] >= r["price"]
                if r["direction"] == "above"
                else q["price"] <= r["price"]
            )
            if hit:
                out.append(
                    {
                        "id": f"markets:rule:{r['id']}:{day}",
                        "title": f"{r['name']} is {r['direction']} {usd(r['price'])}",
                        "body": f"Now {usd(q['price'])}. {DISCLAIMER}",
                        "link": "/markets",
                    }
                )
        limit = self.move_alert()
        if limit > 0:
            for q in rows.values():
                ch = q["change_day"]
                if ch is not None and abs(ch) >= limit:
                    way = "up" if ch > 0 else "down"
                    out.append(
                        {
                            "id": f"markets:move:{q['kind']}:{q['symbol']}:{day}:{way}",
                            "title": f"{q['name']} is {way} {abs(ch):.1f}% today",
                            "body": f"Now {usd(q['price'])}.",
                            "link": "/markets",
                        }
                    )
        return out + news

    def briefing(self) -> str:
        rows = [q for q in self.quotes() if q["change_day"] is not None]
        if not rows:
            return ""
        movers = sorted(rows, key=lambda q: -abs(q["change_day"]))[:3]
        bits = []
        for q in movers:
            way = "up" if q["change_day"] >= 0 else "down"
            move = f"{abs(q['change_day']):.1f}"
            bits.append(f"{q['name']} is {way} {move} percent at {usd(q['price'])}")
        return "On your watchlist, " + "; ".join(bits) + "."
