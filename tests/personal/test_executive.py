"""Phase B: goals, today's plan, briefings, recommendations, memory, calendar."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.modules.executive import plan as planmod
from openjarvis.modules.executive.calendar import (
    K_REFRESH,
    SCOPE,
    CalendarError,
    GoogleCalendar,
)
from openjarvis.modules.executive.goals import GoalBook
from openjarvis.modules.executive.memory import MemoryBook, MemoryRefused
from openjarvis.modules.executive.recommend import RecommendationBook
from openjarvis.modules.executive.tools import TOOL_NAMES as EXEC_TOOLS
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.workspaces import PERSONAL, WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.fake_shopify import FakeShop, client_factory

P = "/v1/personal"
NOW = datetime(2026, 12, 17, 9, 0)


@pytest.fixture
def clock():
    return {"t": NOW}


@pytest.fixture
def mgr(tmp_path, clock):
    shops: dict = {}

    def factory(ws, keys, modules, approvals):
        shop = shops.setdefault(ws.id, FakeShop())
        store = StoreService(modules, keys, client_factory=client_factory(shop))
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, store=store, workspace=ws
        )

    m = WorkspaceManager(
        tmp_path,
        PersonalStore(tmp_path / "personal.json"),
        runtime_factory=factory,
        use_system_keyring=False,
    )
    m.clock = lambda: clock["t"]
    return m


@pytest.fixture
def agent():
    return SimpleNamespace(
        _tools=[], _executor=ToolExecutor([]), run=lambda text, **kw: text
    )


@pytest.fixture
def api(mgr, agent):
    app = FastAPI()
    app.state.personal_store = mgr.personal_store
    app.state.workspaces = mgr
    app.state.agent = agent
    mgr.sync_agent(agent)
    app.include_router(router)
    return TestClient(app)


def business_with_shop(api) -> str:
    biz = api.post(f"{P}/workspaces", json={"name": "Dropshipping"}).json()
    biz_id = biz["created"]["id"]
    api.put(f"{P}/workspaces-active", json={"id": biz_id})
    r = api.post(
        f"{P}/store/connect",
        json={
            "shop": "alfred-demo",
            "client_id": "demo-client-id",
            "client_secret": "demo-client-secret",
        },
    )
    assert r.status_code == 200, r.text
    api.put(f"{P}/workspaces-active", json={"id": PERSONAL})
    return biz_id


def tool(agent, name):
    return next(t for t in agent._tools if t.tool_id == name)


# -- goals -----------------------------------------------------------------------


def test_goal_horizons_and_overdue(tmp_path):
    now = {"t": NOW}
    book = GoalBook(tmp_path / "g.json", clock=lambda: now["t"])
    t = book.add("Call the supplier", "today")
    tm = book.add("Post the reel", "tomorrow")
    book.add("Plan Q1", "quarter")
    assert t["due"] == "2026-12-17" and tm["due"] == "2026-12-18"
    assert [g["title"] for g in book.list()][0] == "Call the supplier"
    now["t"] = NOW + timedelta(days=2)
    view = {g["title"]: g for g in book.list()}
    assert view["Call the supplier"]["overdue"] and view["Post the reel"]["overdue"]
    book.update(t["id"], status="done")
    assert len(book.done_since(NOW.timestamp())) == 1
    with pytest.raises(ValueError):
        book.add("x", "someday")


def test_goals_api_and_workspace_visibility(api, mgr):
    r = api.post(f"{P}/executive/goals", json={"title": "Gym 3x", "horizon": "week"})
    assert r.status_code == 200
    biz = api.post(f"{P}/workspaces", json={"name": "Shop"}).json()["created"]["id"]
    api.put(f"{P}/workspaces-active", json={"id": biz})
    api.post(
        f"{P}/executive/goals", json={"title": "Find 3 products", "horizon": "week"}
    )
    # The business workspace sees only its own goals...
    titles = [g["title"] for g in api.get(f"{P}/executive/goals").json()["goals"]]
    assert titles == ["Find 3 products"]
    personal_id = mgr.executive.goals.list({PERSONAL})[0]["id"]
    assert api.delete(f"{P}/executive/goals/{personal_id}").status_code == 404
    # ...Personal sees everything, with the workspace's name.
    api.put(f"{P}/workspaces-active", json={"id": PERSONAL})
    goals = api.get(f"{P}/executive/goals").json()["goals"]
    assert {g["workspace_name"] for g in goals} == {"Personal", "Shop"}
    gid = next(g["id"] for g in goals if g["title"] == "Gym 3x")
    done = api.patch(f"{P}/executive/goals/{gid}", json={"status": "done"}).json()
    assert done["status"] == "done"
    assert (
        api.patch(f"{P}/executive/goals/{gid}", json={"horizon": "x"}).status_code
        == 422
    )
    # Deleting a workspace takes its goals.
    api.delete(f"{P}/workspaces/{biz}")
    assert [
        g["title"] for g in api.get(f"{P}/executive/goals?status=all").json()["goals"]
    ] == ["Gym 3x"]


# -- today's plan ----------------------------------------------------------------


def test_today_plan_ranks_facts_with_sources(api, mgr):
    business_with_shop(api)
    api.post(
        f"{P}/executive/goals", json={"title": "Film product video", "horizon": "today"}
    )
    api.post(
        f"{P}/executive/goals", json={"title": "Read a chapter", "horizon": "week"}
    )
    plan = api.get(f"{P}/executive/plan").json()
    kinds = [i["kind"] for i in plan["items"]]
    assert (
        kinds.index("late_orders")
        < kinds.index("today_goal")
        < kinds.index("week_goal")
    )
    late = next(i for i in plan["items"] if i["kind"] == "late_orders")
    assert "#1001" in late["why"] and late["source"].startswith("Shopify")
    assert late["basis"] == "fact" and late["rank"] == 1
    week = next(i for i in plan["items"] if i["kind"] == "week_goal")
    assert week["basis"] == "assumption"
    assert plan["spoken"].startswith("Here's today")


def test_plan_explains_what_changed(api, mgr, clock):
    r = api.post(
        f"{P}/executive/goals", json={"title": "Call bank", "horizon": "today"}
    )
    first = api.get(f"{P}/executive/plan").json()
    assert first["changes"] == []
    api.patch(f"{P}/executive/goals/{r.json()['id']}", json={"status": "done"})
    api.post(
        f"{P}/executive/goals", json={"title": "Pay invoice", "horizon": "immediate"}
    )
    clock["t"] = NOW + timedelta(hours=2)
    second = api.get(f"{P}/executive/plan").json()
    (change,) = second["changes"]
    assert change["added"][0]["title"] == "Pay invoice"
    assert change["removed"] == [{"title": "Call bank", "why": "You marked it done."}]
    assert "dropped Call bank (you marked it done)" in second["spoken"]
    assert second["made_at"] == first["made_at"]  # same day's plan, updated


def test_business_plan_is_its_own(api, mgr):
    biz = business_with_shop(api)
    api.post(
        f"{P}/executive/goals", json={"title": "Personal thing", "horizon": "today"}
    )
    api.put(f"{P}/workspaces-active", json={"id": biz})
    plan = api.get(f"{P}/executive/plan").json()
    assert not [i for i in plan["items"] if i["title"] == "Personal thing"]
    assert any(i["kind"] == "late_orders" for i in plan["items"])


# -- briefings --------------------------------------------------------------------


def test_morning_evening_weekly_briefings(api, mgr):
    business_with_shop(api)
    api.post(f"{P}/executive/goals", json={"title": "Ship #1001", "horizon": "today"})
    m = api.post(f"{P}/executive/briefings/morning").json()
    titles = [s["title"] for s in m["sections"]]
    assert "Top of today's plan" in titles and "Dropshipping · Store" in titles
    assert m["spoken"].startswith("Good morning.") and "First up:" in m["spoken"]
    e = api.post(f"{P}/executive/briefings/evening").json()
    assert e["sections"][0]["title"] == "Done today"
    w = api.post(f"{P}/executive/briefings/weekly").json()
    assert any(
        "Last 7 days" in s["text"] or "orders" in s["text"] for s in w["sections"]
    )
    assert api.post(f"{P}/executive/briefings/yearly").status_code == 404
    kept = api.get(f"{P}/executive/briefings").json()["briefings"]
    assert {b["kind"] for b in kept} == {"morning", "evening", "weekly"}


def test_evening_and_weekly_pop_up_once_at_their_time(api, mgr, clock):
    api.post(f"{P}/executive/goals", json={"title": "Anything", "horizon": "week"})
    api.put(
        f"{P}/executive/settings", json={"evening": "19:30", "weekly_day": "thursday"}
    )

    def briefings():
        alerts = api.get(f"{P}/alerts?only_new=true").json()["alerts"]
        return sorted(
            a["id"].split(":")[1] for a in alerts if a.get("kind") == "briefing"
        )

    clock["t"] = datetime(2026, 12, 17, 19, 0)  # a Thursday, before 19:30
    assert briefings() == ["2026-12-17"]  # only the morning one (08:00)
    clock["t"] = datetime(2026, 12, 17, 19, 45)
    assert briefings() == ["evening", "weekly"]
    assert briefings() == []
    clock["t"] = datetime(2026, 12, 18, 20, 0)  # Friday: evening only
    got = briefings()
    assert "evening" in got and "weekly" not in got
    assert (
        api.put(f"{P}/executive/settings", json={"evening": "7pm"}).status_code == 422
    )
    assert (
        api.put(f"{P}/executive/settings", json={"weekly_day": "funday"}).status_code
        == 422
    )


def test_briefings_only_in_personal(api):
    biz = api.post(f"{P}/workspaces", json={"name": "Shop"}).json()["created"]["id"]
    api.put(f"{P}/workspaces-active", json={"id": biz})
    assert api.post(f"{P}/executive/briefings/morning").status_code == 409


# -- recommendations -----------------------------------------------------------


def test_recommendation_format_is_enforced(tmp_path):
    book = RecommendationBook(tmp_path / "r.json", clock=datetime.now)
    with pytest.raises(ValueError, match="evidence"):
        book.add({"action": "Raise price", "reasoning": "Margin is thin"}, "biz")
    rec = book.add(
        {
            "action": "Raise the projector price to $44.99",
            "reasoning": "Sells well and margin is below target.",
            "evidence": ["12 sold last 7 days (Shopify, 17 Dec)"],
            "assumptions": "Demand holds at a higher price",
            "urgency": "urgent!!",
            "confidence": "high",
        },
        "biz",
    )
    assert rec["urgency"] == "medium" and rec["assumptions"] == [
        "Demand holds at a higher price"
    ]
    assert book.decide(rec["id"], "taken")["status"] == "taken"
    assert book.list() == [] and len(book.list("taken")) == 1


def test_recommend_tool_and_routes(api, agent, mgr):
    r = tool(agent, "executive_recommend").execute(
        action="Reorder posture correctors",
        reasoning="3 left and selling daily.",
        evidence=["3 in stock (Shopify)"],
        urgency="high",
        confidence="medium",
    )
    assert r.success and "Needs approval: nothing" in r.content
    recs = api.get(f"{P}/executive/recommendations").json()["recommendations"]
    assert recs[0]["action"] == "Reorder posture correctors"
    rid = recs[0]["id"]
    assert (
        api.put(
            f"{P}/executive/recommendations/{rid}", json={"status": "dismissed"}
        ).json()["status"]
        == "dismissed"
    )
    assert api.get(f"{P}/executive/recommendations").json()["recommendations"] == []
    assert api.delete(f"{P}/executive/recommendations/{rid}").status_code == 200


# -- memory -------------------------------------------------------------------------


def test_memory_refuses_secrets(tmp_path):
    book = MemoryBook(tmp_path / "m.json")
    book.add("I take my espresso without sugar", "preference")
    for bad in (
        "my token is "
        + "shp"
        + "at_"
        + "0123456789abcdef" * 2,  # built: not a real key
        "card 4111 1111 1111 1111",
        "The password is hunter2",
    ):
        with pytest.raises(MemoryRefused):
            book.add(bad)
    assert len(book.list()) == 1


def test_memory_api_search_edit_delete(api):
    r = api.post(
        f"{P}/memory", json={"text": "Supplier Lin ships on Tuesdays", "kind": "person"}
    )
    mid = r.json()["id"]
    api.post(f"{P}/memory", json={"text": "We chose DHL over USPS", "kind": "decision"})
    assert (
        api.post(f"{P}/memory", json={"text": "api key: abc123secret"}).status_code
        == 400
    )
    hits = api.get(f"{P}/memory?q=supplier").json()["items"]
    assert [h["id"] for h in hits] == [mid]
    r = api.patch(
        f"{P}/memory/{mid}",
        json={"text": "Supplier Lin ships Wednesdays", "pinned": True},
    )
    assert r.json()["pinned"] and api.get(f"{P}/memory").json()["items"][0]["id"] == mid
    decisions = api.get(f"{P}/executive/decisions").json()["decisions"]
    assert decisions[0]["title"] == "We chose DHL over USPS"
    assert api.delete(f"{P}/memory/{mid}").status_code == 200
    assert api.delete(f"{P}/memory/{mid}").status_code == 404
    assert api.delete(f"{P}/memory").json()["deleted"] == 1


def test_memory_belongs_to_its_workspace(api, mgr):
    api.post(f"{P}/memory", json={"text": "Personal: dentist is Dr Rao"})
    biz = api.post(f"{P}/workspaces", json={"name": "Shop"}).json()["created"]["id"]
    api.put(f"{P}/workspaces-active", json={"id": biz})
    assert api.get(f"{P}/memory").json()["items"] == []
    assert "Dr Rao" not in mgr.prompt_note()
    api.put(f"{P}/workspaces-active", json={"id": PERSONAL})
    assert "Dr Rao" in mgr.prompt_note()


def test_alfred_remembers_only_when_asked(api, agent, mgr):
    remember = tool(agent, "memory_remember")
    agent.run("What's the weather like?")
    r = remember.execute(text="The owner likes rain")
    assert not r.success and "didn't ask" in r.content
    agent.run("Please remember that my uncle's shop opens at 9")
    assert remember.execute(text="Uncle's shop opens at 9", kind="fact").success
    assert (
        tool(agent, "memory_search")
        .execute(query="uncle shop")
        .content.startswith("- Uncle")
    )
    forget = tool(agent, "memory_forget")
    item = mgr.executive.memory(PERSONAL).list()[0]
    assert not forget.execute(id=item["id"]).success  # not asked to forget
    agent.run("forget that about the shop")
    assert forget.execute(id=item["id"]).success


def test_goal_tools_need_the_owners_words(api, agent, mgr):
    add = tool(agent, "goals_add")
    agent.run("What's the capital of France?")
    assert not add.execute(title="Wire money", horizon="today").success
    agent.run("Add a goal: film the product video tomorrow")
    assert add.execute(title="Film the product video", horizon="tomorrow").success
    agent.run("I finished filming, mark it done")
    assert tool(agent, "goals_update").execute(goal="film", status="done").success
    assert "No open goals" in tool(agent, "goals_list").execute().content


def test_executive_tools_follow_the_active_workspace(api, agent):
    assert EXEC_TOOLS <= {t.tool_id for t in agent._tools}
    biz = api.post(f"{P}/workspaces", json={"name": "Shop"}).json()["created"]["id"]
    api.put(f"{P}/workspaces-active", json={"id": biz})
    plan_tool = tool(agent, "executive_today_plan")
    assert plan_tool.ws.id == biz
    assert not tool(agent, "executive_briefing").execute(kind="morning").success


def test_prompt_note_teaches_the_format(mgr):
    note = mgr.prompt_note()
    assert "executive_today_plan" in note and "assumption" in note


# -- calendar (read-only) ------------------------------------------------------------


class FakeGoogle:
    def __init__(self) -> None:
        self.granted = SCOPE
        self.revoked: list[str] = []
        self.event_calls = 0
        self.status = 200

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://oauth2.googleapis.com/token"):
            form = parse_qs(request.content.decode())
            if form["grant_type"] == ["authorization_code"]:
                assert form["code"] == ["the-code"]
                return httpx.Response(
                    200,
                    json={
                        "access_token": "at-1",
                        "refresh_token": "rt-1",
                        "expires_in": 3600,
                        "scope": self.granted,
                    },
                )
            return httpx.Response(
                200, json={"access_token": "at-2", "expires_in": 3600}
            )
        if url.startswith("https://oauth2.googleapis.com/revoke"):
            self.revoked.append(request.url.params["token"])
            return httpx.Response(200)
        if "calendar/v3" in url:
            self.event_calls += 1
            assert request.headers["authorization"].startswith("Bearer at-")
            if self.status != 200:
                return httpx.Response(self.status)
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "summary": "Supplier call",
                            "start": {"dateTime": "2026-12-17T10:00:00"},
                            "end": {"dateTime": "2026-12-17T10:30:00"},
                        },
                        {"summary": "Mum's birthday", "start": {"date": "2026-12-17"}},
                        {"summary": "gone", "status": "cancelled", "start": {}},
                    ]
                },
            )
        return httpx.Response(404)


class Keys:
    def __init__(self) -> None:
        self.d: dict[str, str] = {}

    def get_secret(self, k: str) -> str:
        return self.d.get(k, "")

    def set_secret(self, k: str, v: str) -> None:
        self.d[k] = v


def test_calendar_asks_for_read_only_and_reads_events():
    g, keys = FakeGoogle(), Keys()
    cal = GoogleCalendar(keys, transport=httpx.MockTransport(g.handler))
    with pytest.raises(CalendarError, match="client ID"):
        cal.start("not-an-id", "s", "http://127.0.0.1/cb")
    url = cal.start("123.apps.googleusercontent.com", "sec", "http://127.0.0.1/cb")
    q = parse_qs(urlparse(url).query)
    assert q["scope"] == [SCOPE] and q["access_type"] == ["offline"]
    with pytest.raises(CalendarError, match="expired"):
        cal.finish("the-code", "wrong-state", "http://127.0.0.1/cb")
    cal.finish("the-code", q["state"][0], "http://127.0.0.1/cb")
    assert cal.connected() and keys.get_secret(K_REFRESH) == "rt-1"
    events = cal.events(NOW.date())
    assert [e["title"] for e in events] == ["Supplier call", "Mum's birthday"]
    assert events[1]["all_day"]
    cal.events(NOW.date())
    assert g.event_calls == 1  # cached for a few minutes
    cal.disconnect()
    assert not cal.connected() and g.revoked == ["rt-1"]


def test_calendar_refuses_wider_access():
    g, keys = FakeGoogle(), Keys()
    g.granted = SCOPE + " https://www.googleapis.com/auth/calendar"
    cal = GoogleCalendar(keys, transport=httpx.MockTransport(g.handler))
    url = cal.start("123.apps.googleusercontent.com", "sec", "http://127.0.0.1/cb")
    state = parse_qs(urlparse(url).query)["state"][0]
    with pytest.raises(CalendarError, match="more than read-only"):
        cal.finish("the-code", state, "http://127.0.0.1/cb")
    assert not cal.connected() and g.revoked == ["rt-1"]


def test_calendar_in_plan_and_integrations(api, mgr):
    g = FakeGoogle()
    cal = mgr.executive.calendar()
    cal._http = httpx.Client(transport=httpx.MockTransport(g.handler))
    got = {i["id"]: i for i in api.get(f"{P}/integrations").json()["items"]}
    assert got["google_calendar"]["status"] == "config_required"
    url = api.post(
        f"{P}/executive/calendar/connect",
        json={"client_id": "123.apps.googleusercontent.com", "client_secret": "sec"},
    ).json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["redirect_uri"][0].endswith("/v1/personal/executive/calendar/callback")
    page = api.get(
        f"{P}/executive/calendar/callback",
        params={"code": "the-code", "state": q["state"][0]},
    )
    assert page.status_code == 200 and "read-only" in page.text
    status = api.get(f"{P}/executive/calendar").json()
    assert status["connected"] and "sec" not in str(status)
    plan = api.get(f"{P}/executive/plan").json()
    call = next(
        i
        for i in plan["items"]
        if i["source"] == "Google Calendar" and i["when"] == "10am"
    )
    assert call["kind"] == "event_soon" and call["title"] == "Supplier call at 10am"
    got = {i["id"]: i for i in api.get(f"{P}/integrations").json()["items"]}
    assert got["google_calendar"]["status"] == "connected"
    g.status = 403
    cal._cache.clear()
    cal._access_until = 0
    plan = api.get(f"{P}/executive/plan").json()
    assert any("calendar couldn't be read" in x for x in plan["gaps"])
    got = {i["id"]: i for i in api.get(f"{P}/integrations").json()["items"]}
    assert got["google_calendar"]["status"] == "auth_required"


def test_plan_gather_skips_past_events():
    events = [
        {
            "title": "Done",
            "start": "2026-12-17T07:00:00",
            "all_day": False,
            "location": "",
        },
        {
            "title": "Later",
            "start": "2026-12-17T15:00:00",
            "all_day": False,
            "location": "",
        },
    ]
    items, _ = planmod.gather([], [], events, "", NOW)
    assert [i["title"] for i in items] == ["Later at 3pm"]
    assert items[0]["kind"] == "event"
