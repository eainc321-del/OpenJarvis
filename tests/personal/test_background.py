"""Phase G: background checks, phone notifications and the cloud worker.

Everything runs against pretend services: a fake Shopify shop, a fake ntfy
server (an httpx MockTransport) and the worker's own app through a test
client. Nothing is sent anywhere.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.modules import integrations as integ
from openjarvis.modules.monitor import JOBS, covers
from openjarvis.modules.push import Push, PushError, valid_server
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.worker import (
    Worker,
    WorkerError,
    create_worker_app,
    derive,
    secret_module,
    valid_url,
)
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.fake_shopify import FakeShop, client_factory

P = "/v1/personal"
T0 = datetime(2026, 12, 17, 9, 0, tzinfo=timezone.utc)


class Ntfy:
    """A pretend ntfy server: records what would reach the phone."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.headers: list[dict] = []
        self.status = 200

    def transport(self) -> httpx.MockTransport:
        def handle(request: httpx.Request) -> httpx.Response:
            if self.status != 200:
                return httpx.Response(self.status)
            self.sent.append(json.loads(request.content))
            self.headers.append(dict(request.headers))
            return httpx.Response(200, json={"id": "x"})

        return httpx.MockTransport(handle)


@pytest.fixture(autouse=True)
def fresh_health():
    integ.HEALTH.clear()
    yield
    integ.HEALTH.clear()


@pytest.fixture
def clock():
    return {"t": T0}


@pytest.fixture
def shop():
    return FakeShop(now=T0)


@pytest.fixture
def ntfy():
    return Ntfy()


def _factory(shop):
    def factory(ws, keys, modules, approvals):
        store = StoreService(modules, keys, client_factory=client_factory(shop))
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, store=store, workspace=ws
        )

    return factory


@pytest.fixture
def mgr(tmp_path, shop, clock, ntfy):
    m = WorkspaceManager(
        tmp_path / "pc",
        PersonalStore(tmp_path / "pc" / "personal.json"),
        runtime_factory=_factory(shop),
        clock=lambda: clock["t"],
        use_system_keyring=False,
    )
    m.push.transport = ntfy.transport()
    m.set_active(m.create("Demo shop").id)
    return m


@pytest.fixture
def api(mgr):
    app = FastAPI()
    app.state.personal_store = mgr.personal_store
    app.state.workspaces = mgr
    app.state.agent = SimpleNamespace(_tools=[], _executor=ToolExecutor([]))
    app.include_router(router)
    return TestClient(app)


def connect_store(api):
    r = api.post(
        f"{P}/store/connect",
        json={
            "shop": "alfred-demo",
            "client_id": "demo-client-id",
            "client_secret": "demo-client-secret",
        },
    )
    assert r.status_code == 200, r.text


def later(clock, minutes):
    clock["t"] = clock["t"] + timedelta(minutes=minutes)


# -- the monitor ----------------------------------------------------------------


def test_jobs_run_on_their_own_schedule(api, mgr, clock):
    mon = mgr.monitor
    # Nothing switched on: only the always-on jobs are due.
    assert set(mon.due()) == {"core", "integrations"}
    connect_store(api)
    assert "store" in mon.due()
    pops = mon.tick()
    store_pops = [p for p in pops if p["category"].startswith("store.")]
    assert {p["category"] for p in store_pops} == {
        "store.late",
        "store.return",
        "store.low",
    }
    jobs = {j["id"]: j for j in mon.jobs()}
    assert jobs["store"]["last"]["ok"] and jobs["store"]["last"]["found"] >= 3
    assert jobs["store"]["runs_today"] == 1
    # Within the 15 minutes, the store isn't asked again; core runs every minute.
    later(clock, 1)
    assert "store" not in mon.due() and "core" in mon.due()
    later(clock, 14)
    assert "store" in mon.due()
    # The same alerts don't pop up twice.
    assert not [p for p in mon.tick() if p["category"].startswith("store.")]


def test_job_settings_budget_and_errors(api, mgr, clock, monkeypatch):
    mon = mgr.monitor
    connect_store(api)
    with pytest.raises(ValueError):
        mon.update("store", every=0)
    with pytest.raises(ValueError):
        mon.update("store", cap=0)
    with pytest.raises(KeyError):
        mon.update("nope", enabled=False)
    mon.update("store", every=1, cap=2)
    mon.tick()
    later(clock, 1)
    mon.tick()
    later(clock, 1)
    store = next(j for j in mon.jobs() if j["id"] == "store")
    assert store["runs_today"] == 2 and store["capped"]
    assert "store" not in mon.due()  # the daily budget is used up
    mon.update("store", enabled=False)
    assert next(j for j in mon.jobs() if j["id"] == "store")["next_at"] is None

    def broken(module):
        raise RuntimeError("shop exploded")

    monkeypatch.setattr(mgr, "module_alerts", broken)
    job = mon.run_now("store")  # "Check now" runs even past the budget
    assert job["last"]["ok"] is False and "exploded" in job["last"]["error"]


def test_the_open_window_gets_each_pop_up_once(api, mgr, monkeypatch):
    monkeypatch.setattr(mgr.monitor, "running", lambda: True)
    connect_store(api)
    mgr.monitor.tick()
    first = api.get(f"{P}/alerts", params={"only_new": True}).json()["alerts"]
    assert any(a["category"] == "store.late" for a in first)
    assert api.get(f"{P}/alerts", params={"only_new": True}).json()["alerts"] == []
    assert not mgr.monitor.away()  # a visible window just asked


def test_service_health_watch_says_when_it_stops_and_comes_back(mgr):
    mon = mgr.monitor
    integ.HEALTH.ok("finnhub")
    assert mon._integration_alerts() == []
    integ.HEALTH.failed("finnhub", "Finnhub didn't accept the key.")
    assert mon._integration_alerts() == []  # once could be a blip
    integ.HEALTH.failed("finnhub", "Finnhub didn't accept the key.")
    (a,) = mon._integration_alerts()
    assert a["category"] == "integration.failing"
    assert a["title"] == "Finnhub stopped working"
    integ.HEALTH.failed("finnhub", "Finnhub didn't accept the key.")
    assert mon._integration_alerts() == []  # said once per episode
    integ.HEALTH.ok("finnhub")
    (b,) = mon._integration_alerts()
    assert b["category"] == "integration.back" and b["title"] == "Finnhub works again"
    # Rate limits pass on their own: no alert.
    for _ in range(3):
        integ.HEALTH.failed("coingecko", "Too many requests")
    assert mon._integration_alerts() == []


# -- phone notifications ----------------------------------------------------------


def test_push_setup_makes_a_private_topic(api, mgr):
    s = api.get(f"{P}/background").json()["push"]
    assert s["enabled"] is False and s["topic"] == ""
    s = api.put(f"{P}/background/push", json={"enabled": True}).json()
    assert s["enabled"] and s["topic"].startswith("alfred-") and len(s["topic"]) > 25
    assert s["subscribe_url"] == f"https://ntfy.sh/{s['topic']}"
    again = api.put(f"{P}/background/push", json={"new_topic": True}).json()
    assert again["topic"] != s["topic"]
    bad = api.put(f"{P}/background/push", json={"server": "http://ntfy.example"})
    assert bad.status_code == 422
    assert valid_server("") == "https://ntfy.sh"
    assert valid_server("http://localhost:8080") == "http://localhost:8080"
    # The topic is a key: kept with the keys, not in the settings file.
    assert s["topic"] not in (mgr.home / "push.json").read_text()


def test_short_messages_say_only_what_kind_of_alert(mgr):
    push = mgr.push
    late = {
        "id": "ws:demo:store:late:1",
        "title": "Order #1001 still not shipped",
        "body": "Placed 3 days ago: Galaxy Star Projector",
        "category": "store.late",
        "priority": "high",
        "workspace_name": "Demo shop",
    }
    short = push.message(late, "short")
    assert short["title"] == "ALFRED · Demo shop"
    assert short["message"] == "Orders not shipped in time. Open ALFRED for details."
    assert "#1001" not in json.dumps(short) and short["priority"] == 4
    full = push.message(late, "full")
    assert full["title"] == "Demo shop: Order #1001 still not shipped"
    # Health never goes in full, and never carries a reading.
    low = {
        "id": "ws:personal:health:low:1",
        "title": "Glucose low: 3.4 mmol/L",
        "body": "Below your 3.9 alert",
        "category": "health.low",
        "priority": "critical",
        "workspace_name": "Personal",
    }
    m = push.message(low, "full")
    assert "3.4" not in json.dumps(m) and m["priority"] == 5
    assert m["message"].startswith("Glucose below your alert")
    assert m["title"] == "ALFRED"
    # Private (a stored body was kept back) stays short too.
    assert (
        "secret"
        not in push.message({**late, "private": True, "body": "secret"}, "full")[
            "message"
        ]
    )


def test_push_goes_out_only_when_away_unless_always(api, mgr, ntfy, clock):
    api.put(f"{P}/background/push", json={"enabled": True})
    connect_store(api)
    mgr.monitor.drain(visible=True)  # the window is open and in view
    assert [p for p in mgr.monitor.tick() if p["category"] == "store.late"]
    assert ntfy.sent == []
    pop = {
        "id": "x1",
        "title": "t",
        "category": "store.low",
        "priority": "medium",
        "workspace_name": "Demo shop",
    }
    api.put(f"{P}/background/push", json={"when": "always"})
    mgr.monitor._hand_out([pop])
    assert len(ntfy.sent) == 1
    api.put(f"{P}/background/push", json={"when": "away"})
    later(clock, 4)  # no window has asked for 4 minutes
    assert mgr.monitor.away()
    mgr.monitor._hand_out([pop])
    assert len(ntfy.sent) == 2
    msg = ntfy.sent[0]
    assert msg["topic"] == mgr.push.topic() and msg["title"] == "ALFRED · Demo shop"


def test_push_errors_show_on_the_integrations_page(api, mgr, ntfy):
    api.put(f"{P}/background/push", json={"enabled": True, "token": "tk_" + "x" * 29})
    r = api.post(f"{P}/background/push/test")
    assert r.status_code == 200 and ntfy.sent[-1]["message"].startswith("Phone")
    assert ntfy.headers[-1]["authorization"] == "Bearer tk_" + "x" * 29
    ntfy.status = 403
    r = api.post(f"{P}/background/push/test")
    assert r.status_code == 502 and "refused" in r.json()["detail"]
    assert integ.HEALTH.get("ntfy").status == integ.AUTH_REQUIRED
    with pytest.raises(PushError):
        Push(mgr.home / "p2.json", mgr.personal_store, ntfy.transport())._post({})


def test_more_than_five_at_once_are_summed_up(api, mgr, ntfy):
    api.put(f"{P}/background/push", json={"enabled": True, "when": "always"})
    pops = [
        {"id": f"a{i}", "title": "t", "category": "store.low", "priority": "medium"}
        for i in range(8)
    ]
    assert mgr.push.deliver(pops) == 5
    assert len(ntfy.sent) == 6
    assert ntfy.sent[-1]["message"] == "3 more alerts. Open ALFRED to see them."


def test_background_routes(api, mgr):
    b = api.get(f"{P}/background").json()
    assert [j["id"] for j in b["jobs"]] == [j.id for j in JOBS]
    assert b["where"] == "pc" and b["worker"]["configured"] is False
    r = api.put(f"{P}/background/jobs/store", json={"every": 30, "cap": 50})
    assert r.status_code == 200 and r.json()["every"] == 30
    assert api.put(f"{P}/background/jobs/store", json={"every": 0}).status_code == 422
    assert api.put(f"{P}/background/jobs/nope", json={}).status_code == 404
    assert api.post(f"{P}/background/jobs/core/run").status_code == 200
    assert api.post(f"{P}/background/jobs/nope/run").status_code == 404


# -- the cloud worker -------------------------------------------------------------


@pytest.fixture
def worker(tmp_path, shop, ntfy):
    return Worker(
        tmp_path / "worker",
        Fernet.generate_key().decode(),
        push_transport=ntfy.transport(),
        runtime_factory=_factory(shop),
    )


@pytest.fixture
def linked(api, mgr, worker):
    app = create_worker_app(worker)
    mgr.worker.client_factory = lambda url: TestClient(app, base_url=url)
    return worker


def test_worker_needs_its_key_and_a_real_address(tmp_path):
    with pytest.raises(WorkerError):
        Worker(tmp_path / "w", "")
    with pytest.raises(ValueError):
        valid_url("http://worker.example")
    assert valid_url("https://worker.example/") == "https://worker.example"
    assert secret_module("shopify_access_token:shop2") == "store"
    assert secret_module("comms_store_key") is None
    assert secret_module("anthropic_api_key") is None


def test_pairing_with_a_wrong_code_is_refused(api, mgr, linked):
    r = api.put(
        f"{P}/background/worker",
        json={"url": "https://worker.example", "code": "x" * 43},
    )
    assert r.status_code == 502 and "refused" in r.json()["detail"]
    assert mgr.worker.configured() is False


def link(api, worker):
    r = api.put(
        f"{P}/background/worker",
        json={"url": "https://worker.example", "code": worker.code()},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_what_moves_is_chosen_and_glucose_needs_a_yes(api, mgr, linked):
    s = link(api, linked)
    assert s["configured"] and s["reachable"]
    (biz,) = [w for w in s["eligible"] if w["id"] != "personal"]
    assert {m["id"] for m in biz["modules"]} == {"store", "email", "ops"}
    personal = next(w for w in s["eligible"] if w["id"] == "personal")
    assert {m["id"] for m in personal["modules"]} >= {"markets", "health"}
    r = api.put(
        f"{P}/background/worker/choose",
        json={"chosen": {"personal": ["health"]}},
    )
    assert r.status_code == 422 and "confirm" in r.json()["detail"]
    r = api.put(
        f"{P}/background/worker/choose", json={"chosen": {biz["id"]: ["health"]}}
    )
    assert r.status_code == 422
    r = api.put(
        f"{P}/background/worker/choose",
        json={"chosen": {"personal": ["health"]}, "health_ok": True},
    )
    assert r.status_code == 200 and r.json()["chosen"] == {"personal": ["health"]}


def test_sync_moves_settings_and_keys_encrypted(api, mgr, linked, tmp_path):
    connect_store(api)
    mgr.personal_store.set_secret("anthropic_api_key", "sk-ant-" + "y" * 20)
    s = link(api, linked)
    biz = next(w["id"] for w in s["eligible"] if w["id"] != "personal")
    api.put(f"{P}/background/worker/choose", json={"chosen": {biz: ["store"]}})
    assert api.get(f"{P}/background").json()["worker"]["pending_sync"]
    r = api.post(f"{P}/background/worker/sync")
    assert r.status_code == 200, r.text
    assert r.json()["pending_sync"] is False
    remote = r.json()["remote"]
    assert remote["workspaces"] == [
        {"id": biz, "name": "Demo shop", "modules": ["store"]}
    ]
    # On the worker: the shop's keys, encrypted at rest; never the AI key.
    box = linked.mgr._secrets(biz).box
    assert box.get("shopify_client_secret") == "demo-client-secret"
    raw = (tmp_path / "worker" / "keys.enc").read_bytes()
    assert b"demo-client-secret" not in raw
    assert linked.personal.get_secret("anthropic_api_key") == ""
    every_file = b"".join(
        p.read_bytes() for p in (tmp_path / "worker").rglob("*") if p.is_file()
    )
    assert b"sk-ant-" not in every_file and b"demo-client-secret" not in every_file


def test_worker_checks_pushes_and_the_pc_catches_up(api, mgr, linked, ntfy, clock):
    connect_store(api)
    api.put(f"{P}/background/push", json={"enabled": True})
    s = link(api, linked)
    biz = next(w["id"] for w in s["eligible"] if w["id"] != "personal")
    api.put(f"{P}/background/worker/choose", json={"chosen": {biz: ["store"]}})
    api.post(f"{P}/background/worker/sync")
    # The PC is off; the worker checks on its own.
    assert linked.monitor.where == "worker" and linked.monitor.away()
    assert "core" not in linked.monitor.due()
    pops = linked.monitor.tick()
    assert {p["category"] for p in pops} >= {"store.late", "store.return"}
    assert ntfy.sent and all(m["topic"] == mgr.push.topic() for m in ntfy.sent)
    assert all("#1001" not in m["message"] for m in ntfy.sent)
    pushed = len(ntfy.sent)
    # The PC comes back: it brings in what the worker found, without popping.
    r = api.post(f"{P}/background/worker/pull")
    assert r.status_code == 200 and r.json()["added"] >= 2
    listed = api.get(f"{P}/notifications").json()["items"]
    late = [
        i for i in listed if i["id"].endswith("store:late:gid://shopify/Order/1001")
    ]
    assert late and late[0]["via"] == "worker"
    # The PC's own check finds the same alerts: no pop-up and no second push.
    assert mgr.worker.covered() == {f"{biz}:store"}
    mgr.monitor.drain(visible=False)
    clock["t"] = clock["t"] + timedelta(minutes=4)
    pc_pops = mgr.monitor.tick()
    assert not [p for p in pc_pops if p["category"] in ("store.late", "store.return")]
    # Only the PC's own briefing went out (briefings stay on the PC).
    assert [m["message"] for m in ntfy.sent[pushed:]] == [
        "Your briefing is ready. Open ALFRED to hear it."
    ]
    assert covers({"category": "store.low", "workspace": biz}) == f"{biz}:store"
    assert covers({"category": "approvals"}) == ""


def test_the_pc_pushes_again_when_the_worker_goes_quiet(api, mgr, linked, clock):
    s = link(api, linked)
    biz = next(w["id"] for w in s["eligible"] if w["id"] != "personal")
    api.put(f"{P}/background/worker/choose", json={"chosen": {biz: ["store"]}})
    assert mgr.worker.covered() == {f"{biz}:store"}
    clock["t"] = clock["t"] + timedelta(minutes=16)
    assert mgr.worker.covered() == set()
    assert mgr.worker.status()["reachable"] is False


def test_unlinking_tells_the_worker_to_forget(api, mgr, linked):
    connect_store(api)
    s = link(api, linked)
    biz = next(w["id"] for w in s["eligible"] if w["id"] != "personal")
    api.put(f"{P}/background/worker/choose", json={"chosen": {biz: ["store"]}})
    api.post(f"{P}/background/worker/sync")
    assert linked.mgr._secrets(biz).box.get("shopify_client_secret")
    r = api.delete(f"{P}/background/worker")
    assert r.status_code == 200 and r.json()["configured"] is False
    assert [w.id for w in linked.mgr.list()] == ["personal"]
    assert mgr.personal_store.get_secret("worker_pair_code") == ""
    # The worker keeps its pairing code, so it can be linked again.
    auth, _ = derive(linked.code())
    assert linked.allowed(f"Bearer {auth}")


def test_worker_endpoints_need_the_pairing(worker):
    c = TestClient(create_worker_app(worker))
    assert c.get("/healthz").json() == {"ok": True}
    assert c.get("/v1/worker/status").status_code == 401
    assert (
        c.get(
            "/v1/worker/status", headers={"Authorization": "Bearer " + "0" * 64}
        ).status_code
        == 401
    )
    auth, box = derive(worker.code())
    r = c.get("/v1/worker/status", headers={"Authorization": f"Bearer {auth}"})
    assert r.status_code == 200
    assert json.loads(box.decrypt(r.content))["version"] == 1
    bad = c.post(
        "/v1/worker/sync",
        content=b"not encrypted",
        headers={"Authorization": f"Bearer {auth}"},
    )
    assert bad.status_code == 422


def test_integrations_page_shows_phone_worker_and_what_runs_24_7(
    api, mgr, linked, ntfy
):
    connect_store(api)

    def items():
        r = api.get(f"{P}/integrations")
        assert r.status_code == 200, r.text
        assert "cloud worker" in r.json()["monitoring"]
        return {i["id"]: i for i in r.json()["items"]}

    got = items()
    assert got["ntfy"]["status"] == integ.CONFIG_REQUIRED
    assert got["cloud_worker"]["status"] == integ.CONFIG_REQUIRED
    assert got["shopify"]["watched"] == "pc"
    # Phone notifications on: Check sends a test and lights up green.
    api.put(f"{P}/background/push", json={"enabled": True})
    r = api.post(f"{P}/integrations/ntfy/check")
    assert r.status_code == 200 and r.json()["status"] == integ.CONNECTED
    assert len(ntfy.sent) == 1
    # Linked and chosen: the shop is checked 24/7.
    s = link(api, linked)
    biz = next(w["id"] for w in s["eligible"] if w["id"] != "personal")
    api.put(f"{P}/background/worker/choose", json={"chosen": {biz: ["store"]}})
    r = api.post(f"{P}/integrations/cloud_worker/check")
    assert r.json()["status"] == integ.CONNECTED
    assert r.json()["account"] == "https://worker.example"
    got = items()
    assert got["shopify"]["watched"] == "24/7"
    assert got["finnhub"]["watched"] == "pc"
