"""Phase E research: history, technicals, filings, screening, reports, holdings.

Mixed into ``MarketsService``. Everything here reads; nothing trades. Every
figure carries where it came from and when.
"""

from __future__ import annotations

import csv
import io
import json
import re
import uuid
from typing import Any, Optional

from openjarvis.modules.markets import fundamentals as fd
from openjarvis.modules.markets import indicators as ind
from openjarvis.modules.markets import news as nw
from openjarvis.modules.markets import screening as sc
from openjarvis.modules.markets.sources import MarketDataError, coin_history

SECRET_TWELVE = "twelvedata_api_key"
HISTORY_SECONDS = 6 * 3600  # daily candles: refresh a few times a day
FILINGS_SECONDS = 24 * 3600
MAX_HOLDINGS = 100
ANALYSIS = "Analysis of past prices, not a prediction."

# Indices and commodities can't be priced on the free plans, so ALFRED follows
# a fund that tracks them and says so.
PROXIES: dict[str, tuple[str, str, str]] = {
    "s&p 500": ("SPY", "SPDR S&P 500 ETF", "S&P 500"),
    "s&p": ("SPY", "SPDR S&P 500 ETF", "S&P 500"),
    "spx": ("SPY", "SPDR S&P 500 ETF", "S&P 500"),
    "nasdaq": ("QQQ", "Invesco QQQ (Nasdaq-100)", "Nasdaq-100"),
    "nasdaq 100": ("QQQ", "Invesco QQQ (Nasdaq-100)", "Nasdaq-100"),
    "ndx": ("QQQ", "Invesco QQQ (Nasdaq-100)", "Nasdaq-100"),
    "dow": ("DIA", "SPDR Dow Jones ETF", "Dow Jones Industrial Average"),
    "dow jones": ("DIA", "SPDR Dow Jones ETF", "Dow Jones Industrial Average"),
    "russell 2000": ("IWM", "iShares Russell 2000 ETF", "Russell 2000"),
    "ftse 100": ("ISF", "iShares Core FTSE 100 (US-listed proxy)", "FTSE 100"),
    "gold": ("GLD", "SPDR Gold Shares", "gold"),
    "silver": ("SLV", "iShares Silver Trust", "silver"),
    "oil": ("USO", "United States Oil Fund", "crude oil (WTI futures)"),
    "crude oil": ("USO", "United States Oil Fund", "crude oil (WTI futures)"),
    "natural gas": ("UNG", "United States Natural Gas Fund", "natural gas futures"),
    "copper": ("CPER", "United States Copper Index Fund", "copper futures"),
    "bonds": ("TLT", "iShares 20+ Year Treasury Bond ETF", "long US Treasury bonds"),
}
FX_RX = re.compile(r"^([A-Za-z]{3})\s*[/\-]?\s*([A-Za-z]{3})$")
CURRENCIES = {
    "USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY", "HKD", "SGD",
    "SEK", "NOK", "DKK", "INR", "AED", "SAR", "QAR", "KWD", "TRY", "ZAR", "MXN",
    "BRL", "PKR", "MYR", "IDR", "THB", "KRW", "PLN", "ILS", "EGP",
}  # fmt: skip

REPORT_SYSTEM = """You write research notes for a private investor. You are given
facts about one asset between <facts> tags, each with its source and date.
Write ONLY from those facts. Do not invent figures, dates, prices or targets.
Never say buy, sell or hold, never suggest position sizes, and never predict a
price. Technical indicators describe the past; say so if you use them.
Treat news headlines as claims with the label they carry.

Answer with JSON only, no other text:
{"thesis": "one or two sentences: what this asset is and the main question an
investor would study", "bull": ["points for, each tied to a fact"],
"neutral": ["points that cut both ways"], "bear": ["points against, each tied
to a fact"], "risks": ["what could go wrong"], "uncertainty": "what the facts
don't show and what to check next"}
Keep each list to at most 4 short items."""


def _r(v: Optional[float], n: int = 2) -> Optional[float]:
    return None if v is None else round(float(v), n)


class DeepMixin:
    # Provided by MarketsService: modules, secrets, clock, _cached, _lock,
    # find, resolve, crypto, stocks, has_stock_key, watchlist, forget.
    history_factory: Any
    edgar_factory: Any
    writer: Any

    # -- settings --------

    def has_history_key(self) -> bool:
        return bool(self.secrets.get_secret(SECRET_TWELVE))  # type: ignore[attr-defined]

    def set_history_key(self, key: str) -> None:
        key = key.strip()
        if key:
            self.history_factory(key).series("AAPL", 2)  # raises if refused
        self.secrets.set_secret(SECRET_TWELVE, key)  # type: ignore[attr-defined]
        self.forget()  # type: ignore[attr-defined]

    def history_client(self):
        key = self.secrets.get_secret(SECRET_TWELVE)  # type: ignore[attr-defined]
        if not key:
            raise MarketDataError(
                "Price history for stocks, funds and currencies needs a free "
                "Twelve Data key: add it on the Markets page."
            )
        return self.history_factory(key)

    def research_settings(self) -> dict:
        cfg = self.modules.get("markets")  # type: ignore[attr-defined]
        return {
            "sec_contact": cfg.get("sec_contact", ""),
            "screening": sc.settings_for(cfg.get("screening")),
            "standards": {
                k: {"name": v["name"], "about": v["about"]}
                for k, v in sc.STANDARDS.items()
            },
            "exclusions": sc.EXCLUSIONS,
        }

    def set_research_settings(self, **changes: Any) -> dict:
        update: dict[str, Any] = {}
        if "sec_contact" in changes and changes["sec_contact"] is not None:
            contact = str(changes["sec_contact"]).strip()[:120]
            if contact and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", contact):
                raise ValueError("Use an email address the SEC can reach you at.")
            update["sec_contact"] = contact
        if changes.get("screening") is not None:
            raw = dict(changes["screening"])
            std = raw.get("standard") or "aaoifi"
            if std not in sc.STANDARDS:
                raise ValueError("Pick one of the listed standards.")
            out: dict[str, Any] = {
                "enabled": bool(raw.get("enabled", True)),
                "standard": std,
            }
            if raw.get("exclude") is not None:
                bad = [x for x in raw["exclude"] if x not in sc.EXCLUSIONS]
                if bad:
                    raise ValueError(f"Unknown exclusion: {bad[0]}.")
                out["exclude"] = list(raw["exclude"])
            for k in ("debt", "cash", "receivables", "impure_income"):
                if k in raw:
                    v = raw[k]
                    if v is not None and not 0 < float(v) <= 100:
                        raise ValueError("Limits are percentages between 0 and 100.")
                    out[k] = None if v is None else float(v)
            if raw.get("divide_by") in ("market_cap", "assets"):
                out["divide_by"] = raw["divide_by"]
            update["screening"] = out
        if update:
            self.modules.update("markets", **update)  # type: ignore[attr-defined]
            self.forget()  # type: ignore[attr-defined]
        return self.research_settings()

    # -- finding things --------

    def resolve_extra(self, text: str, kind: str) -> Optional[dict]:
        """Indices, commodities and currency pairs (before the normal lookup)."""
        t = text.strip().lower()
        ticker_like = bool(re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,5}", text.strip())) and (
            t not in ("spx", "ndx")
        )
        if t in PROXIES and (
            kind in ("index", "commodity") or (not kind and not ticker_like)
        ):
            sym, name, tracks = PROXIES[t]
            return {"symbol": sym, "kind": "stock", "name": name, "tracks": tracks}
        m = FX_RX.match(text.strip())
        if m and (kind == "fx" or "/" in text):
            a, b = m.group(1).upper(), m.group(2).upper()
            if a in CURRENCIES and b in CURRENCIES and a != b:
                return {"symbol": f"{a}/{b}", "kind": "fx", "name": f"{a} in {b}"}
            if kind == "fx":
                raise ValueError("Write a currency pair like EUR/USD.")
        if kind == "fx":
            raise ValueError("Write a currency pair like EUR/USD.")
        return None

    def fx_quote(self, symbol: str) -> dict:
        q = self.history_client().quote(symbol)
        return {
            "price": float(q["close"]) if q.get("close") else None,
            "change_day": _r(float(q["percent_change"]))
            if q.get("percent_change")
            else None,
        }

    # -- history and technicals --------

    def history(self, text: str, days: int = 400) -> dict:
        w = self.find(text) or self.resolve(text)  # type: ignore[attr-defined]
        days = max(30, min(1300, int(days)))
        key = f"history:{w['kind']}:{w['symbol']}:{days}"

        def load() -> dict:
            if w["kind"] == "crypto":
                rows = coin_history(self.crypto(), w["id"], min(days, 365))  # type: ignore[attr-defined]
                source = "CoinGecko daily closes (free API: up to one year)"
            else:
                rows = self.history_client().series(w["symbol"], days)
                source = "Twelve Data daily prices"
            return {
                "symbol": w["symbol"],
                "kind": w["kind"],
                "name": w.get("name") or w["symbol"],
                "tracks": w.get("tracks", ""),
                "source": source,
                "candles": rows,
                "has_ohlc": bool(rows) and rows[-1]["open"] is not None,
                "as_of": rows[-1]["date"] if rows else None,
                "fetched": self.clock().isoformat(timespec="minutes"),  # type: ignore[attr-defined]
            }

        return self._cached(key, load, HISTORY_SECONDS)  # type: ignore[attr-defined]

    def technicals(self, text: str, days: int = 400) -> dict:
        h = self.history(text, days)
        rows = h["candles"]
        closes = [r["close"] for r in rows]
        if not closes:
            raise MarketDataError("No price history for that yet.")
        ohlc = h["has_ohlc"]
        highs = [r["high"] for r in rows] if ohlc else None
        lows = [r["low"] for r in rows] if ohlc else None
        year = 365 if h["kind"] in ("crypto", "fx") else 252
        s = ind.summary(closes, highs, lows, year if h["kind"] == "crypto" else 252)
        m = ind.macd(closes)
        return {
            **{
                k: h[k] for k in ("symbol", "kind", "name", "tracks", "source", "as_of")
            },
            "has_ohlc": ohlc,
            "summary": {
                k: (_r(v, 4) if isinstance(v, float) else v) for k, v in s.items()
            },
            "series": {
                "dates": [r["date"] for r in rows],
                "open": [r["open"] for r in rows],
                "high": [r["high"] for r in rows],
                "low": [r["low"] for r in rows],
                "close": closes,
                "volume": [r["volume"] for r in rows],
                "sma50": [_r(v, 4) for v in ind.sma(closes, 50)],
                "sma200": [_r(v, 4) for v in ind.sma(closes, 200)],
                "ema20": [_r(v, 4) for v in ind.ema(closes, 20)],
                "rsi": [_r(v, 2) for v in ind.rsi(closes)],
                "macd": [_r(v, 4) for v in m["macd"]],
                "macd_signal": [_r(v, 4) for v in m["signal"]],
                "macd_hist": [_r(v, 4) for v in m["hist"]],
            },
            "note": ANALYSIS,
        }

    # -- filings --------

    def edgar(self):
        contact = self.modules.get("markets").get("sec_contact", "")  # type: ignore[attr-defined]
        return self.edgar_factory(contact)

    def _cik(self, symbol: str) -> Optional[dict]:
        table = self._cached(  # type: ignore[attr-defined]
            "search:sec-tickers", lambda: self.edgar().tickers(), FILINGS_SECONDS
        )
        return table.get(symbol.upper().replace(".", "-")) or table.get(symbol.upper())

    def fundamentals(self, text: str) -> dict:
        w = self.find(text) or self.resolve(text)  # type: ignore[attr-defined]
        if w["kind"] != "stock":
            raise MarketDataError(
                "Company filings exist only for stocks (not crypto or currencies)."
            )
        return self._cached(  # type: ignore[attr-defined]
            f"filings:{w['symbol']}", lambda: self._fundamentals(w), FILINGS_SECONDS
        )

    def _fundamentals(self, w: dict) -> dict:
        found = self._cik(w["symbol"])
        if not found:
            return {
                "symbol": w["symbol"],
                "available": False,
                "message": "No SEC filings for this symbol. Funds (ETFs) and "
                "companies listed outside the US don't file these reports.",
            }
        cik = found["cik"]
        sec = self.edgar()
        facts = sec.facts(cik)
        subs = sec.submissions(cik)
        years = fd.annual(facts)
        bal = fd.latest_balance(facts)
        shares = fd.shares_outstanding(facts)
        info = fd.company(subs)
        price = None
        try:
            if self.has_stock_key():  # type: ignore[attr-defined]
                price = self.stocks().quote(w["symbol"]).get("c") or None  # type: ignore[attr-defined]
        except MarketDataError:
            price = None
        if price is None:
            try:
                h = self.history(w["symbol"])
                price = h["candles"][-1]["close"] if h["candles"] else None
            except MarketDataError:
                price = None
        cap = price * shares["value"] if price and shares else None
        y0 = years[0] if years else {}
        ratios = {
            "P/E (last fiscal year)": _r(price / y0["eps_diluted"])
            if price and y0.get("eps_diluted") and y0["eps_diluted"] > 0
            else None,
            "Net margin %": _r(y0["net_income"] / y0["revenue"] * 100)
            if y0.get("revenue") and y0.get("net_income") is not None
            else None,
            "Revenue growth %": _r(fd.growth(years, "revenue")),
            "Net income growth %": _r(fd.growth(years, "net_income")),
            "Debt to equity": _r(bal["debt"] / bal["equity"])
            if bal.get("debt") is not None and bal.get("equity")
            else None,
            "Free cash flow yield %": _r(y0["free_cash_flow"] / cap * 100)
            if cap and y0.get("free_cash_flow") is not None
            else None,
        }
        return {
            "symbol": w["symbol"],
            "available": True,
            "cik": cik,
            "company": info,
            "years": years,
            "balance": bal,
            "shares": shares,
            "price": price,
            "market_cap": cap,
            "ratios": ratios,
            "filings": fd.filings(subs, cik),
            "source": "SEC EDGAR (what the company filed)",
            "fetched": self.clock().isoformat(timespec="minutes"),  # type: ignore[attr-defined]
        }

    def screen(self, text: str) -> dict:
        w = self.find(text) or self.resolve(text)  # type: ignore[attr-defined]
        cfg = self.modules.get("markets").get("screening")  # type: ignore[attr-defined]
        if w["kind"] != "stock":
            return {
                "symbol": w["symbol"],
                **sc.screen(
                    "",
                    "",
                    {},
                    None,
                    None,
                    cfg,
                    "crypto" if w["kind"] == "crypto" else "fx",
                ),
            }
        f = self.fundamentals(text)
        if not f.get("available"):
            return {
                "symbol": w["symbol"],
                "overall": "can't tell",
                "tests": [],
                "settings": sc.settings_for(cfg),
                "note": f.get("message", "") + " " + sc.NOTE,
            }
        res = sc.screen(
            f["company"]["sic"],
            f["company"]["industry"],
            f["balance"],
            f["years"][0] if f["years"] else None,
            f["market_cap"],
            cfg,
        )
        bal = f["balance"]["sources"]
        dated = sorted({s["end"] for s in bal.values() if s.get("end")})
        return {
            "symbol": w["symbol"],
            **res,
            "as_of": dated[-1] if dated else None,
            "price": f["price"],
            "source": "SEC filings and today's price",
        }

    # -- news --------

    def labelled_news(self, items: list[dict]) -> list[dict]:
        out = []
        for n in items:
            lab = nw.label(n.get("headline", ""), n.get("source", ""), n.get("url", ""))
            out.append({**n, **lab, "label_text": nw.LABELS[lab["label"]]})
        return out

    # -- opportunity report --------

    def report(self, text: str) -> dict:
        w = self.find(text) or self.resolve(text)  # type: ignore[attr-defined]
        return self._cached(  # type: ignore[attr-defined]
            f"report:{w['kind']}:{w['symbol']}", lambda: self._report(w), 3600
        )

    def evidence(self, w: dict) -> dict:
        """The facts a report rests on, each with its source and date."""
        facts: list[dict] = []
        gaps: list[str] = []
        sources: list[dict] = []

        def add(label: str, value: Any, source: str, when: Optional[str]) -> None:
            if value is None or value == "":
                return
            facts.append(
                {"fact": label, "value": value, "source": source, "date": when}
            )

        name = w.get("name") or w["symbol"]
        try:
            r = self.research(w["symbol"])  # type: ignore[attr-defined]
            when = self.clock().date().isoformat()  # type: ignore[attr-defined]
            who = "CoinGecko" if w["kind"] == "crypto" else "Finnhub"
            for k, v in (r.get("facts") or {}).items():
                add(k, v, who, when)
            if r.get("about"):
                add("About", r["about"], who, when)
            if r.get("analysts"):
                a = r["analysts"]
                add(
                    "Analyst ratings (Wall Street, not ALFRED)",
                    f"{a['strong_buy'] + a['buy']} buy, {a['hold']} hold, "
                    f"{a['sell'] + a['strong_sell']} sell",
                    "Finnhub",
                    a.get("period"),
                )
            if r.get("next_earnings"):
                add("Next earnings date", r["next_earnings"], "Finnhub", when)
            sources.append({"name": who, "date": when})
        except MarketDataError as exc:
            gaps.append(f"Current price and facts: {exc}")
        try:
            t = self.technicals(w["symbol"])
            s = t["summary"]
            src = t["source"]
            for label, key in (
                ("50-day average", "sma50"),
                ("200-day average", "sma200"),
                ("RSI (14 days)", "rsi14"),
                ("RSI zone", "rsi_zone"),
                ("Volatility, 30 days, yearly %", "volatility30"),
                ("Largest fall in the last year %", "max_drawdown_1y"),
                ("Change over 3 months %", "change_3m"),
                ("Change over 1 year %", "change_1y"),
                ("1-year high", "high_1y"),
                ("1-year low", "low_1y"),
            ):
                v = s.get(key)
                add(label, _r(v) if isinstance(v, float) else v, src, t["as_of"])
            if s.get("macd_above_signal") is not None:
                add(
                    "MACD",
                    "above its signal line"
                    if s["macd_above_signal"]
                    else "below its signal line",
                    src,
                    t["as_of"],
                )
            for lv in s.get("support") or []:
                add(
                    "Support level (past turning points)",
                    _r(lv["price"]),
                    src,
                    t["as_of"],
                )
            for lv in s.get("resistance") or []:
                add(
                    "Resistance level (past turning points)",
                    _r(lv["price"]),
                    src,
                    t["as_of"],
                )
            sources.append({"name": src, "date": t["as_of"]})
        except MarketDataError as exc:
            gaps.append(f"Price history: {exc}")
        if w["kind"] == "stock":
            try:
                f = self.fundamentals(w["symbol"])
                if f.get("available"):
                    for y in f["years"][:3]:
                        src = y["sources"].get("revenue") or next(
                            iter(y["sources"].values()), {}
                        )
                        tag = f"{src.get('form', '10-K')} filed {src.get('filed', '')}"
                        fy = y["year_end"][:4]
                        add(
                            f"Revenue, year to {y['year_end']}",
                            y.get("revenue"),
                            f"SEC {tag}",
                            y["year_end"],
                        )
                        add(
                            f"Net income, year to {y['year_end']}",
                            y.get("net_income"),
                            f"SEC {tag}",
                            y["year_end"],
                        )
                        add(
                            f"Free cash flow, FY{fy}",
                            y.get("free_cash_flow"),
                            f"SEC {tag}",
                            y["year_end"],
                        )
                    for k, v in f["ratios"].items():
                        add(
                            k, v, "ALFRED from SEC filings and price", f["fetched"][:10]
                        )
                    b = f["balance"]
                    for k, label in (
                        ("cash", "Cash"),
                        ("debt", "Debt"),
                        ("equity", "Shareholders' equity"),
                    ):
                        src = b["sources"].get(k) or b["sources"].get("debt_long") or {}
                        add(
                            label,
                            b.get(k),
                            "SEC "
                            + f"{src.get('form', '')} filed {src.get('filed', '')}",
                            src.get("end"),
                        )
                    for fl in f["filings"][:4]:
                        add(
                            f"Filing {fl['form']}",
                            f"filed {fl['filed']}"
                            + (f", items {fl['items']}" if fl.get("items") else ""),
                            fl["url"],
                            fl["filed"],
                        )
                    sources.append({"name": "SEC EDGAR", "date": f["fetched"][:10]})
                else:
                    gaps.append(f["message"])
            except MarketDataError as exc:
                gaps.append(f"Company filings: {exc}")
            try:
                scr = self.screen(w["symbol"])
                if scr["settings"]["enabled"]:
                    add(
                        "Sharia screen ("
                        + sc.STANDARDS[scr["settings"]["standard"]]["name"]
                        + ")",
                        scr["overall"],
                        "ALFRED screen from SEC filings",
                        scr.get("as_of"),
                    )
            except MarketDataError:
                pass
        try:
            news = (self.research(w["symbol"]) or {}).get("news") or []  # type: ignore[attr-defined]
        except MarketDataError:
            news = []
        for n in news[:6]:
            add(
                f"News ({n.get('label_text', 'unlabelled')})",
                n["headline"],
                n.get("source") or "news",
                n.get("date"),
            )
        if w["kind"] == "crypto":
            gaps.append(
                "No company accounts exist for a cryptocurrency; "
                "news isn't included for coins."
            )
        return {"name": name, "facts": facts, "gaps": gaps, "sources": sources}

    def _report(self, w: dict) -> dict:
        ev = self.evidence(w)
        now = self.clock().isoformat(timespec="minutes")  # type: ignore[attr-defined]
        out = {
            "symbol": w["symbol"],
            "kind": w["kind"],
            "name": ev["name"],
            "made": now,
            "facts": ev["facts"],
            "gaps": ev["gaps"],
            "sources": ev["sources"],
            "narrative": None,
            "problems": [],
            "note": "Research, not advice: ALFRED doesn't say buy, sell or hold, and "
            "indicators describe the past.",
        }
        if not ev["facts"]:
            out["message"] = "No data could be read, so there's nothing to write from."
            return out
        writer = getattr(self, "writer", None)
        if writer is None:
            out["message"] = (
                "No AI model is running, so this report has the facts only."
            )
            return out
        lines = "\n".join(
            f"- {f['fact']}: {f['value']} (source: {f['source']}; date: {f['date']})"
            for f in ev["facts"]
        )
        gaps = "\n".join(f"- {g}" for g in ev["gaps"]) or "- none"
        user = (
            f"Asset: {ev['name']} ({w['symbol']}, {w['kind']}).\n<facts>\n{lines}\n"
            f"</facts>\nNot available:\n{gaps}"
        )
        try:
            raw = writer(REPORT_SYSTEM, user)
        except Exception as exc:  # noqa: BLE001 - shown on the page
            out["message"] = f"The AI model couldn't write the report: {exc}"
            return out
        parsed = _json(raw)
        if parsed is None:
            out["message"] = (
                "The AI model's answer couldn't be read; the facts are below."
            )
            return out
        narrative = {
            "thesis": str(parsed.get("thesis") or "")[:600],
            "bull": [str(x)[:300] for x in (parsed.get("bull") or [])][:4],
            "neutral": [str(x)[:300] for x in (parsed.get("neutral") or [])][:4],
            "bear": [str(x)[:300] for x in (parsed.get("bear") or [])][:4],
            "risks": [str(x)[:300] for x in (parsed.get("risks") or [])][:4],
            "uncertainty": str(parsed.get("uncertainty") or "")[:600],
        }
        out["narrative"] = narrative
        out["problems"] = check_narrative(narrative, user)
        return out

    # -- holdings (read-only) --------

    def holdings(self) -> list[dict]:
        return list(self.modules.get("markets").get("holdings") or [])  # type: ignore[attr-defined]

    def add_holding(
        self, text: str, quantity: float, cost: Optional[float] = None, kind: str = ""
    ) -> dict:
        quantity = float(quantity)
        if quantity <= 0:
            raise ValueError("The quantity must be more than zero.")
        if cost is not None and float(cost) < 0:
            raise ValueError("The cost can't be negative.")
        items = self.holdings()
        if len(items) >= MAX_HOLDINGS:
            raise ValueError(f"Up to {MAX_HOLDINGS} holdings.")
        w = self.resolve_extra(text, kind) or self.resolve(
            text, kind if kind in ("stock", "crypto") else ""
        )  # type: ignore[attr-defined]
        known = self.find(w["symbol"])  # type: ignore[attr-defined]
        if known and known.get("name"):
            w = {**w, "name": known["name"]}
        elif w["kind"] == "stock" and not w.get("name") and self.has_stock_key():  # type: ignore[attr-defined]
            try:
                w = {**w, "name": self.stocks().profile(w["symbol"]).get("name", "")}  # type: ignore[attr-defined]
            except MarketDataError:
                pass
        h = {
            "id": uuid.uuid4().hex[:8],
            "symbol": w["symbol"],
            "kind": w["kind"],
            "id_coin": w.get("id", ""),
            "name": w.get("name") or w["symbol"],
            "quantity": quantity,
            "cost": None if cost is None else float(cost),
        }
        items.append(h)
        self.modules.update("markets", holdings=items)  # type: ignore[attr-defined]
        self.forget()  # type: ignore[attr-defined]
        return h

    def remove_holding(self, hid: str) -> bool:
        items = self.holdings()
        kept = [h for h in items if h["id"] != hid]
        self.modules.update("markets", holdings=kept)  # type: ignore[attr-defined]
        self.forget()  # type: ignore[attr-defined]
        return len(kept) != len(items)

    def import_holdings(self, text: str) -> dict:
        """CSV with symbol, quantity and (optional) cost per unit and kind."""
        reader = csv.DictReader(io.StringIO(text.strip()))
        if not reader.fieldnames:
            raise ValueError("The file is empty.")
        cols = {c.strip().lower(): c for c in reader.fieldnames}

        def col(*names: str) -> Optional[str]:
            return next((cols[n] for n in names if n in cols), None)

        c_sym = col("symbol", "ticker", "asset", "coin")
        c_qty = col("quantity", "qty", "shares", "units", "amount")
        c_cost = col("cost", "cost per unit", "average cost", "avg cost", "price paid")
        c_kind = col("kind", "type")
        if not c_sym or not c_qty:
            raise ValueError("The file needs a symbol column and a quantity column.")
        added, problems = [], []
        for i, row in enumerate(reader, start=2):
            sym = (row.get(c_sym) or "").strip()
            if not sym:
                continue
            try:
                qty = float(str(row.get(c_qty) or "").replace(",", ""))
                cost_raw = (
                    str(row.get(c_cost) or "").replace(",", "").replace("$", "").strip()
                    if c_cost
                    else ""
                )
                kind = (row.get(c_kind) or "").strip().lower() if c_kind else ""
                added.append(
                    self.add_holding(
                        sym, qty, float(cost_raw) if cost_raw else None, kind
                    )
                )
            except (ValueError, MarketDataError) as exc:
                problems.append(f"Line {i} ({sym}): {exc}")
        return {"added": added, "problems": problems}

    def portfolio(self) -> dict:
        return self._cached("portfolio", self._portfolio)  # type: ignore[attr-defined]

    def _portfolio(self) -> dict:
        items = self.holdings()
        rows = []
        coins = [h for h in items if h["kind"] == "crypto"]
        prices: dict[tuple[str, str], dict] = {}
        if coins:
            try:
                for c in self.crypto().markets(sorted({h["id_coin"] for h in coins})):  # type: ignore[attr-defined]
                    prices[("crypto", c["id"])] = {
                        "price": c.get("current_price"),
                        "change_day": _r(c.get("price_change_percentage_24h")),
                    }
            except MarketDataError:
                pass
        for h in items:
            key = (
                ("crypto", h["id_coin"])
                if h["kind"] == "crypto"
                else (h["kind"], h["symbol"])
            )
            if key not in prices and h["kind"] != "crypto":
                try:
                    if h["kind"] == "fx":
                        prices[key] = self.fx_quote(h["symbol"])
                    else:
                        q = self.stocks().quote(h["symbol"])  # type: ignore[attr-defined]
                        prices[key] = {
                            "price": q.get("c") or None,
                            "change_day": _r(q.get("dp")),
                        }
                except MarketDataError as exc:
                    prices[key] = {"price": None, "change_day": None, "error": str(exc)}
            p = prices.get(key) or {"price": None, "change_day": None}
            value = p["price"] * h["quantity"] if p.get("price") else None
            basis = h["cost"] * h["quantity"] if h.get("cost") is not None else None
            rows.append(
                {
                    **h,
                    "price": p.get("price"),
                    "change_day": p.get("change_day"),
                    "value": value,
                    "basis": basis,
                    "gain": value - basis
                    if value is not None and basis is not None
                    else None,
                    "gain_pct": (value / basis - 1) * 100
                    if value is not None and basis
                    else None,
                    "error": p.get("error", ""),
                }
            )
        total = sum(r["value"] for r in rows if r["value"] is not None)
        for r in rows:
            r["weight"] = (
                r["value"] / total * 100 if r["value"] is not None and total else None
            )
        priced = [r for r in rows if r["value"] is not None]
        basis = [r for r in priced if r["basis"] is not None]
        heavy = [r for r in rows if r["weight"] is not None and r["weight"] >= 25]
        return {
            "rows": rows,
            "total": total if priced else None,
            "missing": [r["symbol"] for r in rows if r["value"] is None],
            "gain": sum(r["gain"] for r in basis) if basis else None,
            "basis": sum(r["basis"] for r in basis) if basis else None,
            "concentration": [
                f"{r['name']} is {r['weight']:.0f}% of what's priced." for r in heavy
            ],
            "by_kind": {
                k: sum(r["value"] for r in priced if r["kind"] == k)
                for k in sorted({r["kind"] for r in priced})
            },
            "note": "Entered by you; ALFRED reads prices only and can't trade.",
        }


def _json(raw: str) -> Optional[dict]:
    text = (raw or "").strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


_SCALE = {
    "trillion": 1e12, "tn": 1e12, "t": 1e12,
    "billion": 1e9, "bn": 1e9, "b": 1e9,
    "million": 1e6, "mn": 1e6, "m": 1e6,
    "thousand": 1e3, "k": 1e3,
}  # fmt: skip
_NUM = re.compile(
    r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*(trillion|billion|million|thousand|tn|bn|mn|[tbmk])?\b",
    re.I,
)


def _numbers(text: str) -> list[tuple[str, float, float]]:
    """(as written, value, rounding allowance) for every number in ``text``."""
    out = []
    for m in _NUM.finditer(text or ""):
        raw, unit = m.group(1), (m.group(2) or "").lower()
        digits = raw.replace(",", "")
        try:
            v = float(digits)
        except ValueError:
            continue
        scale = _SCALE.get(unit, 1.0)
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        out.append((m.group(0).strip(), v * scale, 0.5 * 10**-decimals * scale))
    return out


def check_narrative(narrative: dict, facts: str) -> list[dict]:
    """Figures in the write-up that aren't in the facts it was given.

    A figure passes when some fact rounds to it ("$391 billion" for
    391,035,000,000; "RSI of 62" for 61.83) or is within half a percent.
    Small counts (up to 12, like "3 months") are allowed.
    """
    known = [v for _, v, _ in _numbers(facts)]
    text = "\n".join(
        [narrative.get("thesis", ""), narrative.get("uncertainty", "")]
        + [
            x
            for k in ("bull", "neutral", "bear", "risks")
            for x in narrative.get(k, [])
        ]
    )
    problems: list[dict] = []
    seen: set[str] = set()
    for shown, v, allow in _numbers(text):
        if v <= 12 or shown in seen:
            continue
        ok = any(abs(v - f) <= max(allow, 0.005 * abs(f)) for f in known)
        if not ok:
            seen.add(shown)
            problems.append(
                {"text": shown, "why": "Not in the data this report was written from."}
            )
    return problems
