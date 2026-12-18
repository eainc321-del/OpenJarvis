"""Operations: reading a business's own system through its read-only ALFRED API."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.core.types import ToolCall
from openjarvis.modules import integrations
from openjarvis.modules.notify import category_of
from openjarvis.modules.ops.client import OpsClient, OpsError, normalise_url
from openjarvis.modules.ops.service import CHECK_EVERY, OpsService
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.fake_ops_api import BASE, FakeOps

P = "/v1/personal"


@pytest.fixture(autouse=True)
def utc(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.fixture
def clock():
    # 16:00 local: after the default 15:00 "confirm tomorrow's runs" time.
    return {"t": datetime(2026, 12, 18, 16, 0, tzinfo=timezone.utc).timestamp()}


@pytest.fixture
def fake(clock):
    return FakeOps(datetime.fromtimestamp(clock["t"], timezone.utc))


@pytest.fixture
def mgr(tmp_path, clock, fake):
    def factory(ws, keys, modules, approvals):
        ops = OpsService(
            modules,
            keys,
            client_factory=fake.factory,
            clock=lambda: clock["t"],
            check_hosts=False,
        )
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, workspace=ws, ops=ops
        )

    return WorkspaceManager(
        tmp_path,
        PersonalStore(tmp_path / "personal.json"),
        runtime_factory=factory,
        use_system_keyring=False,
    )


@pytest.fixture
def agent():
    return SimpleNamespace(_tools=[], _executor=ToolExecutor([]), run=lambda t, **k: t)


@pytest.fixture
def api(mgr, agent):
    app = FastAPI()
    app.state.personal_store = mgr.personal_store
    app.state.workspaces = mgr
    app.state.agent = agent
    app.include_router(router)
    return TestClient(app)


def business(api):
    ws = api.post(f"{P}/workspaces", json={"name": "Yard Co"}).json()["created"]["id"]
    assert api.put(f"{P}/workspaces-active", json={"id": ws}).status_code == 200
    assert api.put(f"{P}/modules/ops", json={"enabled": True}).status_code == 200


def connect(api, fake, new=True, **kw):
    if new:
        business(api)
    body = {"base_url": BASE, "token": fake.key, "name": "Yard Co", **kw}
    r = api.post(f"{P}/ops/connect", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# -- the client --


def test_addresses_are_https_only():
    assert normalise_url("ops.example.com/api/alfred/v1/") == BASE.replace(
        "ops.example.com", "ops.example.com"
    )
    for bad in (
        "http://ops.example.com",
        "https://u:p@ops.example.com",
        "",
        "https://x.example/?a=1",
    ):
        with pytest.raises(OpsError):
            normalise_url(bad)


def test_client_only_gets_and_keeps_the_key_out_of_errors(fake):
    c = OpsClient(BASE, "wrong-" + "x" * 20, transport=fake.transport())
    with pytest.raises(OpsError) as e:
        c.get("summary")
    assert e.value.status == 401 and "x" * 20 not in str(e.value)
    with pytest.raises(ValueError):
        c.get("../admin")
    ok = OpsClient(BASE, fake.key, transport=fake.transport())
    assert ok.get("summary")["orders"]["today"] == 3
    assert {m for m, _, _ in fake.calls} == {"GET"}


# -- connecting --


def test_operations_is_for_business_workspaces(api):
    r = api.get(f"{P}/ops/status")
    assert r.json() == {"enabled": False, "available": False, "connected": False}
    assert api.put(f"{P}/modules/ops", json={"enabled": True}).status_code in (409, 422)


def test_connect_checks_the_key_and_keeps_it_in_the_vault(api, fake, mgr):
    business(api)
    bad = api.post(f"{P}/ops/connect", json={"base_url": BASE, "token": "n" * 30})
    assert bad.status_code == 422 and "new key" in bad.json()["detail"]
    st = connect(api, fake, new=False)
    assert st["connected"] and st["name"] == "Yard Co" and "token" not in json.dumps(st)
    rt = mgr.runtime()
    assert rt.secrets.get_secret("ops_api_token") == fake.key
    assert fake.key not in (rt.modules.path).read_text()


# -- the daily picture --


def test_overview_alerts_and_briefing(api, fake, mgr):
    connect(api, fake)
    o = api.get(f"{P}/ops/overview").json()
    assert o["summary"]["orders"]["today"] == 3
    assert [r["orders"] for r in o["tomorrow"]["runs"]] == [["1050"], ["1051"]]
    assert o["owed"]["total_cents"] == 905000
    assert [i["order"] for i in o["owed"]["overdue"]] == ["1019"]
    assert [i["style"] for i in o["oversold"]] == ["40ft high cube"]
    assert o["inquiries"][0]["waiting_hours"] == 5.0

    alerts = {a["id"]: a for a in mgr.runtime().alerts()}
    cats = {category_of(a) for a in alerts.values()}
    assert cats == {
        "ops.stock",
        "ops.money",
        "ops.inquiry",
        "ops.dispatch",
        "ops.alert",
    }
    assert alerts["ops:money:1019"]["title"] == "Order 1019: $5,250 CAD still owed"
    assert "totals differ" in alerts["ops:money:1019"]["body"]
    assert "ops:inquiry:inq_1" in alerts and "ops:inquiry:inq_2" not in alerts
    assert any("unconfirmed" in k and "PM" in k for k in alerts)
    assert any(k.startswith("ops:dispatch:late:") for k in alerts)
    assert "ops:alert:al_2" not in alerts  # low severity stays on the page

    text = mgr.runtime().briefing()
    assert "3 orders today, 11 this week" in text
    assert "1 of tomorrow's not confirmed yet" in text
    assert "$9,050 CAD is owed, 1 order past 7 days" in text
    assert "Oversold: 40ft high cube at North yard" in text


def test_unconfirmed_runs_wait_until_the_afternoon(api, fake, mgr, clock):
    clock["t"] -= 6 * 3600  # 10:00
    connect(api, fake)
    assert not any("unconfirmed" in a["id"] for a in mgr.runtime().alerts())


def test_checks_every_15_minutes_and_stops_on_a_refused_key(api, fake, mgr, clock):
    connect(api, fake)
    svc = mgr.runtime().ops
    svc.snapshot()
    n = len(fake.calls)
    svc.snapshot()
    assert len(fake.calls) == n  # cached
    clock["t"] += CHECK_EVERY + 1
    svc.snapshot()
    assert len(fake.calls) > n
    fake.key = "biz_" + "revoked_" + "z" * 24
    clock["t"] += CHECK_EVERY + 1
    with pytest.raises(OpsError):
        svc.snapshot()
    n = len(fake.calls)
    clock["t"] += 10 * CHECK_EVERY
    svc.alerts()
    svc.snapshot()  # the old picture, no new calls
    assert len(fake.calls) == n
    item = {i["id"]: i for i in integrations.listing(mgr.runtime())}["ops_api"]
    assert item["status"] == "auth_required" and "new key" in item["message"]


def test_missing_parts_and_scopes_are_reported_not_fatal(api, fake, mgr):
    fake.scopes = {"ops"}
    fake.missing = {"pipeline"}
    connect(api, fake)
    o = api.get(f"{P}/ops/overview").json()
    assert o["owed"] is None and "allowed" in o["missing"]["owed"]
    assert "isn't there yet" in o["missing"]["pipeline"]
    assert o["stock"]


def test_settings_change_the_thresholds(api, fake, mgr):
    connect(api, fake)
    r = api.put(f"{P}/ops/settings", json={"owed_days": 14, "inquiry_hours": 6})
    assert r.status_code == 200
    ids = {a["id"] for a in mgr.runtime().alerts()}
    assert "ops:money:1019" not in ids and "ops:inquiry:inq_1" not in ids
    bad = api.put(f"{P}/ops/settings", json={"confirm_after": "3pm"})
    assert bad.status_code == 422


# -- Alfred's tools --


def test_alfred_reads_with_tools_and_only_while_connected(api, fake, mgr, agent):
    connect(api, fake)
    names = {t.tool_id for t in agent._tools if t.tool_id.startswith("ops_")}
    assert {
        "ops_today",
        "ops_orders",
        "ops_dispatch",
        "ops_stock",
        "ops_inquiries",
        "ops_money_owed",
    } <= names
    out = agent._executor.execute(
        ToolCall(id="1", name="ops_money_owed", arguments="{}")
    )
    assert json.loads(out.content)["total"] == "$9,050 CAD"
    tomorrow = datetime.fromtimestamp(fake.now.timestamp()).date() + timedelta(days=1)
    out = agent._executor.execute(
        ToolCall(
            id="2",
            name="ops_dispatch",
            arguments=json.dumps({"date": tomorrow.isoformat()}),
        )
    )
    assert len(json.loads(out.content)["runs"]) == 2
    note = mgr.runtime().prompt_note()
    assert "ops_ tools" in note and "only read" in note
    assert api.post(f"{P}/ops/disconnect").status_code == 200
    assert not {t.tool_id for t in agent._tools} & names
