"""The Markets module, against pretend CoinGecko and Finnhub (never the real ones)."""

from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.core.types import ToolCall
from openjarvis.modules.markets.service import MarketsService, usd
from openjarvis.modules.markets.tools import TOOL_NAMES as MARKETS_TOOLS
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.fake_markets import GOOD_KEY, FakeMarkets

P = "/v1/personal"
NOW = datetime(2026, 12, 17, 9, 0)


@pytest.fixture
def fake():
    return FakeMarkets()


@pytest.fixture
def personal(tmp_path):
    return PersonalStore(tmp_path / "personal.json")


@pytest.fixture
def mgr(tmp_path, fake, personal):
    """A fresh install: the Personal workspace is active."""

    def factory(ws, keys, modules, approvals):
        markets = MarketsService(
            modules,
            keys,
            crypto_factory=fake.crypto_factory(),
            stocks_factory=fake.stocks_factory(),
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
def rt(mgr):
    return mgr.runtime()


@pytest.fixture
def markets(rt):
    return rt.markets


def _ours(alerts):
    return [a for a in alerts if ":markets:" in a["id"]]


@pytest.fixture
def agent():
    return SimpleNamespace(_tools=[], _executor=ToolExecutor([]))


@pytest.fixture
def api(mgr, personal, agent):
    app = FastAPI()
    app.state.personal_store = personal
    app.state.workspaces = mgr
    app.state.agent = agent
    app.include_router(router)
    return TestClient(app)


def turn_on(api):
    r = api.put(f"{P}/modules/markets", json={"enabled": True})
    assert r.status_code == 200, r.text


def call(agent, name, **args):
    return agent._executor.execute(
        ToolCall(id="1", name=name, arguments=json.dumps(args))
    )


# -- money words ---------------------------------------------------------------


def test_usd():
    assert usd(45498) == "$45,498.00"
    assert usd(0.00001234) == "$0.00001234"
    assert usd(None) == "no price"


# -- finding symbols -----------------------------------------------------------


def test_resolve_crypto_and_stocks(markets):
    assert markets.resolve("sol")["kind"] == "crypto"
    assert markets.resolve("Solana")["id"] == "solana"
    assert markets.resolve("$BTC")["symbol"] == "BTC"
    # A tiny coin with a stock's ticker doesn't win over the stock.
    assert markets.resolve("AAPL") == {"symbol": "AAPL", "kind": "stock", "name": ""}
    assert markets.resolve("aapl", "crypto")["id"] == "apple-token"
    with pytest.raises(ValueError):
        markets.resolve("")
    with pytest.raises(ValueError):
        markets.resolve("x", "bonds")


def test_company_names_need_the_key(markets):
    with pytest.raises(ValueError):
        markets.resolve("big apple company")
    markets.set_stock_key(GOOD_KEY)
    assert markets.resolve("nvidia")["symbol"] == "NVDA"


def test_bad_key_is_refused(api):
    turn_on(api)
    r = api.put(f"{P}/markets/key", json={"key": "wrong"})
    assert r.status_code == 502
    assert "key" in r.json()["detail"]
    r = api.put(f"{P}/markets/key", json={"key": GOOD_KEY})
    assert r.json()["has_stock_key"] is True
    assert (
        api.put(f"{P}/markets/key", json={"key": ""}).json()["has_stock_key"] is False
    )


# -- the watchlist -------------------------------------------------------------


def test_watchlist_add_quote_remove(api):
    turn_on(api)
    api.put(f"{P}/markets/key", json={"key": GOOD_KEY})
    assert api.post(f"{P}/markets/watchlist", json={"symbol": "btc"}).status_code == 200
    r = api.post(f"{P}/markets/watchlist", json={"symbol": "AAPL"}).json()
    assert r["added"]["name"] == "Apple Inc"
    # Adding again does nothing.
    api.post(f"{P}/markets/watchlist", json={"symbol": "BTC"})
    items = api.get(f"{P}/markets/watchlist").json()["items"]
    assert [(i["symbol"], i["kind"]) for i in items] == [
        ("BTC", "crypto"),
        ("AAPL", "stock"),
    ]
    btc, aapl = items
    assert btc["price"] == 45000.0 and btc["change_7d"] == 6.0
    assert 30 <= len(btc["spark"]) <= 50
    assert aapl["price"] == 200.0 and aapl["change_day"] == 1.2
    assert api.delete(f"{P}/markets/watchlist/bitcoin").status_code == 200
    assert api.delete(f"{P}/markets/watchlist/BTC").status_code == 404
    left = api.get(f"{P}/markets/watchlist").json()["items"]
    assert [i["symbol"] for i in left] == ["AAPL"]


def test_stocks_without_a_key_say_so(api):
    turn_on(api)
    api.post(f"{P}/markets/watchlist", json={"symbol": "NVDA"})
    (row,) = api.get(f"{P}/markets/watchlist").json()["items"]
    assert row["price"] is None
    assert "Finnhub key" in row["error"]


def test_stocks_still_add_while_coingecko_is_busy(api, fake):
    turn_on(api)
    api.put(f"{P}/markets/key", json={"key": GOOD_KEY})
    fake.crypto_down = True
    r = api.post(f"{P}/markets/watchlist", json={"symbol": "AAPL"})
    assert r.status_code == 200 and r.json()["added"]["kind"] == "stock"
    r = api.post(f"{P}/markets/watchlist", json={"symbol": "sol", "kind": "crypto"})
    assert r.status_code == 502 and "too many requests" in r.json()["detail"]


def test_last_good_crypto_price_survives_a_rate_limit(api, fake, markets):
    turn_on(api)
    markets.add("SOL")
    first = api.get(f"{P}/markets/watchlist").json()["items"][0]
    assert first["price"] == 57.09
    fake.crypto_down = True
    markets.forget()
    (row,) = api.get(f"{P}/markets/watchlist").json()["items"]
    assert row["price"] == 57.09 and row["error"] == ""


def test_no_crypto_price_yet_says_why(api, fake, markets):
    turn_on(api)
    markets.add("SOL")
    fake.crypto_down = True
    (row,) = api.get(f"{P}/markets/watchlist").json()["items"]
    assert row["price"] is None and "too many requests" in row["error"]


def test_unknown_coin(api):
    turn_on(api)
    r = api.post(f"{P}/markets/watchlist", json={"symbol": "zzz", "kind": "crypto"})
    assert r.status_code == 422


# -- research ------------------------------------------------------------------


def test_crypto_research(api):
    turn_on(api)
    r = api.get(f"{P}/markets/research/bitcoin").json()
    assert r["name"] == "Bitcoin"
    assert r["about"] == "Bitcoin is a coin. It is old. Third."
    assert r["facts"]["From all-time high %"] == -34.8
    assert r["note"] == "Research only, not financial advice."


def test_stock_research(api):
    turn_on(api)
    api.put(f"{P}/markets/key", json={"key": GOOD_KEY})
    r = api.get(f"{P}/markets/research/AAPL").json()
    assert r["name"] == "Apple Inc"
    assert r["facts"]["P/E (trailing)"] == 30.12
    assert r["facts"]["Market cap"] == 3e12
    assert r["analysts"]["buy"] == 20
    assert r["next_earnings"] == "2027-01-28"
    assert r["news"][0]["headline"] == "Apple does a thing"
    assert r["news"][0]["date"] == "2026-12-16"


# -- alerts --------------------------------------------------------------------


def test_price_rules_and_move_alerts(api, mgr):
    turn_on(api)
    r = api.post(
        f"{P}/markets/rules",
        json={"symbol": "BTC", "direction": "above", "price": 40000},
    )
    (rule,) = r.json()["rules"]
    api.post(
        f"{P}/markets/rules",
        json={"symbol": "SOL", "direction": "below", "price": 10},
    )
    alerts = _ours(mgr.alerts())
    titles = sorted(a["title"] for a in alerts)
    # BTC crossed its line; SOL moved 6.2% (over the 5% default) but is above $10.
    assert titles == ["Bitcoin is above $40,000.00", "Solana is down 6.2% today"]
    # Each pops once.
    first = mgr.alerts(only_new=True)
    assert {a["id"] for a in first} >= {a["id"] for a in alerts}
    assert not _ours(mgr.alerts(only_new=True))
    # Same direction replaces the old line; removing works.
    api.post(
        f"{P}/markets/rules",
        json={"symbol": "BTC", "direction": "above", "price": 50000},
    )
    rules = api.get(f"{P}/markets/watchlist").json()["rules"]
    assert len(rules) == 2 and rule["id"] not in {x["id"] for x in rules}
    for x in rules:
        assert api.delete(f"{P}/markets/rules/{x['id']}").status_code == 200
    assert api.delete(f"{P}/markets/rules/nope").status_code == 404
    # A higher move threshold quiets SOL.
    api.put(f"{P}/markets/settings", json={"move_alert": 10})
    assert not _ours(mgr.alerts())
    assert api.put(f"{P}/markets/settings", json={"move_alert": 99}).status_code == 422


def test_alerts_only_when_on(api, mgr, markets):
    markets.add("SOL")
    assert not _ours(mgr.alerts())
    turn_on(api)
    assert _ours(mgr.alerts())


# -- the briefing --------------------------------------------------------------


def test_briefing_names_the_biggest_movers(api, rt, markets):
    turn_on(api)
    assert api.get(f"{P}/briefing").json()["text"] == ""
    markets.add("BTC")
    markets.add("SOL")
    text = api.get(f"{P}/briefing").json()["text"]
    assert text == (
        "On your watchlist, Solana is down 6.2 percent at $57.09; "
        "Bitcoin is up 2.5 percent at $45,000.00."
    )


def test_daily_briefing_pops_with_markets_alone(api, mgr, markets):
    turn_on(api)
    markets.add("BTC")
    (daily,) = [a for a in mgr.alerts(only_new=True) if a.get("kind") == "briefing"]
    assert daily["link"] == "/"
    assert "Bitcoin is up" in daily["body"]


# -- Alfred's tools ------------------------------------------------------------


def test_tools_follow_the_switch(api, agent):
    assert not {t.spec.name for t in agent._tools} & MARKETS_TOOLS
    turn_on(api)
    assert MARKETS_TOOLS <= {t.spec.name for t in agent._tools}
    api.put(f"{P}/modules/markets", json={"enabled": False})
    assert not {t.spec.name for t in agent._tools} & MARKETS_TOOLS


def test_tools_by_voice(api, agent):
    turn_on(api)
    r = call(agent, "markets_watchlist_add", symbol="Solana")
    assert r.content == "Added Solana (SOL, crypto) to the watchlist."
    r = call(agent, "markets_set_alert", symbol="BTC", direction="Above", price=50000)
    assert r.content == "I'll alert you when Bitcoin goes above $50,000.00."
    data = json.loads(call(agent, "markets_watchlist").content)
    assert [w["symbol"] for w in data["watchlist"]] == ["SOL", "BTC"]
    assert data["watchlist"][0]["price"] == "$57.09"
    assert data["alerts"] == ["Bitcoin above $50,000.00"]
    research = json.loads(call(agent, "markets_research", symbol="BTC").content)
    assert research["name"] == "Bitcoin"
    assert "news" not in research  # empty parts are left out
    r = call(agent, "markets_watchlist_remove", symbol="sol")
    assert r.content == "Removed Solana from the watchlist."
    r = call(agent, "markets_watchlist_remove", symbol="doge")
    assert "isn't on the watchlist" in r.content
    r = call(agent, "markets_research", symbol="NVDA")
    assert r.success is False and "Finnhub key" in r.content


def test_prompt_note_says_research_only(api, rt):
    assert "watchlist" not in rt.prompt_note()
    turn_on(api)
    note = rt.prompt_note()
    assert "never tell the user to buy, sell or hold" in note
    assert "You cannot trade" in note
    assert "Shopify" not in note


def test_status(api):
    turn_on(api)
    assert api.get(f"{P}/markets/status").json() == {
        "enabled": True,
        "has_stock_key": False,
        "has_history_key": False,
        "move_alert": 5.0,
        "news_alert": "confirmed",
    }


def test_coin_lookups_are_remembered(markets, fake):
    markets.add("SOL")
    markets.remove("SOL")
    markets.add("SOL")
    assert fake.calls.count("/api/v3/search") == 1


def test_long_coin_descriptions_end_on_a_word():
    from openjarvis.modules.markets.service import _clip

    assert _clip("short", 10) == "short"
    assert _clip("one two three four", 12) == "one two…"


def test_coingecko_tries_once_more_when_busy():
    import httpx

    from openjarvis.modules.markets.sources import CoinGecko

    answers = [httpx.Response(429), httpx.Response(200, json={"coins": []})]
    gecko = CoinGecko(transport=httpx.MockTransport(lambda r: answers.pop(0)))
    gecko.RETRY_AFTER = 0.01
    assert gecko.search("x") == []


def test_watchlist_news_alerts_follow_the_chosen_label(api, mgr, markets, monkeypatch):
    turn_on(api)
    markets.modules.update(
        "markets", watchlist=[{"symbol": "AAPL", "kind": "stock", "name": "Apple"}]
    )
    ts = int(NOW.timestamp()) - 3600
    stories = [
        {"id": 1, "headline": "Apple reports results", "source": "Business Wire",
         "url": "https://www.businesswire.com/x", "datetime": ts},
        {"id": 2, "headline": "Apple shares climb", "source": "Reuters",
         "url": "https://www.reuters.com/y", "datetime": ts},
        {"id": 3, "headline": "Could Apple buy a carmaker?", "source": "Reuters",
         "url": "https://www.reuters.com/z", "datetime": ts},
        {"id": 4, "headline": "Apple old news", "source": "Business Wire",
         "url": "https://www.businesswire.com/old", "datetime": ts - 3 * 86400},
    ]
    stub = SimpleNamespace(news=lambda sym, today, days=7: stories, quote=lambda s: {})
    monkeypatch.setattr(markets, "stocks", lambda: stub)
    monkeypatch.setattr(markets, "has_stock_key", lambda: True)
    monkeypatch.setattr(markets, "quotes", lambda: [])

    def news_ids():
        return sorted(a["id"].rsplit(":", 1)[1] for a in _ours(mgr.alerts())
                      if ":markets:news:" in a["id"])

    assert news_ids() == ["1"]  # confirmed only, by default; old news skipped
    (a,) = [x for x in _ours(mgr.alerts()) if ":news:" in x["id"]]
    assert a["category"] == "markets.news" and a["title"] == "Apple: Confirmed news"
    api.put(f"{P}/markets/settings", json={"news_alert": "reported"})
    markets.forget()
    assert news_ids() == ["1", "2"]  # the hedged question never pops up
    assert api.get(f"{P}/markets/status").json()["news_alert"] == "reported"
    api.put(f"{P}/markets/settings", json={"news_alert": "off"})
    assert news_ids() == []
    bad = api.put(f"{P}/markets/settings", json={"news_alert": "all"})
    assert bad.status_code == 422
