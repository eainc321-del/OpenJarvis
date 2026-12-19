"""The Integrations page: honest lights from real calls (to pretend services)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.modules import integrations
from openjarvis.modules.integrations import HEALTH, HealthBook, classify
from openjarvis.modules.markets.service import MarketsService
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.fake_markets import GOOD_KEY
from tests.personal.fake_markets_deep import HISTORY_KEY, FakeDeep
from tests.personal.fake_shopify import FakeShop, client_factory

P = "/v1/personal"


@pytest.fixture(autouse=True)
def clean_health(monkeypatch):
    HEALTH.clear()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.setattr(integrations, "_cloud_keys", lambda: {})
    yield
    HEALTH.clear()


@pytest.fixture
def fake():
    return FakeDeep()


@pytest.fixture
def shop():
    return FakeShop()


@pytest.fixture
def api(tmp_path, fake, shop):
    personal = PersonalStore(tmp_path / "personal.json")

    def factory(ws, keys, modules, approvals):
        return ModuleRuntime(
            keys,
            modules=modules,
            approvals=approvals,
            store=StoreService(modules, keys, client_factory=client_factory(shop)),
            markets=MarketsService(
                modules,
                keys,
                crypto_factory=fake.crypto_factory(),
                stocks_factory=fake.stocks_factory(),
                history_factory=fake.history_factory(),
                edgar_factory=fake.edgar_factory(),
            ),
            workspace=ws,
        )

    mgr = WorkspaceManager(
        tmp_path, personal, runtime_factory=factory, use_system_keyring=False
    )
    app = FastAPI()
    app.state.personal_store = personal
    app.state.workspaces = mgr
    app.state.agent = SimpleNamespace(_tools=[], _executor=ToolExecutor([]))
    app.include_router(router)
    return TestClient(app)


def items(api):
    r = api.get(f"{P}/integrations")
    assert r.status_code == 200, r.text
    return {i["id"]: i for i in r.json()["items"]}


def test_classify():
    assert classify("CoinGecko says too many requests; try again") == "limited"
    assert classify("Finnhub didn't accept the key.") == "auth_required"
    assert classify("Shopify refused the key. Check that") == "auth_required"
    assert classify("Couldn't reach Shopify (boom).") == "disconnected"
    assert classify("Shopify answered with an error (500).") == "error"


def test_health_book_keeps_last_ok():
    t = [100.0]
    book = HealthBook(clock=lambda: t[0])
    book.ok("x")
    t[0] = 200.0
    book.failed("x", "Couldn't reach X.")
    h = book.get("x")
    assert (h.status, h.last_ok, h.at, h.calls, h.failures) == (
        "disconnected",
        100.0,
        200.0,
        2,
        1,
    )


def test_fresh_personal_workspace_is_honest(api):
    got = items(api)
    assert got["coingecko"]["status"] == "disconnected"  # Markets module off
    assert got["shopify"]["status"] == "disconnected"
    assert got["shopify"]["other_workspace"]
    assert got["anthropic"]["status"] == "config_required"
    assert got["elevenlabs"]["status"] == "config_required"
    assert got["librelinkup"]["status"] == "disconnected"  # Health module off
    assert got["librelinkup"]["message"] == "The Health module is off."
    assert got["email"]["status"] == "disconnected"  # Email module off
    assert got["email"]["message"] == "The Email module is off."
    assert got["whatsapp_export"]["status"] == "disconnected"  # module off
    assert got["youtube"]["status"] == "planned"
    assert "phase F" in got["youtube"]["message"]
    assert got["whatsapp_business"]["message"] == "Planned for later. Not built yet."
    assert got["twelvedata"]["status"] == "disconnected"  # Markets module off
    # Nothing is green before a real call worked.
    assert not [i for i in got.values() if i["status"] == "connected"]
    assert "while ALFRED runs" in api.get(f"{P}/integrations").json()["monitoring"]


def test_markets_lights_follow_real_calls(api, fake):
    api.put(f"{P}/modules/markets", json={"enabled": True})
    got = items(api)
    assert got["coingecko"]["status"] == "configured"
    assert got["finnhub"]["status"] == "config_required"

    r = api.post(f"{P}/integrations/coingecko/check")
    assert r.json()["status"] == "connected"
    assert r.json()["last_ok"]

    fake.crypto_down = True
    r = api.post(f"{P}/integrations/coingecko/check")
    assert r.json()["status"] == "limited"
    assert "too many requests" in r.json()["message"]


def test_finnhub_key_turns_green(api):
    api.put(f"{P}/modules/markets", json={"enabled": True})
    r = api.put(f"{P}/markets/key", json={"key": GOOD_KEY})
    assert r.status_code == 200, r.text
    # Saving the key made a real (pretend) call, so the light is green.
    assert items(api)["finnhub"]["status"] == "connected"
    assert api.post(f"{P}/integrations/finnhub/check").json()["status"] == "connected"


def test_shopify_light_in_business_workspace(api, shop):
    ws = api.post(f"{P}/workspaces", json={"name": "Shop"}).json()["created"]["id"]
    api.put(f"{P}/workspaces-active", json={"id": ws})
    api.put(f"{P}/modules/store", json={"enabled": True})
    assert items(api)["shopify"]["status"] == "config_required"
    r = api.post(
        f"{P}/store/connect",
        json={
            "shop": "alfred-demo",
            "client_id": "demo-client-id",
            "client_secret": "demo-client-secret",
        },
    )
    assert r.status_code == 200, r.text
    got = items(api)["shopify"]
    assert got["status"] == "connected"
    assert got["account"] == "alfred-demo.myshopify.com"
    # Markets is a Personal thing.
    assert items(api)["coingecko"]["other_workspace"]


def test_check_unknown_and_planned(api):
    assert api.post(f"{P}/integrations/nope/check").status_code == 404
    r = api.post(f"{P}/integrations/youtube/check")
    assert r.json()["status"] == "planned"


def test_keys_never_in_listing(api):
    api.put(f"{P}/modules/markets", json={"enabled": True})
    api.put(f"{P}/markets/key", json={"key": GOOD_KEY})
    assert GOOD_KEY not in api.get(f"{P}/integrations").text


def test_history_and_filings_lights(api):
    api.put(f"{P}/modules/markets", json={"enabled": True})
    got = items(api)
    assert got["twelvedata"]["status"] == "config_required"
    assert got["sec_edgar"]["status"] == "config_required"
    assert "contact email" in got["sec_edgar"]["message"]
    api.put(f"{P}/markets/history-key", json={"key": HISTORY_KEY})
    api.put(f"{P}/markets/research-settings", json={"sec_contact": "owner@example.com"})
    assert (
        api.post(f"{P}/integrations/twelvedata/check").json()["status"] == "connected"
    )
    assert api.post(f"{P}/integrations/sec_edgar/check").json()["status"] == "connected"
    assert HISTORY_KEY not in api.get(f"{P}/integrations").text


def test_twelve_data_refusal_inside_an_ok_answer_is_not_green(api, fake):
    import httpx

    from openjarvis.modules.markets.sources import MarketDataError, TwelveData

    bad = TwelveData("wrong-" + "key", transport=httpx.MockTransport(fake.handler))
    with pytest.raises(MarketDataError, match="didn't accept"):
        bad.series("AAPL", 2)
    assert HEALTH.get("twelve data").status == "auth_required"
