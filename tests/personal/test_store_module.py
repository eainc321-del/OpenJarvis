"""The Store module, against a pretend Shopify shop (never a real store)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.core.types import ToolCall
from openjarvis.modules.approval_tools import TOOL_NAMES as APPROVAL_TOOLS
from openjarvis.modules.delegate import TOOL_NAMES as DELEGATE_TOOLS
from openjarvis.modules.executive.tools import TOOL_NAMES as EXEC_TOOLS
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.store.shopify import (
    Credentials,
    ShopifyClient,
    ShopifyError,
    normalise_shop,
)
from openjarvis.modules.store.tools import INSIGHT_TOOL_NAMES
from openjarvis.modules.store.tools import TOOL_NAMES as STORE_TOOLS
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.fake_shopify import SHOP, FakeShop, client_factory

P = "/v1/personal"
# The store brings its own tools and the approval ones.
TOOL_NAMES = STORE_TOOLS | APPROVAL_TOOLS | INSIGHT_TOOL_NAMES


@pytest.fixture
def shop():
    return FakeShop()


@pytest.fixture
def personal(tmp_path):
    return PersonalStore(tmp_path / "personal.json")


@pytest.fixture
def mgr(tmp_path, shop, personal):
    """A fresh install with one business workspace, the active one."""

    def factory(ws, keys, modules, approvals):
        store = StoreService(modules, keys, client_factory=client_factory(shop))
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, store=store, workspace=ws
        )

    m = WorkspaceManager(
        tmp_path, personal, runtime_factory=factory, use_system_keyring=False
    )
    m.set_active(m.create("Demo shop").id)
    return m


@pytest.fixture
def rt(mgr):
    return mgr.runtime()


@pytest.fixture
def secrets(rt):
    """The business workspace's own keys."""
    return rt.store.secrets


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


def connect(api, **kw):
    body = {
        "shop": "alfred-demo",
        "client_id": "demo-client-id",
        "client_secret": "demo-client-secret",
    }
    body.update(kw)
    return api.post(f"{P}/store/connect", json=body)


def call(agent, name, **args):
    return agent._executor.execute(
        ToolCall(id="1", name=name, arguments=json.dumps(args))
    )


# -- connector -----------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "alfred-demo",
        "alfred-demo.myshopify.com",
        "https://alfred-demo.myshopify.com/admin",
        "admin.shopify.com/store/alfred-demo",
        " Alfred-Demo ",
    ],
)
def test_shop_address_forms(raw):
    assert normalise_shop(raw) == SHOP


def test_client_credentials_token_is_fetched_once(shop):
    c = ShopifyClient(
        Credentials(SHOP, client_id=shop.client_id, client_secret=shop.client_secret),
        transport=shop.transport(),
    )
    assert c.shop()["name"] == "Alfred Demo Store"
    c.shop()
    assert c._token == shop.token  # exchanged once, reused


def test_wrong_secret_is_a_plain_message(shop):
    c = ShopifyClient(
        Credentials(SHOP, client_id=shop.client_id, client_secret="nope"),
        transport=shop.transport(),
    )
    with pytest.raises(ShopifyError, match="didn't accept"):
        c.shop()


def test_missing_access_is_explained(shop):
    c = ShopifyClient(Credentials(SHOP, access_token=shop.token), shop.transport())
    shop.fail_next = "AlfredOrders"
    with pytest.raises(ShopifyError, match="missing some access"):
        c.orders("status:open")


def test_orders_follow_pages(shop):
    c = ShopifyClient(Credentials(SHOP, access_token=shop.token), shop.transport())
    assert len(c.orders("", limit=250)) == len(shop.orders)
    assert len(c.orders("", limit=2)) == 2


# -- connecting through the API -----------------------------------------------


def test_connect_saves_secrets_privately_and_turns_store_on(api, secrets, agent):
    assert api.get(f"{P}/store/status").json()["connected"] is False
    r = connect(api)
    assert r.status_code == 200, r.text
    status = r.json()
    assert status["connected"] and status["enabled"]
    assert status["shop"] == SHOP and status["shop_name"] == "Alfred Demo Store"
    assert status["method"] == "app"
    assert "demo-client-secret" not in json.dumps(status)
    assert secrets.get_secret("shopify_client_secret") == "demo-client-secret"
    # Alfred now has the store tools.
    assert {t.tool_id for t in agent._tools} - EXEC_TOOLS - DELEGATE_TOOLS == TOOL_NAMES
    assert TOOL_NAMES <= set(agent._executor._tools)


def test_bad_details_are_not_saved(api, secrets):
    r = connect(api, client_secret="wrong")
    assert r.status_code == 502
    assert "didn't accept" in r.json()["detail"]
    assert secrets.get_secret("shopify_client_secret") == ""
    assert api.get(f"{P}/store/status").json()["connected"] is False


def test_legacy_token_works(api, shop):
    r = connect(api, client_id="", client_secret="", access_token=shop.token)
    assert r.status_code == 200 and r.json()["method"] == "token"


def test_switching_off_takes_tools_away_and_back(api, agent):
    connect(api)
    api.put(f"{P}/modules/store", json={"enabled": False})
    assert {t.tool_id for t in agent._tools} == EXEC_TOOLS
    assert not (TOOL_NAMES & set(agent._executor._tools))
    mods = {m["id"]: m for m in api.get(f"{P}/modules").json()["modules"]}
    assert mods["store"]["enabled"] is False and mods["store"]["connected"] is True
    api.put(f"{P}/modules/store", json={"enabled": True})
    assert {t.tool_id for t in agent._tools} - EXEC_TOOLS - DELEGATE_TOOLS == TOOL_NAMES


def test_coming_soon_modules_cannot_be_switched_on(api):
    r = api.put(f"{P}/modules/research", json={"enabled": True})
    assert r.status_code == 409
    assert api.put(f"{P}/modules/nope", json={"enabled": True}).status_code == 404


def test_disconnect_forgets_keys(api, secrets, agent):
    connect(api)
    status = api.post(f"{P}/store/disconnect").json()
    assert status["connected"] is False
    assert secrets.get_secret("shopify_client_secret") == ""
    assert {t.tool_id for t in agent._tools} == EXEC_TOOLS
    assert api.get(f"{P}/store/overview").status_code == 409


def test_existing_tools_are_kept(rt, agent):
    other = SimpleNamespace(tool_id="calculator")
    agent._tools.append(other)
    rt.modules.update("store", enabled=True)
    rt.store.connect(
        "alfred-demo", client_id="demo-client-id", client_secret="demo-client-secret"
    )
    rt.sync_agent(agent)
    rt.sync_agent(agent)  # twice: no duplicates
    assert agent._tools[0] is other
    assert len(agent._tools) == 1 + len(TOOL_NAMES)


# -- figures -------------------------------------------------------------------


def test_overview_figures(api):
    connect(api)
    data = api.get(f"{P}/store/overview?period=week").json()
    week = data["week"]
    # 1001 (3 days), 1002, 1003 (refunded), 1004, 1005; 1006 is 10 days old.
    assert week["orders"] == 5
    assert week["refunded"] == 39.99
    assert week["best_sellers"][0]["title"] == "Galaxy Star Projector"
    assert week["gross_profit"] is not None and 0 < week["profit_coverage"] < 1
    ship = data["to_ship"]
    assert [o["name"] for o in ship] == ["#1001", "#1004", "#1005"]
    assert ship[0]["late"] is True and ship[1]["late"] is False
    assert [r["name"] for r in data["returns"]] == ["#1006"]
    assert {p["name"] for p in data["low_stock"]} == {
        "Posture Corrector",
        "Pet Hair Remover Roller",
    }
    assert data["selected"] == week
    month = api.get(f"{P}/store/overview?period=month").json()["selected"]
    assert month["orders"] == 6
    assert api.get(f"{P}/store/overview?period=decade").status_code == 422


def test_products_have_margins(api):
    connect(api)
    items = api.get(f"{P}/store/products?search=projector").json()["products"]
    assert len(items) == 1
    p = items[0]
    assert p["price"] == 39.99 and p["cost"] == 11.2
    assert p["margin"] == 28.79 and p["margin_pct"] == 72.0
    mount = api.get(f"{P}/store/products?search=mount").json()["products"][0]
    assert mount["cost"] is None and mount["margin"] is None


def test_low_stock_threshold_setting(api):
    connect(api)
    api.put(f"{P}/store/settings", json={"low_stock_threshold": 50})
    low = api.get(f"{P}/store/overview").json()["low_stock"]
    assert "Galaxy Star Projector" in {p["name"] for p in low}


def test_briefing_is_spoken_sentences(api):
    assert api.get(f"{P}/briefing").json()["text"] == ""
    connect(api)
    text = api.get(f"{P}/briefing").json()["text"]
    assert "3 orders need shipping, 1 of them more than 2 days old" in text
    assert "1 customer asked to return something." in text
    assert "Running low on" in text


def test_alerts_pop_once(api):
    connect(api)
    first = api.get(f"{P}/alerts?only_new=true").json()["alerts"]
    ids = {a["id"] for a in first}
    assert any(i.endswith(":store:late:gid://shopify/Order/1001") for i in ids)
    assert any(i.endswith(":store:return:gid://shopify/Order/1006") for i in ids)
    assert api.get(f"{P}/alerts?only_new=true").json()["alerts"] == []
    store_alerts = [a for a in first if a.get("kind") != "briefing"]
    assert len(api.get(f"{P}/alerts").json()["alerts"]) == len(store_alerts)


# -- Alfred's tools and the approvals inbox -----------------------------------


def test_reading_tools(api, agent):
    connect(api)
    out = json.loads(call(agent, "store_overview", period="today").content)
    assert out["store"] == "Alfred Demo Store"
    assert out["orders_to_ship"] == 3 and out["late_orders"] == 1
    assert out["revenue"].startswith("$")
    order = json.loads(call(agent, "store_find_order", order="#1002").content)
    assert order["order"] == "#1002" and order["shipping"] == "FULFILLED"
    assert "No order" in call(agent, "store_find_order", order="9999").content
    low = json.loads(call(agent, "store_low_stock").content)
    assert len(low["items"]) == 2
    prods = json.loads(call(agent, "store_products", search="roller").content)
    assert prods["products"][0]["stock"] == 0


def test_tools_say_when_store_is_not_connected(rt):
    from openjarvis.modules.store.tools import StoreOverview

    r = StoreOverview(rt.store, rt.approvals).execute(period="today")
    assert not r.success and "not connected" in r.content


def test_price_change_waits_for_approval(api, agent, shop):
    connect(api)
    msg = call(agent, "store_propose_price_change", product="posture", new_price=29.99)
    assert "Waiting for approval" in msg.content
    assert shop.mutations == []  # nothing changed yet
    items = api.get(f"{P}/approvals?status=pending").json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["title"] == "Change price of Posture Corrector"
    assert "$24.99 → $29.99" in item["details"] and "margin 80%" in item["details"]
    done = api.post(f"{P}/approvals/{item['id']}/approve").json()
    assert done["status"] == "done" and "$29.99" in done["result"]
    assert shop.mutations[0][0] == "set_price"
    assert shop.product(2)["variants"]["nodes"][0]["price"] == "29.99"
    # Can't approve twice.
    assert api.post(f"{P}/approvals/{item['id']}/approve").status_code == 409


def test_below_cost_is_flagged_and_ambiguous_names_asked(api, agent):
    connect(api)
    call(agent, "store_propose_price_change", product="projector", new_price=9)
    item = api.get(f"{P}/approvals").json()["items"][0]
    assert "below cost" in item["details"]
    many = call(agent, "store_propose_price_change", product="r", new_price=5)
    assert "several products" in many.content
    assert call(agent, "store_propose_price_change", product="x", new_price=-1)


def test_rejected_discount_never_runs(api, agent, shop):
    connect(api)
    msg = call(agent, "store_propose_discount", code="spring 15!", percent=15, days=7)
    assert "SPRING15" in msg.content
    item = api.get(f"{P}/approvals").json()["items"][0]
    assert "15% off everything, for 7 days" == item["details"]
    assert api.post(f"{P}/approvals/{item['id']}/reject").json()["status"] == "rejected"
    assert shop.mutations == []
    too_big = call(agent, "store_propose_discount", code="ALL", percent=95)
    assert "between 1 and 90" in too_big.content


def test_approved_discount_runs(api, agent, shop):
    connect(api)
    call(agent, "store_propose_discount", code="VIP10", percent=10, usage_limit=50)
    item = api.get(f"{P}/approvals").json()["items"][0]
    done = api.post(f"{P}/approvals/{item['id']}/approve").json()
    assert done["status"] == "done"
    kind, v = shop.mutations[0]
    d = v["discount"]
    assert kind == "discount" and d["code"] == "VIP10"
    assert d["customerGets"]["value"]["percentage"] == 0.1 and d["usageLimit"] == 50


def test_mark_shipped(api, agent, shop):
    connect(api)
    msg = call(
        agent,
        "store_propose_mark_shipped",
        order="1001",
        tracking_number="YT123",
        carrier="YunExpress",
    )
    assert "Mark order #1001 as shipped" in msg.content
    already = call(agent, "store_propose_mark_shipped", order="1002")
    assert "already shipped" in already.content
    item = api.get(f"{P}/approvals").json()["items"][0]
    done = api.post(f"{P}/approvals/{item['id']}/approve").json()
    assert done["status"] == "done", done
    info = shop.mutations[0][1]["fulfillment"]
    assert info["trackingInfo"] == {"number": "YT123", "company": "YunExpress"}
    assert info["notifyCustomer"] is True
    names = [o["name"] for o in api.get(f"{P}/store/overview").json()["to_ship"]]
    assert "#1001" not in names


def test_failed_action_is_recorded(api, agent, shop):
    connect(api)
    call(agent, "store_propose_mark_shipped", order="1004")
    item = api.get(f"{P}/approvals").json()["items"][0]
    shop.orders[3]["displayFulfillmentStatus"] = "FULFILLED"  # shipped meanwhile
    done = api.post(f"{P}/approvals/{item['id']}/approve").json()
    assert done["status"] == "failed" and "nothing left to ship" in done["result"]


def test_same_proposal_twice_is_one_item(api, agent):
    connect(api)
    for _ in range(2):
        call(agent, "store_propose_discount", code="X5", percent=5)
    assert api.get(f"{P}/approvals").json()["pending"] == 1
    alerts = api.get(f"{P}/alerts").json()["alerts"]
    assert alerts[0]["title"] == "1 waiting for your approval"


def test_old_proposals_expire(rt, monkeypatch):
    from openjarvis.modules import approvals as mod

    rt.approvals.propose("store", "store.discount", "t", "d", {"code": "A"})
    monkeypatch.setattr(mod, "EXPIRE_AFTER", -1)
    assert rt.approvals.list()[0]["status"] == "expired"
    assert rt.approvals.pending_count() == 0


def test_system_prompt_mentions_store_only_when_on(api):
    assert "store_ tools" not in api.get(f"{P}/system-prompt").json()["prompt"]
    connect(api)
    prompt = api.get(f"{P}/system-prompt?voice=true").json()["prompt"]
    assert "Alfred Demo Store" in prompt and "Approvals inbox" in prompt


# -- stock changes ---------------------------------------------------------------


def test_stock_change_waits_then_runs_once(api, agent, shop):
    connect(api)
    msg = call(agent, "store_propose_stock_change", product="roller", quantity=40)
    assert "0 → 40 available" in msg.content
    assert not [m for m in shop.mutations if m[0] == "set_stock"]
    item = api.get(f"{P}/approvals").json()["items"][0]
    done = api.post(f"{P}/approvals/{item['id']}/approve").json()
    assert done["status"] == "done" and "40 available" in done["result"]
    q = shop.mutations[-1][1]["input"]["quantities"][0]
    assert q["quantity"] == 40 and q["changeFromQuantity"] == 0
    assert "@idempotent(key:" in shop.queries[-1]
    assert shop.product(3)["variants"]["nodes"][0]["inventoryQuantity"] == 40


def test_stock_changed_meanwhile_is_refused(api, agent, shop):
    connect(api)
    call(agent, "store_propose_stock_change", product="posture", quantity=10)
    shop.product(2)["variants"]["nodes"][0]["inventoryQuantity"] = 2  # a sale
    item = api.get(f"{P}/approvals").json()["items"][0]
    done = api.post(f"{P}/approvals/{item['id']}/approve").json()
    assert done["status"] == "failed" and "Ask Alfred again" in done["result"]


def test_stock_with_two_locations_asks_which(api, agent, shop):
    connect(api)
    shop.product(1)["variants"]["nodes"][0]["_warehouse"] = 7
    msg = call(agent, "store_propose_stock_change", product="projector", quantity=9)
    assert "several places: Home, Warehouse" in msg.content
    ok = call(
        agent,
        "store_propose_stock_change",
        product="projector",
        quantity=9,
        location="warehouse",
    )
    assert "7 → 9 available at Warehouse" in ok.content
    assert (
        "can't be below zero"
        in call(
            agent, "store_propose_stock_change", product="projector", quantity=-1
        ).content
    )


# -- approving by voice ----------------------------------------------------------


def run_turn(agent, said):
    """What the server does: the agent's run sees the owner's words first."""
    agent.run(said)


@pytest.fixture
def talking_agent():
    seen = []
    a = SimpleNamespace(_tools=[], _executor=ToolExecutor([]))
    a.run = lambda text, *a_, **k: seen.append(text)
    a.seen = seen
    return a


@pytest.fixture
def vapi(mgr, personal, talking_agent):
    app = FastAPI()
    app.state.personal_store = personal
    app.state.workspaces = mgr
    app.state.agent = talking_agent
    app.include_router(router)
    return TestClient(app)


def test_voice_approval_needs_the_owners_words(vapi, talking_agent, shop):
    a = talking_agent
    connect(vapi)
    call(a, "store_propose_discount", code="VIP10", percent=10)
    listed = call(a, "approvals_list").content
    assert listed.startswith("1. Create discount code VIP10")
    # The model deciding by itself is refused.
    run_turn(a, "How's the store doing?")
    no = call(a, "approvals_decide", item="1", decision="approve")
    assert not no.success and "not just told you" in no.content
    run_turn(a, "Don't approve that yet")
    assert not call(a, "approvals_decide", item="1", decision="approve").success
    assert shop.mutations == []
    # The owner says yes.
    run_turn(a, "Yes, approve the VIP discount")
    yes = call(a, "approvals_decide", item="vip10", decision="approve")
    assert yes.success and "Discount code VIP10 is live" in yes.content
    assert shop.mutations[0][0] == "discount"
    assert a.seen[-1] == "Yes, approve the VIP discount"  # still runs the real agent


def test_voice_reject_and_ambiguity(vapi, talking_agent, shop):
    a = talking_agent
    connect(vapi)
    call(a, "store_propose_discount", code="A5", percent=5)
    call(a, "store_propose_discount", code="B7", percent=7)
    run_turn(a, "No, reject it")
    which = call(a, "approvals_decide", item="it", decision="reject")
    assert not which.success and "which one" in which.content
    gone = call(a, "approvals_decide", item="B7", decision="reject")
    assert gone.success and "Rejected" in gone.content
    assert vapi.get(f"{P}/approvals").json()["pending"] == 1
    assert shop.mutations == []


def test_old_words_do_not_count(rt, monkeypatch):
    from openjarvis.modules import approval_tools as at

    h = at.Heard()
    h.note("yes approve it")
    assert h.says(True) and not h.says(False)
    monkeypatch.setattr(at, "FRESH_FOR", -1)
    assert not h.says(True)


def test_agent_is_wrapped_once(vapi, talking_agent, rt):
    connect(vapi)
    first = talking_agent.run
    rt.sync_agent(talking_agent)
    assert talking_agent.run is first
    talking_agent.run("hello")
    assert talking_agent.seen == ["hello"]  # noted once, passed through once


# -- the daily briefing pop-up ---------------------------------------------------


def test_daily_briefing_pops_once_after_its_time(api, mgr):
    from datetime import datetime

    now = {"t": datetime(2026, 12, 18, 7, 59)}
    mgr.clock = lambda: now["t"]
    connect(api)
    assert api.get(f"{P}/briefing/schedule").json() == {"time": "08:00"}

    def daily():
        alerts = api.get(f"{P}/alerts?only_new=true").json()["alerts"]
        return [a for a in alerts if a.get("kind") == "briefing"]

    assert daily() == []  # too early
    now["t"] = datetime(2026, 12, 18, 10, 30)  # PC switched on late
    got = daily()
    assert len(got) == 1 and "need shipping" in got[0]["body"]
    assert daily() == []  # once a day
    now["t"] = datetime(2026, 12, 19, 8, 0)
    assert len(daily()) == 1


def test_briefing_time_setting(api, mgr):
    from datetime import datetime

    mgr.clock = lambda: datetime(2026, 12, 18, 23, 0)
    connect(api)
    assert api.put(f"{P}/briefing/schedule", json={"time": "25:00"}).status_code == 422
    assert api.put(f"{P}/briefing/schedule", json={"time": ""}).json()["time"] == ""
    alerts = api.get(f"{P}/alerts?only_new=true").json()["alerts"]
    assert not [a for a in alerts if a["id"].startswith("briefing:2026")]
    assert api.put(f"{P}/briefing/schedule", json={"time": "07:30"}).json() == {
        "time": "07:30"
    }


def test_order_spike_alert(api, shop, rt, monkeypatch):
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 12, 17, 15, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(StoreService, "now", lambda self: now)
    shop.orders.clear()
    # Over the last 14 days: one order a day before 15:00, one in the evening.
    for d in range(1, 15):
        day = now - timedelta(days=d)
        shop._order(2000 + d, day.replace(hour=10), [(4, 1)], shipped=True)
        shop._order(3000 + d, day.replace(hour=20), [(4, 1)], shipped=True)
    for i in range(4):
        shop._order(4000 + i, now - timedelta(hours=i + 1), [(4, 1)], shipped=True)
    connect(api)
    assert rt.store.order_spike() is None  # 4 so far today: under the minimum of 5
    shop._order(4010, now - timedelta(minutes=5), [(4, 1)], shipped=True)
    rt.store._cache.clear()
    assert rt.store.order_spike() == {"today": 5, "usual": 1.0, "days": 14}
    (a,) = [x for x in rt.store.alerts() if x["id"].startswith("store:spike:")]
    assert a["title"] == "Orders are up today: 5 so far"
    assert a["body"] == "Usually about 1 by this time (average of the last 14 days)."
    assert a["category"] == "store.spike"
