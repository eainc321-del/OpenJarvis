"""Workspaces in one install: isolation, upgrade, approvals across workspaces."""

from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.core.types import ToolCall
from openjarvis.modules.approvals import ApprovalError, ApprovalQueue, Editable
from openjarvis.modules.markets.tools import TOOL_NAMES as MARKETS_TOOLS
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.store.tools import TOOL_NAMES as STORE_TOOLS
from openjarvis.modules.workspaces import PERSONAL, WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.fake_shopify import FakeShop, client_factory

P = "/v1/personal"


@pytest.fixture
def shops():
    """One pretend Shopify shop per workspace."""
    return {}


@pytest.fixture
def personal(tmp_path):
    return PersonalStore(tmp_path / "personal.json")


def _factory(shops):
    def factory(ws, keys, modules, approvals):
        shop = shops.setdefault(ws.id, FakeShop())
        store = StoreService(modules, keys, client_factory=client_factory(shop))
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, store=store, workspace=ws
        )

    return factory


@pytest.fixture
def mgr(tmp_path, personal, shops):
    return WorkspaceManager(
        tmp_path, personal, runtime_factory=_factory(shops), use_system_keyring=False
    )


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


def tool_names(agent):
    return {t.tool_id for t in agent._tools}


def connect(api):
    r = api.post(
        f"{P}/store/connect",
        json={
            "shop": "alfred-demo",
            "client_id": "demo-client-id",
            "client_secret": "demo-client-secret",
        },
    )
    assert r.status_code == 200, r.text


def switch(api, ws_id):
    r = api.put(f"{P}/workspaces-active", json={"id": ws_id})
    assert r.status_code == 200, r.text


def new_business(api, name="Dropshipping"):
    r = api.post(f"{P}/workspaces", json={"name": name})
    assert r.status_code == 200, r.text
    return r.json()["created"]["id"]


# -- the list -----------------------------------------------------------------


def test_fresh_install_has_personal_only(api):
    data = api.get(f"{P}/workspaces").json()
    assert data["active"] == PERSONAL
    (ws,) = data["workspaces"]
    assert ws["name"] == "Personal" and ws["private"] and ws["kind"] == "personal"


def test_create_rename_delete(api, mgr, tmp_path):
    biz = new_business(api)
    assert (tmp_path / "workspaces" / biz).is_dir()
    assert api.post(f"{P}/workspaces", json={"name": "dropshipping"}).status_code == 422
    r = api.put(f"{P}/workspaces/{biz}", json={"name": "Store one"})
    assert [w["name"] for w in r.json()["workspaces"]] == ["Personal", "Store one"]
    assert api.delete(f"{P}/workspaces/{PERSONAL}").status_code == 409
    switch(api, biz)
    connect(api)
    keys = mgr.runtime(biz).store.secrets
    assert keys.get_secret("shopify_client_secret") == "demo-client-secret"
    r = api.delete(f"{P}/workspaces/{biz}")
    assert r.json()["active"] == PERSONAL
    assert not (tmp_path / "workspaces" / biz).exists()
    assert api.delete(f"{P}/workspaces/{biz}").status_code == 404
    with pytest.raises(ValueError):
        mgr.create("Second personal", kind="personal")


# -- isolation ----------------------------------------------------------------


def test_modules_belong_to_one_kind_of_workspace(api):
    ids = [m["id"] for m in api.get(f"{P}/modules").json()["modules"]]
    assert "markets" in ids and "store" not in ids
    r = api.put(f"{P}/modules/store", json={"enabled": True})
    assert r.status_code == 409 and "business workspace" in r.json()["detail"]
    switch(api, new_business(api))
    ids = [m["id"] for m in api.get(f"{P}/modules").json()["modules"]]
    assert "store" in ids and "markets" not in ids
    r = api.put(f"{P}/modules/markets", json={"enabled": True})
    assert r.status_code == 409 and "Personal workspace" in r.json()["detail"]


def test_alfreds_tools_follow_the_active_workspace(api, agent):
    assert api.put(f"{P}/modules/markets", json={"enabled": True}).status_code == 200
    assert MARKETS_TOOLS <= tool_names(agent)
    biz = new_business(api)
    switch(api, biz)
    connect(api)
    # In the business workspace: store tools, and no personal (markets) ones.
    assert STORE_TOOLS <= tool_names(agent)
    assert not MARKETS_TOOLS & tool_names(agent)
    assert not MARKETS_TOOLS & set(agent._executor._tools)
    switch(api, PERSONAL)
    assert MARKETS_TOOLS <= tool_names(agent)
    assert not STORE_TOOLS & tool_names(agent)


def test_keys_stay_in_their_workspace(api, mgr, personal, tmp_path):
    a, b = new_business(api, "Shop A"), new_business(api, "Shop B")
    switch(api, a)
    connect(api)
    assert mgr.runtime(a).store.connected()
    assert not mgr.runtime(b).store.connected()
    assert personal.get_secret("shopify_client_secret") == ""
    assert mgr.runtime(b).store.secrets.get_secret("shopify_client_secret") == ""
    other = tmp_path / "workspaces" / b / "secrets.json"
    assert not other.exists() or "demo-client" not in other.read_text("utf-8")


def test_prompt_says_which_workspace(api):
    prompt = api.get(f"{P}/system-prompt").json()["prompt"]
    assert "Personal workspace" in prompt
    switch(api, new_business(api, "Containers"))
    prompt = api.get(f"{P}/system-prompt").json()["prompt"]
    assert "'Containers' business workspace" in prompt


# -- approvals across workspaces ----------------------------------------------


def _propose_price(agent, price):
    r = agent._executor.execute(
        ToolCall(
            id="1",
            name="store_propose_price_change",
            arguments=json.dumps({"product": "posture", "new_price": price}),
        )
    )
    assert "Waiting for approval" in r.content, r.content


def test_approvals_gathered_and_run_on_the_right_shop(api, agent, shops):
    a, b = new_business(api, "Shop A"), new_business(api, "Shop B")
    for ws in (a, b):
        switch(api, ws)
        connect(api)
    switch(api, a)
    _propose_price(agent, 31)
    switch(api, b)
    _propose_price(agent, 32)
    data = api.get(f"{P}/approvals").json()
    assert data["pending"] == 2
    by_ws = {i["workspace_name"]: i for i in data["items"]}
    assert set(by_ws) == {"Shop A", "Shop B"}
    item = by_ws["Shop A"]
    assert item["reversible"] is True and "Set it back to" in item["undo"]
    assert item["risks"] and item["outcome"] and item["cost"]
    r = api.post(f"{P}/approvals/{item['id']}/approve")
    assert r.json()["status"] == "done"
    assert [m[0] for m in shops[a].mutations] == ["set_price"]
    assert shops[b].mutations == []


def test_edit_then_approve(api, agent, shops):
    biz = new_business(api)
    switch(api, biz)
    connect(api)
    _propose_price(agent, 31)
    (item,) = api.get(f"{P}/approvals").json()["items"]
    assert item["editable"][0]["name"] == "price"
    bad = api.post(
        f"{P}/approvals/{item['id']}/modify", json={"changes": {"price": -1}}
    )
    assert bad.status_code == 409 and "at least" in bad.json()["detail"]
    bad = api.post(
        f"{P}/approvals/{item['id']}/modify", json={"changes": {"product_id": "x"}}
    )
    assert bad.status_code == 409
    r = api.post(
        f"{P}/approvals/{item['id']}/modify", json={"changes": {"price": 27.5}}
    )
    edited = r.json()
    assert edited["params"]["price"] == "27.50"
    assert edited["edits"][0]["notes"] == ["New price: 31.00 → 27.50"]
    # The wording follows the edit: no stale $31.00 left on the card.
    assert "$27.50" in edited["details"] and "$31.00" not in edited["details"]
    assert "$27.50" in edited["outcome"]
    assert edited["undo"] == item["undo"]  # still back to the old price
    api.post(f"{P}/approvals/{item['id']}/approve")
    ((op, sent),) = shops[biz].mutations
    assert op == "set_price" and "27.50" in json.dumps(sent)


def test_edited_discount_code_is_cleaned_in_the_title(api, agent, mgr):
    biz = new_business(api)
    switch(api, biz)
    connect(api)
    queue = mgr.runtime(biz).approvals
    from openjarvis.modules.store.tools import KIND_DISCOUNT, discount_text

    params = {"code": "SPRING15", "percent": 15, "days": 3, "usage_limit": None}
    text = discount_text(params)
    item = queue.propose("store", KIND_DISCOUNT, text["title"], text["details"], params)
    edited = queue.modify(item["id"], {"code": "summer 20!", "percent": 20})
    assert edited["title"] == "Create discount code SUMMER20"
    assert edited["details"] == "20% off everything, for 3 days"


# -- the inbox itself ---------------------------------------------------------


@pytest.fixture
def queue(tmp_path):
    now = {"t": 1_000_000.0}
    q = ApprovalQueue(tmp_path / "a.json", clock=lambda: now["t"])
    ran = []
    q.register(
        "demo",
        lambda p: ran.append(p) or "ok",
        (Editable("n", "Count", "integer", 0, 10), Editable("note", "Note")),
    )
    q.now, q.ran = now, ran
    return q


def test_postpone_comes_back(queue):
    item = queue.propose("m", "demo", "t", "d", {"n": 1})
    with pytest.raises(ApprovalError):
        queue.postpone(item["id"], queue.now["t"] - 1)
    with pytest.raises(ApprovalError):
        queue.postpone(item["id"], queue.now["t"] + 40 * 86400)
    queue.postpone(item["id"], queue.now["t"] + 3600)
    assert queue.pending_count() == 0
    assert queue.list()[0]["status"] == "postponed"
    queue.now["t"] += 3601
    assert queue.pending_count() == 1


def test_postponed_can_still_be_approved(queue):
    item = queue.propose("m", "demo", "t", "d", {"n": 1})
    queue.postpone(item["id"], queue.now["t"] + 60)
    assert queue.approve(item["id"])["status"] == "done"


def test_modify_validation(queue):
    item = queue.propose("m", "demo", "t", "d", {"n": 1})
    with pytest.raises(ApprovalError, match="whole number"):
        queue.modify(item["id"], {"n": 2.5})
    with pytest.raises(ApprovalError, match="at most"):
        queue.modify(item["id"], {"n": 11})
    with pytest.raises(ApprovalError, match="too long"):
        queue.modify(item["id"], {"note": "x" * 500})
    with pytest.raises(ApprovalError, match="number"):
        queue.modify(item["id"], {"n": "nan"})
    same = queue.modify(item["id"], {"n": 1})
    assert same["edits"] == []
    queue.approve(queue.modify(item["id"], {"n": 3})["id"])
    assert queue.ran == [{"n": 3}]
    with pytest.raises(ApprovalError, match="already done"):
        queue.modify(item["id"], {"n": 4})


def test_unknown_kind_is_refused(queue):
    with pytest.raises(ApprovalError):
        queue.propose("m", "nope", "t", "d", {})


# -- upgrading an install from before workspaces ------------------------------


def test_upgrade_moves_the_store_into_its_own_workspace(tmp_path, shops):
    personal = PersonalStore(tmp_path / "personal.json")
    personal.set_secret("shopify_client_id", "demo-client-id")
    personal.set_secret("shopify_client_secret", "demo-client-secret")
    personal.set_secret("finnhub_api_key", "fh-key")
    personal.set_secret("elevenlabs_api_key", "el-key")
    (tmp_path / "modules.json").write_text(
        json.dumps(
            {
                "store": {
                    "enabled": True,
                    "shop": "alfred-demo.myshopify.com",
                    "shop_name": "Alfred Demo Store",
                },
                "markets": {"enabled": True, "watchlist": []},
                "briefing": {"time": "07:15"},
            }
        )
    )
    (tmp_path / "approvals.json").write_text("[]")
    mgr = WorkspaceManager(
        tmp_path, personal, runtime_factory=_factory(shops), use_system_keyring=False
    )
    names = {w.name: w for w in mgr.list()}
    assert set(names) == {"Personal", "Alfred Demo Store"}
    biz = names["Alfred Demo Store"]
    assert mgr.active().id == biz.id
    assert mgr.runtime(biz.id).modules.enabled("store")
    assert mgr.runtime(PERSONAL).modules.enabled("markets")
    assert mgr.briefing_time() == "07:15"
    keys = mgr.runtime(biz.id).store.secrets
    assert keys.get_secret("shopify_client_secret") == "demo-client-secret"
    assert (
        mgr.runtime(PERSONAL).markets.secrets.get_secret("finnhub_api_key") == "fh-key"
    )
    # Moved, not copied; install-wide keys stay.
    assert personal.get_secret("shopify_client_secret") == ""
    assert personal.get_secret("finnhub_api_key") == ""
    assert personal.get_secret("elevenlabs_api_key") == "el-key"
    assert (tmp_path / "workspaces" / biz.id / "approvals.json").exists()
    assert not (tmp_path / "modules.json").exists()
    # Starting again changes nothing.
    again = WorkspaceManager(
        tmp_path, personal, runtime_factory=_factory(shops), use_system_keyring=False
    )
    assert [w.id for w in again.list()] == [w.id for w in mgr.list()]


# -- briefings gather every workspace -----------------------------------------


def test_briefing_names_business_workspaces(api, agent):
    biz = new_business(api, "Dropshipping")
    switch(api, biz)
    connect(api)
    _propose_price(agent, 31)
    switch(api, PERSONAL)
    text = api.get(f"{P}/briefing").json()["text"]
    assert text.startswith("Dropshipping: ")
    assert text.endswith("1 thing is waiting for your approval.")


def test_alerts_are_labelled_with_their_workspace(api):
    biz = new_business(api, "Dropshipping")
    switch(api, biz)
    connect(api)
    alerts = api.get(f"{P}/alerts").json()["alerts"]
    late = [a for a in alerts if ":store:late:" in a["id"]]
    assert late and late[0]["workspace_name"] == "Dropshipping"
    assert late[0]["id"].startswith(f"ws:{biz}:")


def test_postpone_route(api, agent):
    biz = new_business(api)
    switch(api, biz)
    connect(api)
    _propose_price(agent, 31)
    (item,) = api.get(f"{P}/approvals").json()["items"]
    r = api.post(
        f"{P}/approvals/{item['id']}/postpone", json={"until": time.time() + 3600}
    )
    assert r.json()["status"] == "postponed"
    assert api.get(f"{P}/approvals").json()["pending"] == 0
