"""Phase E markets: history, technicals, filings, screening, news labels,
reports and holdings, against pretend data sources (never the real ones)."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.core.types import ToolCall
from openjarvis.modules.markets import news as nw
from openjarvis.modules.markets.deep import check_narrative
from openjarvis.modules.markets.service import MarketsService
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.fake_markets import GOOD_KEY
from tests.personal.fake_markets_deep import HISTORY_KEY, FakeDeep

P = "/v1/personal"
NOW = datetime(2026, 12, 17, 9, 0)
CONTACT = "owner@example.com"


@pytest.fixture
def fake():
    return FakeDeep()


@pytest.fixture
def written():
    return {"prompts": [], "reply": None}


@pytest.fixture
def personal(tmp_path):
    return PersonalStore(tmp_path / "personal.json")


@pytest.fixture
def mgr(tmp_path, fake, written, personal):
    def writer(system, user):
        written["prompts"].append((system, user))
        if written["reply"] is not None:
            return written["reply"]
        return json.dumps(
            {
                "thesis": "A hardware maker with revenue of $430 billion last year.",
                "bull": [
                    "Revenue grew 4.9% to 430 billion.",
                    "Free cash flow was $110 billion.",
                ],
                "neutral": ["Debt to equity is 1.25."],
                "bear": ["Some analysts expect a price of 999."],
                "risks": ["Competition."],
                "uncertainty": "The filings don't show next year's demand.",
            }
        )

    def factory(ws, keys, modules, approvals):
        markets = MarketsService(
            modules,
            keys,
            crypto_factory=fake.crypto_factory(),
            stocks_factory=fake.stocks_factory(),
            history_factory=fake.history_factory(),
            edgar_factory=fake.edgar_factory(),
            writer=writer,
            clock=lambda: NOW,
        )
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, markets=markets, workspace=ws
        )

    return WorkspaceManager(
        tmp_path,
        personal,
        runtime_factory=factory,
        clock=lambda: NOW,
        use_system_keyring=False,
    )


@pytest.fixture
def agent():
    return SimpleNamespace(_tools=[], _executor=ToolExecutor([]))


@pytest.fixture
def api(mgr, agent, personal):
    app = FastAPI()
    app.state.personal_store = personal
    app.state.workspaces = mgr
    app.state.agent = agent
    app.include_router(router)
    c = TestClient(app)
    assert c.put(f"{P}/modules/markets", json={"enabled": True}).status_code == 200
    return c


def keys(api):
    assert api.put(f"{P}/markets/key", json={"key": GOOD_KEY}).status_code == 200
    r = api.put(f"{P}/markets/history-key", json={"key": HISTORY_KEY})
    assert r.status_code == 200 and r.json()["has_history_key"], r.text
    r = api.put(f"{P}/markets/research-settings", json={"sec_contact": CONTACT})
    assert r.status_code == 200, r.text


# -- keys and finding things ----------


def test_history_key_is_checked_and_needed(api):
    r = api.get(f"{P}/markets/technicals", params={"symbol": "AAPL"})
    assert r.status_code == 502 and "Twelve Data key" in r.json()["detail"]
    r = api.put(f"{P}/markets/history-key", json={"key": "wrong-key"})
    assert r.status_code == 502 and "didn't accept" in r.json()["detail"]
    assert api.get(f"{P}/markets/status").json()["has_history_key"] is False


def test_indices_commodities_and_currency_pairs(api):
    keys(api)
    add = lambda s, k="": api.post(  # noqa: E731
        f"{P}/markets/watchlist", json={"symbol": s, "kind": k}
    ).json()["added"]
    spy = add("S&P 500")
    assert (spy["symbol"], spy["tracks"]) == ("SPY", "S&P 500")
    assert add("gold")["symbol"] == "GLD"
    assert add("DOW")["symbol"] == "DOW"  # a ticker in capitals is the stock
    fx = add("eur/usd")
    assert (fx["symbol"], fx["kind"]) == ("EUR/USD", "fx")
    r = api.post(
        f"{P}/markets/watchlist", json={"symbol": "platinum", "kind": "commodity"}
    )
    assert r.status_code == 422 and "fund that tracks" in r.json()["detail"]
    rows = {x["symbol"]: x for x in api.get(f"{P}/markets/watchlist").json()["items"]}
    assert rows["EUR/USD"]["price"] == 1.0831 and rows["EUR/USD"]["change_day"] == 0.42
    assert rows["SPY"]["tracks"] == "S&P 500"
    r = api.delete(f"{P}/markets/watchlist/EUR/USD")
    assert r.status_code == 200
    assert "EUR/USD" not in {x["symbol"] for x in r.json()["items"]}


# -- history and technicals ----------


def test_technicals_for_a_stock(api, fake):
    keys(api)
    r = api.get(f"{P}/markets/technicals", params={"symbol": "AAPL"})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["has_ohlc"] and t["as_of"] == "2026-12-16"
    s = t["summary"]
    assert s["price"] == 200.0 and s["sma200"] is not None
    assert s["rsi_zone"].split(" ")[0] in ("neutral", "overbought", "oversold")
    assert len(t["series"]["close"]) == 400 == len(t["series"]["rsi"])
    assert t["note"] == "Analysis of past prices, not a prediction."
    before = fake.twelve_calls
    api.get(f"{P}/markets/technicals", params={"symbol": "AAPL"})
    assert fake.twelve_calls == before  # daily data is kept for a few hours


def test_crypto_history_is_closes_for_a_year(api):
    r = api.get(f"{P}/markets/technicals", params={"symbol": "BTC", "days": 1000})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["has_ohlc"] is False and t["source"].startswith("CoinGecko")
    assert len(t["series"]["close"]) == 366
    assert t["summary"]["atr14"] is None  # needs highs and lows


def test_unknown_symbol_history(api):
    keys(api)
    r = api.get(f"{P}/markets/technicals", params={"symbol": "NOPE"})
    assert r.status_code == 502 and "no prices" in r.json()["detail"]


# -- filings ----------


def test_fundamentals_from_filings(api, fake):
    keys(api)
    f = api.get(f"{P}/markets/fundamentals", params={"symbol": "AAPL"}).json()
    assert f["available"] and f["company"]["industry"] == "Electronic Computers"
    assert [y["year_end"][:4] for y in f["years"]] == ["2026", "2025", "2024", "2023"]
    y = f["years"][0]
    assert (y["revenue"], y["net_income"], y["free_cash_flow"]) == (430e9, 108e9, 110e9)
    assert y["sources"]["revenue"]["form"] == "10-K"
    assert f["years"][1]["revenue"] == 410e9  # the quarterly figure is ignored
    assert f["balance"]["assets"] == 360e9 and f["balance"]["debt"] == 100e9
    assert f["market_cap"] == 3e12  # 200 × 15 billion shares
    assert f["ratios"] == {
        "P/E (last fiscal year)": 28.57,
        "Net margin %": 25.12,
        "Revenue growth %": 4.88,
        "Net income growth %": 8.0,
        "Debt to equity": 1.25,
        "Free cash flow yield %": 3.67,
    }
    assert [x["form"] for x in f["filings"]] == ["8-K", "10-K", "10-Q"]
    assert f["filings"][1]["url"].endswith("/1111/000000000126000001/ex10k.htm")
    # The SEC hears the owner's contact, as it asks.
    assert all(CONTACT in a for a in fake.sec_agents)


def test_filings_need_a_contact_and_a_company(api):
    r = api.get(f"{P}/markets/fundamentals", params={"symbol": "AAPL"})
    assert r.status_code == 502 and "contact email" in r.json()["detail"]
    assert (
        api.put(
            f"{P}/markets/research-settings", json={"sec_contact": "nope"}
        ).status_code
        == 422
    )
    keys(api)
    f = api.get(f"{P}/markets/fundamentals", params={"symbol": "SPY"}).json()
    assert f["available"] is False and "ETFs" in f["message"]
    r = api.get(f"{P}/markets/fundamentals", params={"symbol": "BTC"})
    assert r.status_code == 502 and "only for stocks" in r.json()["detail"]


# -- Sharia screen ----------


def test_screen_shows_every_test_and_follows_the_settings(api):
    keys(api)
    s = api.get(f"{P}/markets/screen", params={"symbol": "AAPL"}).json()
    assert s["overall"] == "pass" and s["settings"]["standard"] == "aaoifi"
    tests = {t["name"]: t for t in s["tests"]}
    assert tests["Main business"]["value"] == "SIC 3571: Electronic Computers"
    assert tests["Debt"]["value"] == 3.33 and tests["Debt"]["limit"] == 30.0
    assert tests["Cash and interest-bearing investments"]["value"] == 2.0
    assert tests["Receivables"]["result"] == "not used"
    assert tests["Non-compliant income"]["value"] == 0.93
    assert "not a ruling" in s["note"]
    # MSCI style divides by total assets.
    api.put(
        f"{P}/markets/research-settings",
        json={"screening": {"enabled": True, "standard": "msci"}},
    )
    tests = {
        t["name"]: t
        for t in api.get(f"{P}/markets/screen", params={"symbol": "AAPL"}).json()[
            "tests"
        ]
    }
    assert tests["Debt"]["value"] == 27.78 and tests["Receivables"]["value"] == 9.17
    # The owner's own, stricter limit.
    api.put(
        f"{P}/markets/research-settings",
        json={"screening": {"standard": "aaoifi", "debt": 3}},
    )
    s = api.get(f"{P}/markets/screen", params={"symbol": "AAPL"}).json()
    assert s["overall"] == "fail"
    bad = api.put(f"{P}/markets/research-settings", json={"screening": {"debt": 300}})
    assert bad.status_code == 422


def test_screen_business_activity_and_crypto(api):
    keys(api)
    s = api.get(f"{P}/markets/screen", params={"symbol": "BUD"}).json()
    assert s["overall"] == "fail"
    assert s["tests"][0]["how"] == "Excluded: Alcoholic drinks"
    c = api.get(f"{P}/markets/screen", params={"symbol": "BTC"}).json()
    assert c["overall"] == "not screened" and "scholars differ" in c["note"]


# -- news labels ----------


@pytest.mark.parametrize(
    "headline,source,url,want",
    [
        (
            "Example Corp reports fourth-quarter results",
            "Business Wire",
            "",
            "confirmed",
        ),
        ("Example Corp files annual report", "", "https://www.sec.gov/x", "confirmed"),
        ("Example Corp cuts 5% of staff", "Reuters", "", "reported"),
        (
            "Example Corp in talks to buy rival, sources say",
            "Reuters",
            "",
            "unconfirmed",
        ),
        ("Example Corp reportedly weighing sale", "Bloomberg", "", "unconfirmed"),
        ("Is Example Corp the next big thing?", "Reuters", "", "unconfirmed"),
        ("Example Corp to launch phone in May", "CNBC", "", "reported"),
        ("Example Corp upgraded to buy at Big Bank", "MarketWatch", "", "opinion"),
        ("Example Corp soars", "SomeBlog", "https://blog.example/x", "unconfirmed"),
    ],
)
def test_news_labels(headline, source, url, want):
    got = nw.label(headline, source, url)
    assert got["label"] == want, got
    assert got["why"]


def test_research_news_carries_labels(api):
    keys(api)
    n = api.get(f"{P}/markets/research/AAPL").json()["news"][0]
    assert n["label"] == "unconfirmed" and n["label_text"] == "Unconfirmed"


# -- reports ----------


def test_report_is_written_from_dated_facts_and_checked(api, written):
    keys(api)
    r = api.post(f"{P}/markets/report", params={"symbol": "AAPL"})
    assert r.status_code == 200, r.text
    rep = r.json()
    system, user = written["prompts"][-1]
    assert "Never say buy, sell or hold" in system
    assert "<facts>" in user and "source: SEC 10-K filed 2026-11-01" in user
    assert "Revenue, year to 2026-09-28: 430000000000.0" in user
    assert rep["narrative"]["thesis"].startswith("A hardware maker")
    # "999" is in no fact; "430 billion", "4.9%" and "1.25" are.
    assert [p["text"] for p in rep["problems"]] == ["999"]
    assert {s["name"] for s in rep["sources"]} >= {"Finnhub", "SEC EDGAR"}
    assert "not advice" in rep["note"]


def test_report_without_a_readable_answer_keeps_the_facts(api, written):
    keys(api)
    written["reply"] = "Sorry, I can't."
    rep = api.post(f"{P}/markets/report", params={"symbol": "AAPL"}).json()
    assert rep["narrative"] is None and rep["facts"]
    assert "couldn't be read" in rep["message"]


def test_check_narrative_rounding():
    facts = "- Revenue: 391035000000.0\n- RSI (14 days): 61.83\n- Net margin %: 23.97"
    ok = {
        "thesis": "Revenue of $391 billion, RSI near 62 and a 24% margin.",
        "bull": [],
    }
    assert check_narrative(ok, facts) == []
    bad = {"thesis": "Revenue of $500 billion.", "bull": ["A 35% margin."]}
    assert [p["text"] for p in check_narrative(bad, facts)] == ["500 billion", "35"]


# -- holdings ----------


def test_portfolio_values_and_concentration(api):
    keys(api)
    api.post(
        f"{P}/markets/holdings", json={"symbol": "AAPL", "quantity": 10, "cost": 150}
    )
    api.post(
        f"{P}/markets/holdings", json={"symbol": "BTC", "quantity": 0.5, "cost": 30000}
    )
    p = api.post(
        f"{P}/markets/holdings",
        json={"symbol": "EUR/USD", "quantity": 1000, "cost": 1.05},
    ).json()
    rows = {r["symbol"]: r for r in p["rows"]}
    assert rows["AAPL"]["value"] == 2000.0 and rows["AAPL"]["gain"] == 500.0
    assert rows["BTC"]["value"] == 22500.0 and rows["BTC"]["gain_pct"] == 50.0
    assert rows["EUR/USD"]["value"] == pytest.approx(1083.1)
    assert p["total"] == pytest.approx(25583.1)
    assert p["concentration"] == ["Bitcoin is 88% of what's priced."]
    assert "can't trade" in p["note"]
    p = api.delete(f"{P}/markets/holdings/{rows['AAPL']['id']}").json()
    assert {r["symbol"] for r in p["rows"]} == {"BTC", "EUR/USD"}


def test_holdings_csv_import(api):
    keys(api)
    csv = 'Ticker,Shares,Avg Cost\nAAPL,5,"1,50.00"\nNVDA,2,800\n,3,1\nAAPL,-1,10\n'
    r = api.post(f"{P}/markets/holdings/import", json={"csv": csv}).json()
    assert r["added"] == 2
    assert len(r["problems"]) == 1 and "Line 5" in r["problems"][0]
    r = api.post(f"{P}/markets/holdings/import", json={"csv": "name,price\nx,1\n"})
    assert r.status_code == 422 and "symbol column" in r.json()["detail"]


# -- Alfred ----------


def test_new_tools_by_voice(api, agent):
    keys(api)
    names = {t.spec.name for t in agent._tools}
    assert {
        "markets_technicals",
        "markets_fundamentals",
        "markets_sharia_screen",
        "markets_report",
        "markets_portfolio",
    } <= names

    def call(name, **args):
        return agent._executor.execute(
            ToolCall(id="1", name=name, arguments=json.dumps(args))
        )

    out = json.loads(call("markets_technicals", symbol="AAPL").content)
    assert out["summary"]["price"] == 200.0 and "not a prediction" in out["note"]
    out = json.loads(call("markets_fundamentals", symbol="AAPL").content)
    assert out["ratios"]["Debt to equity"] == 1.25
    out = json.loads(call("markets_sharia_screen", symbol="BUD").content)
    assert out["overall"] == "fail"


def test_prompt_note_covers_phase_e(api, mgr):
    note = mgr.runtime().prompt_note()
    assert "not the future" in note and "not a ruling" in note
