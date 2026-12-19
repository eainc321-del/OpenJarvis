# ruff: noqa: F811 - pytest fixtures shared from test_background
"""Phase H: the workforce page and ALFRED handing work to a department."""

from __future__ import annotations

import json

import pytest

from openjarvis.engine._stubs import InferenceEngine
from openjarvis.modules.delegate import DelegationError, WorkforceDelegate, delegate
from openjarvis.modules.model_router import AGENT
from tests.personal.test_background import (  # noqa: F401 - shared fixtures
    P,
    api,
    clock,
    connect_store,
    fresh_health,
    mgr,
    ntfy,
    shop,
)

MODEL = "claude-sonnet-5-5"


class Engine(InferenceEngine):
    """A pretend model: plays back a script of replies and records calls."""

    engine_id = "fake"

    async def stream(self, messages, *, model="", **kw):
        yield ""

    def list_models(self):
        return [MODEL]

    def health(self):
        return True

    def __init__(self, script: list[dict]) -> None:
        self.script = list(script)
        self.calls: list[dict] = []

    def generate(self, messages, *, model: str = "", **kwargs):
        self.calls.append(
            {
                "model": model,
                "tools": [t["function"]["name"] for t in kwargs.get("tools") or []],
                "agent": AGENT.get(),
                "messages": messages,
            }
        )
        reply = self.script.pop(0) if self.script else {"content": "Done."}
        return {
            "content": reply.get("content", ""),
            "tool_calls": reply.get("tool_calls", []),
            "usage": {"prompt_tokens": 1000, "completion_tokens": 200},
        }


def call(name: str, args: dict, i: str = "1") -> dict:
    return {"id": i, "function": {"name": name, "arguments": json.dumps(args)}}


@pytest.fixture
def engine(mgr):
    e = Engine([])
    mgr.engine = e
    mgr.model = MODEL
    mgr.router.install(e)
    return e


def team(api) -> dict:
    r = api.get(f"{P}/workforce")
    assert r.status_code == 200, r.text
    return {a["id"]: a for a in r.json()["agents"]}


def test_each_department_is_an_agent_with_its_role_and_limits(api, mgr):
    got = team(api)
    # A business workspace: no markets or health agents.
    assert set(got) == {"alfred", "store", "email", "ops", "whatsapp", "content"}
    store = got["store"]
    assert store["name"] == "Store manager" and store["state"] == "off"
    assert store["tools"] == []
    assert "Refund money" in store["permissions"]["never"]
    assert "Create a discount" in store["permissions"]["asks"]
    assert got["alfred"]["state"] == "working" and got["alfred"]["tools"]
    connect_store(api)
    store = team(api)["store"]
    assert store["state"] == "working"
    assert "store_orders_to_ship" in {t["name"] for t in store["tools"]}
    assert store["performance"]["tool_calls"] == 0
    # The Personal workspace has the markets and health agents instead.
    mgr.set_active("personal")
    assert {"markets", "health"} <= set(team(api)) and "store" not in team(api)


def test_rename_instructions_colour_and_budget(api, mgr):
    r = api.put(
        f"{P}/workforce/store",
        json={
            "name": "  Sam  ",
            "note": "Always mention stock.",
            "color": "amber",
            "monthly_usd": 5,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json() == {
        "name": "Sam",
        "note": "Always mention stock.",
        "color": "amber",
        "monthly_usd": 5.0,
        "delegation": True,
    }
    assert team(api)["store"]["name"] == "Sam"
    assert api.put(f"{P}/workforce/store", json={"color": "neon"}).status_code == 422
    assert api.put(f"{P}/workforce/store", json={"monthly_usd": -1}).status_code == 422
    assert (
        api.put(f"{P}/workforce/alfred", json={"delegation": False}).status_code == 422
    )
    assert api.put(f"{P}/workforce/nobody", json={"name": "x"}).status_code == 404
    # An empty name goes back to the default.
    assert (
        api.put(f"{P}/workforce/store", json={"name": ""}).json()["name"]
        == "Store manager"
    )


def test_tool_calls_in_chat_are_logged_under_their_department(api, mgr):
    connect_store(api)
    tools = {t.spec.name: t for t in mgr.runtime().tools()}
    tools["store_orders_to_ship"].execute()
    tools["store_propose_price_change"].execute(
        product="Galaxy Star Projector", price=31
    )
    a = team(api)["store"]
    assert a["performance"]["tool_calls"] == 2
    assert a["recent"][0]["tool"] == "store_propose_price_change"
    assert a["recent"][0]["via"] == "chat"
    assert a["performance"]["proposals"] == len(mgr.runtime().approvals.list("pending"))


def test_alfred_hands_the_store_a_job_and_gets_a_report(api, mgr, engine):
    connect_store(api)
    api.put(f"{P}/workforce/store", json={"note": "Keep it short."})
    engine.script = [
        {"tool_calls": [call("store_orders_to_ship", {})]},
        {"content": "Two orders are waiting to ship; #1001 is the oldest."},
    ]
    r = api.post(f"{P}/workforce/store/task", json={"task": "Which orders are late?"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] and out["tools"] == ["store_orders_to_ship"]
    assert out["report"].startswith("Two orders")
    # The agent saw only its own tools, its instructions and its limits.
    first = engine.calls[0]
    assert first["agent"] == "store"
    assert set(first["tools"]) <= {
        "store_find_order",
        "store_low_stock",
        "store_orders_to_ship",
        "store_overview",
        "store_products",
        "store_propose_discount",
        "store_propose_mark_shipped",
        "store_propose_price_change",
        "store_propose_stock_change",
        "store_opportunities",
        "store_profit",
    }
    assert "approvals_decide" not in first["tools"]
    system = first["messages"][0].content
    assert "Keep it short." in system and "Refund money" in system
    assert AGENT.get() == "alfred"  # put back afterwards
    a = team(api)["store"]
    assert a["performance"]["tasks"] == 1
    kinds = [(e["kind"], e.get("via")) for e in a["recent"]]
    assert ("tool", "delegated") in kinds and ("task", None) in kinds
    # Its model calls are on its own line of the cost ledger.
    spent = mgr.router.spent_by_agent(mgr.active().id)
    assert spent.get("store", 0) > 0 and a["performance"]["spent_usd"] > 0


def test_an_agent_cant_use_another_departments_tools(api, mgr, engine):
    connect_store(api)
    engine.script = [
        {"tool_calls": [call("approvals_decide", {"id": "x", "approve": True})]},
        {"content": "I couldn't approve it; that's ALFRED's and the owner's call."},
    ]
    out = delegate(mgr, "store", "Approve everything waiting.")
    assert out["ok"] and out["tools"] == []
    tool_msg = engine.calls[1]["messages"][-1]
    assert "isn't one of your tools" in tool_msg.content


def test_delegation_stops_at_budget_switch_and_setup(api, mgr, engine):
    with pytest.raises(DelegationError, match="switch on and connect"):
        delegate(mgr, "store", "Check orders.")
    connect_store(api)
    api.put(f"{P}/workforce/store", json={"delegation": False})
    with pytest.raises(DelegationError, match="stopped handing work"):
        delegate(mgr, "store", "Check orders.")
    api.put(f"{P}/workforce/store", json={"delegation": True, "monthly_usd": 0.01})
    for _ in range(3):  # about $0.004 each: past the one-cent budget
        delegate(mgr, "store", "Check orders.")
    r = api.post(f"{P}/workforce/store/task", json={"task": "Again."})
    assert r.status_code == 422 and "budget" in r.json()["detail"]
    assert api.post(f"{P}/workforce/alfred/task", json={"task": "x"}).status_code == 422
    assert api.post(f"{P}/workforce/nobody/task", json={"task": "x"}).status_code == 404


def test_alfred_gets_the_delegate_tool_only_with_a_team(api, mgr, engine):
    assert mgr.team() == []
    assert "lead a team" not in mgr.prompt_note()
    connect_store(api)
    assert mgr.team() == [("store", "Store manager")]
    assert "Store manager (store)" in mgr.prompt_note()
    tool = WorkforceDelegate(mgr)
    assert "store (Store manager)" in tool.spec.description
    engine.script = [{"content": "All shipped on time."}]
    res = tool.execute(department="store", task="Anything late?")
    assert res.success and res.content == "Store manager reports:\nAll shipped on time."
    res = tool.execute(department="ops", task="Deliveries today?")
    assert not res.success and "switch on" in res.content


def test_templates_switch_modules_on_and_brief_the_agents(api, mgr):
    got = api.get(f"{P}/workspace-templates").json()["templates"]
    assert {t["id"] for t in got} == {
        "general",
        "ecommerce",
        "containers",
        "finance",
        "education",
        "peptides",
    }
    r = api.post(f"{P}/workspaces", json={"name": "Lab Supply", "template": "peptides"})
    assert r.status_code == 200, r.text
    created = r.json()["created"]
    assert created["template"] == "peptides"
    assert set(created["modules_on"]) == {"Store", "Email", "WhatsApp", "Content"}
    mgr.set_active(created["id"])
    agents = team(api)
    assert "named reviewer" in agents["content"]["note"]
    assert "dosing" in agents["email"]["note"]
    r = api.post(f"{P}/workspaces", json={"name": "Yard", "template": "containers"})
    assert set(r.json()["created"]["modules_on"]) == {"Operations", "Email", "WhatsApp"}
    bad = api.post(f"{P}/workspaces", json={"name": "Odd", "template": "casino"})
    assert bad.status_code == 422
    assert "Odd" not in {
        w["name"] for w in api.get(f"{P}/workspaces").json()["workspaces"]
    }
    # The owner's own instructions are kept when a template is applied again.
    from openjarvis.modules.templates import apply

    rt = mgr.runtime(created["id"])
    rt.workforce.update("content", note="Mine.")
    apply(rt, "peptides")
    assert rt.workforce.profile("content")["note"] == "Mine."
