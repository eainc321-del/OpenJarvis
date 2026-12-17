"""Phase D: more than one store, net profit with honest gaps, comparison, ideas."""

from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.core.types import ToolCall
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.fake_shopify import FakeShop, shops_factory

P = "/v1/personal"
SECOND = "second-shop.myshopify.com"


@pytest.fixture
def shops():
    first = FakeShop()
    return first, FakeShop(now=first.now, domain=SECOND, name="Second Shop")


@pytest.fixture
def mgr(tmp_path, shops):
    def factory(ws, keys, modules, approvals):
        store = StoreService(modules, keys, client_factory=shops_factory(*shops))
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, store=store, workspace=ws
        )

    m = WorkspaceManager(
        tmp_path,
        PersonalStore(tmp_path / "personal.json"),
        runtime_factory=factory,
        use_system_keyring=False,
    )
    m.set_active(m.create("Demo shop").id)
    return m


@pytest.fixture
def agent():
    return SimpleNamespace(_tools=[], _executor=ToolExecutor([]))


@pytest.fixture
def api(mgr, agent):
    app = FastAPI()
    app.state.personal_store = mgr.personal_store
    app.state.workspaces = mgr
    app.state.agent = agent
    app.include_router(router)
    r = TestClient(app)
    body = {"client_id": "demo-client-id", "client_secret": "demo-client-secret"}
    assert (
        r.post(f"{P}/store/connect", json={"shop": "alfred-demo", **body}).status_code
        == 200
    )
    return r


def add_second(api):
    r = api.post(
        f"{P}/store/stores",
        json={
            "shop": "second-shop",
            "client_id": "demo-client-id",
            "client_secret": "demo-client-secret",
        },
    )
    assert r.status_code == 200, r.text
    return r.json()["stores"]


def week_dates(mgr):
    today = mgr.runtime().store.now().date()
    return (today - timedelta(days=6)).isoformat(), today.isoformat()


def test_net_profit_with_each_part_and_honest_gaps(api, mgr):
    r = api.get(f"{P}/store/profit", params={"period": "week"})
    assert r.status_code == 200, r.text
    p = r.json()
    # Items 283.90; refunds 39.99; cost of items with a cost set 61.35;
    # fees 2.9% + $0.30 on five orders = 9.73.
    assert (p["orders"], p["item_sales"], p["refunds"]) == (5, 283.9, 39.99)
    assert (p["cost_of_items"], p["fees"], p["ad_spend"]) == (61.35, 9.73, 0.0)
    assert p["net_profit"] == round(283.9 - 39.99 - 61.35 - 9.73, 2)
    assert p["incomplete"] == [
        "No cost per item on 19% of sales, so their cost isn't taken off.",
        "No ad spend entered for these days.",
    ]
    start, end = week_dates(mgr)
    r = api.post(
        f"{P}/store/ad-spend",
        json={"platform": "meta", "start": start, "end": end, "amount": 70},
    )
    assert r.status_code == 200, r.text
    p = api.get(f"{P}/store/profit").json()
    assert p["ad_spend"] == 70.0
    assert p["net_profit"] == 102.83
    assert len(p["incomplete"]) == 1  # only the missing cost is left


def test_ad_spend_is_spread_over_its_days(api, mgr):
    start, end = week_dates(mgr)
    # 14 days, $140: half of it falls in this week.
    first = (mgr.runtime().store.now().date() - timedelta(days=13)).isoformat()
    api.post(
        f"{P}/store/ad-spend",
        json={"platform": "tiktok", "start": first, "end": end, "amount": 140},
    )
    assert api.get(f"{P}/store/profit").json()["ad_spend"] == 70.0
    bad = api.post(
        f"{P}/store/ad-spend",
        json={"platform": "myspace", "start": start, "amount": 5},
    )
    assert bad.status_code == 422


def test_two_stores_compared_with_week_over_week(api, mgr, shops):
    stores = add_second(api)
    assert [s["shop"] for s in stores] == ["alfred-demo.myshopify.com", SECOND]
    assert all(s["connected"] for s in stores)
    assert (
        api.post(
            f"{P}/store/stores",
            json={"shop": "second-shop", "access_token": shops[1].token},
        ).status_code
        == 422
    )  # already here
    data = api.get(f"{P}/store/compare", params={"period": "week"}).json()
    first, second = data["stores"]
    assert (first["store"], second["store"]) == ("Alfred Demo Store", "Second Shop")
    assert first["item_sales"] == second["item_sales"] == 283.9
    # Last week only had order 1006 (2 x $19.99).
    assert first["previous"]["item_sales"] == 39.98
    assert first["sales_change_pct"] == round(100 * (283.9 - 39.98) / 39.98, 1)
    assert data["total"]["item_sales"] == 567.8 and data["total"]["orders"] == 10
    assert data["total"]["incomplete"] is True
    # Each store's own figures and keys stay apart.
    key = stores[1]["key"]
    keys = mgr.runtime().secrets
    assert keys.get_secret(f"shopify_client_id:{key}") == "demo-client-id"
    shops[1].orders = shops[1].orders[:1]
    mgr.runtime().store_by_key(key).forget()
    p2 = api.get(f"{P}/store/profit", params={"store": key}).json()
    assert p2["orders"] == 1 and p2["store"] == "Second Shop"
    assert api.get(f"{P}/store/profit").json()["orders"] == 5


def test_removing_a_store_takes_its_keys_and_ad_spend(api, mgr):
    key = add_second(api)[1]["key"]
    start, end = week_dates(mgr)
    api.post(
        f"{P}/store/ad-spend",
        json={
            "store": key,
            "platform": "meta",
            "start": start,
            "end": end,
            "amount": 9,
        },
    )
    r = api.delete(f"{P}/store/stores/{key}")
    assert [s["key"] for s in r.json()["stores"]] == [""]
    assert mgr.runtime().secrets.get_secret(f"shopify_client_id:{key}") == ""
    assert api.get(f"{P}/store/ad-spend").json()["entries"] == []
    assert api.delete(f"{P}/store/stores/").status_code in (404, 405)


def test_opportunities_have_their_numbers(api):
    o = api.get(f"{P}/store/opportunities").json()
    rising = {r["product"]: r for r in o["rising"]}
    assert rising["Galaxy Star Projector"]["last_14_days"] == 4
    assert (
        rising["Magnetic Phone Mount"]["why"]
        == "3 sold in the last 14 days, 0 in the 14 before."
    )
    assert o["falling"] == [] and o["bundles"] == []
    assert o["based_on"] == "6 orders in the last 28 days"


def test_payouts_or_a_plain_reason(api, shops):
    got = api.get(f"{P}/store/payouts").json()
    assert got["available"] and got["payouts"][0]["amount"] == 182.4
    shops[0].payouts_allowed = False
    api.post(f"{P}/store/refresh")
    got = api.get(f"{P}/store/payouts").json()
    assert not got["available"]
    assert "read_shopify_payments_payouts" in got["message"]


def test_profit_tool_for_alfred(api, mgr, agent):
    add_second(api)
    mgr.sync_agent(agent)
    names = {t.tool_id for t in agent._tools}
    assert {"store_profit", "store_opportunities"} <= names
    out = agent._executor.execute(
        ToolCall(id="1", name="store_profit", arguments=json.dumps({"period": "week"}))
    )
    data = json.loads(out.content)
    assert [s["store"] for s in data["stores"]] == ["Alfred Demo Store", "Second Shop"]
    assert data["stores"][0]["incomplete"]
