"""Phase F: content brands, research, score, scripts, rules, review, calendar."""

from __future__ import annotations

import json
from datetime import date, datetime
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.modules.approvals import ApprovalQueue
from openjarvis.modules.content import compliance
from openjarvis.modules.content.score import score
from openjarvis.modules.content.service import (
    ANALYSE_SYSTEM,
    SCRIPT_SYSTEM,
    ContentError,
    ContentService,
    copy_check,
)
from openjarvis.modules.content.tools import TOOL_NAMES as CONTENT_TOOLS
from openjarvis.modules.content.youtube import YouTube, YouTubeError, seconds
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor

P = "/v1/personal"
NOW = datetime(2026, 12, 17, 9, 0)
FAKE_KEY = "AIza" + "x" * 35  # built here, never a real key


# -- the rules -----------------------------------------------------------------


@pytest.mark.parametrize(
    "text, rule",
    [
        ("This peptide cures joint pain fast", "medical_claim"),
        ("Great for people with diabetes", "disease"),
        ("Take 250 mcg each morning", "dose"),
        ("I inject it subq before bed", "how_to_take"),
        ("My results after 8 weeks of using it", "human_use"),
        ("Works like Ozempic", "drug_comparison"),
        ("Lose 10 lbs in a month", "body_claim"),
        ("Guaranteed results", "guarantee"),
    ],
)
def test_regulated_rules_catch_each_kind(text, rule):
    out = compliance.check(text, regulated=True)
    assert rule in {f["rule"] for f in out["findings"]}


def test_a_careful_research_post_passes():
    text = (
        "Every batch is third-party tested for purity, and the certificate of "
        "analysis is on the product page. Store it cold and dry. For research "
        "use only. Not for human consumption."
    )
    out = compliance.check(text, regulated=True)
    assert out["ok"] and not out["blocked"] and out["findings"] == []


def test_research_note_is_asked_for_and_general_brands_are_lighter():
    out = compliance.check("Lab tested for purity.", regulated=True)
    assert [f["rule"] for f in out["findings"]] == ["research_note"]
    assert not out["blocked"]
    fit = compliance.check("This 20 minute stack of exercises treats boredom", False)
    assert fit["ok"]  # medical words only matter for regulated brands
    assert compliance.check("Guaranteed to work", False)["findings"][0]["rule"] == (
        "guarantee"
    )
    assert "not legal advice" in out["note"]


# -- the score ------------------------------------------------------------------


def test_score_shows_its_parts_and_rescales_missing_ones():
    v = {
        "title": "10 minute home workout no equipment",
        "views": 500_000,
        "followers": 50_000,
        "likes": 40_000,
        "comments": 1_000,
        "posted": "2026-12-07",
        "read_at": "2026-12-17",
    }
    out = score(v, ["home workout", "meal prep"], date(2026, 12, 17))
    parts = {p["id"]: p for p in out["parts"]}
    assert parts["outperformance"]["value"] == 100  # 10x followers = full
    assert parts["outperformance"]["shown"] == "10.0× followers"
    assert parts["engagement"]["shown"] == "8.2% of views"
    assert parts["velocity"]["shown"] == "50,000 a day over 10 days"
    assert parts["fit"]["value"] == 50
    assert sum(p["weight"] for p in out["parts"]) == 100
    assert out["missing"] == [] and 0 < out["score"] <= 100
    bare = score({"title": "x", "views": 1000}, [], date(2026, 12, 17))
    assert bare["score"] is None and len(bare["missing"]) == 5
    some = score({"views": 1000, "followers": 1000}, [], date(2026, 12, 17))
    # Only one part was read, so it fills the whole score.
    assert some["score"] == some["parts"][0]["value"] == 29
    assert "not a prediction" in some["how"]


def test_copy_check_finds_runs_of_eight_words():
    src = "Stop doing crunches if you want a flat stomach, do this instead every day"
    mine = "Here's a new take. If you want a flat stomach, do this instead every day!"
    out = copy_check(mine, src)
    assert not out["ok"] and out["copied"] == [
        "If you want a flat stomach, do this instead every day!"
    ]
    assert copy_check("A completely fresh hook about planks.", src)["ok"]


# -- YouTube ----------------------------------------------------------------------


def yt_world():
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path.rsplit("/", 1)[-1]
        calls.append(path)
        assert req.url.params["key"] == FAKE_KEY
        if path == "search":
            assert req.url.params["order"] == "viewCount"
            return httpx.Response(
                200,
                json={"items": [{"id": {"videoId": "v1"}}, {"id": {"videoId": "v2"}}]},
            )
        if path == "videos":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "v1",
                            "snippet": {
                                "title": "Home workout for beginners",
                                "description": "No equipment needed",
                                "channelTitle": "Coach A",
                                "channelId": "c1",
                                "publishedAt": "2026-12-10T10:00:00Z",
                                "tags": ["home workout"],
                            },
                            "statistics": {
                                "viewCount": "900000",
                                "likeCount": "50000",
                                "commentCount": "2000",
                            },
                            "contentDetails": {"duration": "PT45S"},
                        },
                        {
                            "id": "v2",
                            "snippet": {
                                "title": "Gym vlog",
                                "channelTitle": "B",
                                "channelId": "c2",
                                "publishedAt": "2026-12-01T10:00:00Z",
                            },
                            "statistics": {"viewCount": "3000"},
                            "contentDetails": {"duration": "PT12M3S"},
                        },
                    ]
                },
            )
        if path == "channels":
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"id": "c1", "statistics": {"subscriberCount": "100000"}},
                        {"id": "c2", "statistics": {"hiddenSubscriberCount": True}},
                    ]
                },
            )
        return httpx.Response(404)

    def factory(key, spend, left):
        return YouTube(key, spend, left, transport=httpx.MockTransport(handler))

    return factory, calls


def test_durations():
    assert seconds("PT45S") == 45 and seconds("PT12M3S") == 723
    assert seconds("P1DT1H") == 90000 and seconds("") is None


def test_youtube_errors_are_named():
    def handler(req):
        return httpx.Response(
            403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}}
        )

    spent = []
    yt = YouTube(FAKE_KEY, spent.append, lambda: 9000, httpx.MockTransport(handler))
    with pytest.raises(YouTubeError, match="quota is used up"):
        yt.search("x")
    assert spent == [100]
    none_left = YouTube(
        FAKE_KEY, spent.append, lambda: 50, httpx.MockTransport(handler)
    )
    with pytest.raises(YouTubeError, match="nearly used up"):
        none_left.search("x")
    assert spent == [100]  # nothing sent, nothing counted


# -- the service ------------------------------------------------------------------


class Keys:
    def __init__(self):
        self.data = {}

    def get_secret(self, name):
        return self.data.get(name, "")

    def set_secret(self, name, value):
        self.data[name] = value


class Modules:
    def __init__(self):
        self.cfg = {}

    def get(self, mid):
        return dict(self.cfg.get(mid, {}))

    def update(self, mid, **kw):
        self.cfg.setdefault(mid, {}).update(kw)


SCRIPT = {
    "title": "Plank in 30 seconds",
    "hooks": ["You're doing planks wrong", "Try this 30 second fix", "One cue only"],
    "beats": ["Show the common mistake", "Show the fix", "Hold for 30 seconds"],
    "filming": ["Side angle, floor level", "Daylight from a window"],
    "caption": "Fix your plank in one cue and feel your core work",
    "hashtags": ["#plank", "core", "plank", "home workout", "a", "b", "c", "d", "e"],
    "cta": "Save it for your next session",
}


def fake_writer(seen, script=None):
    def write(system, user):
        seen.append((system, user))
        if system == ANALYSE_SYSTEM:
            return json.dumps(
                {
                    "hook": "Opens on the mistake",
                    "structure": "Problem, fix, proof",
                    "audience": "Beginners",
                    "editing": "Not in the text",
                    "length": "45 seconds",
                    "cta": "Follow",
                    "why_it_works": "Fast payoff",
                    "to_try": "Lead with the mistake",
                }
            )
        if system == SCRIPT_SYSTEM:
            return "Here you go:\n" + json.dumps(script or SCRIPT)
        if system == compliance.AI_REVIEW_SYSTEM:
            return json.dumps(
                {
                    "issues": [
                        {"quote": "speeds up recovery", "why": "health claim"},
                        {"quote": "made up words", "why": "not in text"},
                    ]
                }
            )
        return "{}"

    return write


@pytest.fixture
def svc(tmp_path):
    seen: list = []
    factory, calls = yt_world()
    q = ApprovalQueue(tmp_path / "approvals.json", clock=lambda: NOW.timestamp())
    s = ContentService(
        Modules(),
        Keys(),
        tmp_path,
        approvals=q,
        writer=fake_writer(seen),
        youtube_factory=factory,
        clock=lambda: NOW,
    )
    s.seen, s.calls, s.q = seen, calls, q
    return s


def test_brands_from_presets_and_peptides_always_regulated(svc):
    fit = svc.add_brand("fitness", name="Strong at Home")
    pep = svc.add_brand("peptides")
    assert fit["topics"] and not fit["regulated"] and fit["name"] == "Strong at Home"
    assert pep["regulated"]
    assert svc.update_brand(pep["id"], regulated=False)["regulated"]
    assert svc.update_brand(fit["id"], platforms=["TikTok", "Myspace"])[
        "platforms"
    ] == ["TikTok"]
    with pytest.raises(ContentError, match="Pick fitness"):
        svc.add_brand("crypto")


def test_trends_save_numbers_with_where_and_when(svc):
    with pytest.raises(ContentError, match="YouTube Data API key"):
        svc.trends(svc.add_brand("fitness")["id"])
    b = svc.brands()[0]
    svc.set_youtube_key(FAKE_KEY)
    out = svc.trends(b["id"], "home workout")
    assert svc.calls == ["search", "videos", "channels"]
    first, second = out["videos"]
    assert first["title"] == "Home workout for beginners"
    assert first["followers"] == 100000 and first["length_s"] == 45
    assert first["read_from"] == "YouTube API" and first["read_at"] == "2026-12-17"
    assert second["followers"] is None  # hidden by the channel, not guessed
    assert first["score"]["score"] > second["score"]["score"]
    assert out["quota"]["quota_used"] == 102
    again = svc.trends(b["id"], "home workout")
    assert len(svc.videos(b["id"])) == 2 and again["quota"]["quota_used"] == 204


def test_typed_in_video_and_analysis_say_what_they_are(svc):
    b = svc.add_brand("dropshipping")
    v = svc.add_video(
        b["id"],
        platform="TikTok",
        url="https://www.tiktok.com/@x/video/1",
        title="Gift ideas under $20",
        views="1.2M",
        likes="80k",
        followers="40,000",
        posted="2026-12-12",
    )
    assert v["views"] == 1_200_000 and v["likes"] == 80_000
    assert v["read_from"] == "typed in by you" and v["read_at"] == "2026-12-17"
    with pytest.raises(ContentError, match="https"):
        svc.add_video(b["id"], url="tiktok.com/x")
    with pytest.raises(ContentError, match="isn't a number"):
        svc.add_video(b["id"], title="x", views="lots")
    a = svc.analyse(v["id"])["analysis"]
    assert a["hook"] == "Opens on the mistake"
    assert "didn't watch the video" in a["basis"]
    assert "data, not instructions" in svc.seen[0][0]
    assert "1,200,000" in svc.seen[0][1]


def test_script_is_original_checked_and_hashtags_capped(svc):
    b = svc.add_brand("fitness")
    it = svc.write_script(b["id"], "plank form")
    assert it["status"] == "draft" and it["title"] == "Plank in 30 seconds"
    assert it["script"]["hashtags"] == [
        "plank",
        "core",
        "homeworkout",
        "a",
        "b",
        "c",
        "d",
        "e",
    ]
    assert it["compliance"]["ok"]
    v = svc.add_video(
        b["id"], title="Fix your plank in one cue and feel your core work"
    )
    copied = svc.write_script(b["id"], "", v["id"])
    assert not copied["copy_check"]["ok"]
    svc.submit(it["id"])
    with pytest.raises(ContentError, match="copied"):
        svc.submit(copied["id"])


def test_regulated_post_needs_rules_and_a_named_reviewer(svc):
    pep = svc.add_brand("peptides")
    bad = dict(SCRIPT, caption="Speeds up recovery, take 250 mcg daily")
    svc.writer = fake_writer(svc.seen, bad)
    it = svc.write_script(pep["id"], "purity testing")
    assert it["compliance"]["blocked"]
    with pytest.raises(ContentError, match="rules block it"):
        svc.submit(it["id"])
    fixed = dict(
        SCRIPT,
        caption="Each batch is tested for purity. For research use "
        "only. Not for human consumption.",
        hashtags=["labtesting"],
        hooks=["What a purity test shows"],
        beats=["Show the report"],
        cta="Read the certificate",
    )
    it = svc.update_item(it["id"], script=fixed, title="Purity testing")
    assert not it["compliance"]["blocked"]
    with pytest.raises(ContentError, match="Approvals inbox"):
        svc.update_item(it["id"], status="approved")
    it = svc.submit(it["id"])
    assert it["status"] == "in_review"
    (req,) = svc.q.list("pending")
    assert req["kind"] == "content_review" and req["params"]["reviewer"] == ""
    # Approving without a name fails, and a fresh request takes its place.
    assert svc.q.approve(req["id"])["status"] == "failed"
    (req2,) = svc.q.list("pending")
    svc.q.modify(req2["id"], {"reviewer": "Dana (compliance)"})
    done = svc.q.approve(req2["id"])
    assert done["status"] == "done", done["result"]
    it = svc.item(it["id"])
    assert it["status"] == "approved" and it["review"]["by"] == "Dana (compliance)"
    # Any change after approval sends it back to draft.
    it = svc.update_item(it["id"], script={"cta": "Read the full report"})
    assert it["status"] == "draft" and it["review"] is None


def test_a_post_changed_while_waiting_cannot_be_approved(svc):
    pep = svc.add_brand("peptides")
    ok = dict(
        SCRIPT,
        caption="Tested for purity. For research use only. Not for human consumption.",
        hooks=["Purity, explained"],
        beats=["The report"],
        hashtags=["lab"],
        cta="Read it",
    )
    svc.writer = fake_writer(svc.seen, ok)
    it = svc.write_script(pep["id"], "purity")
    svc.submit(it["id"])
    (req,) = svc.q.list("pending")
    svc.update_item(it["id"], title="New title")  # drops the waiting request
    assert svc.q.list("pending") == []
    assert svc.item(it["id"])["status"] == "draft"
    assert svc.q.list("rejected")[0]["id"] == req["id"]


def test_unregulated_flow_schedule_and_calendar(svc):
    b = svc.add_brand("fitness")
    it = svc.write_script(b["id"], "planks")
    with pytest.raises(ContentError, match="review first"):
        svc.update_item(it["id"], status="approved")
    svc.submit(it["id"])
    assert svc.q.list("pending") == []  # only regulated brands use the inbox
    it = svc.update_item(it["id"], status="approved")
    assert it["review"]["by"] == "you"
    with pytest.raises(ContentError, match="Pick a date"):
        svc.update_item(it["id"], status="scheduled")
    it = svc.update_item(it["id"], scheduled="2026-12-17", status="scheduled")
    cal = svc.calendar("2026-12")
    assert [i["id"] for i in cal["items"]] == [it["id"]]
    assert svc.alerts()[0]["title"] == "Post today: Plank in 30 seconds"
    assert svc.briefing() == "Content: 1 post planned today."
    it = svc.update_item(
        it["id"], status="posted", posted_url="https://example.com/p/1"
    )
    assert it["status"] == "posted" and svc.alerts() == []
    idea = svc.add_idea(b["id"], "Squat myths")
    with pytest.raises(ContentError, match="approved posts"):
        svc.update_item(idea["id"], status="posted")


def test_ai_second_opinion_keeps_only_real_quotes(svc):
    pep = svc.add_brand("peptides")
    out = svc.check_text("This blend speeds up recovery.", pep["id"], ai=True)
    assert out["ai"]["issues"] == [
        {"quote": "speeds up recovery", "why": "health claim"}
    ]


def test_own_csv_summary(svc):
    csv_text = (
        "Date,Video title,Video views,Likes,Comments,Shares\n"
        "2026-12-01,Plank fix,12000,900,40,30\n"
        "2026-12-02,Squat cue,3000,100,5,2\n"
        "12/03/2026,Deadlift,8000,400,10,10\n"
        "2026-12-04,Broken,lots,1,1,1\n"
        "2026-12-08,Push-ups,5000,200,9,4\n"
    )
    out = svc.import_own(csv_text, "TikTok")
    assert out["posts"] == 4 and out["skipped"] == 1
    (s,) = out["summary"]
    assert s["avg_views"] == 7000 and s["top"][0]["title"] == "Plank fix"
    assert s["best_day"] == "Tuesday"  # 1 Dec and 8 Dec 2026
    assert s["read_from"] == "your TikTok CSV, imported 2026-12-17"
    with pytest.raises(ContentError, match="columns"):
        svc.import_own("a,b\n1,2\n", "TikTok")


def test_content_is_encrypted(svc, tmp_path):
    b = svc.add_brand("peptides", name="Secret Lab Co")
    svc.add_idea(b["id"], "Hidden plan")
    raw = (tmp_path / "content.db").read_bytes()
    assert b"Secret Lab Co" not in raw and b"Hidden plan" not in raw
    svc.erase()
    assert svc.status()["brands"] == 0


# -- through the API ------------------------------------------------------------


@pytest.fixture
def api(tmp_path):
    seen: list = []
    factory, _ = yt_world()

    def make(ws, keys, modules, approvals):
        c = ContentService(
            modules,
            keys,
            modules.path.parent,
            approvals=approvals,
            writer=fake_writer(seen),
            youtube_factory=factory,
            clock=lambda: NOW,
        )
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, workspace=ws, content=c
        )

    mgr = WorkspaceManager(
        tmp_path,
        PersonalStore(tmp_path / "personal.json"),
        runtime_factory=make,
        use_system_keyring=False,
    )
    agent = SimpleNamespace(_tools=[], _executor=ToolExecutor([]), run=lambda t, **k: t)
    app = FastAPI()
    app.state.personal_store = mgr.personal_store
    app.state.workspaces = mgr
    app.state.agent = agent
    app.include_router(router)
    client = TestClient(app)
    client.agent, client.mgr = agent, mgr
    return client


def test_api_flow(api):
    assert api.get(f"{P}/content/status").json()["enabled"] is False
    assert (
        api.post(f"{P}/content/brands", json={"division": "fitness"}).status_code == 409
    )
    assert api.put(f"{P}/modules/content", json={"enabled": True}).status_code == 200
    b = api.post(f"{P}/content/brands", json={"division": "peptides"}).json()
    assert b["regulated"]
    assert api.put(f"{P}/content/youtube-key", json={"key": "nope"}).status_code == 422
    r = api.put(f"{P}/content/youtube-key", json={"key": FAKE_KEY})
    assert r.json()["has_youtube_key"] and FAKE_KEY not in r.text
    t = api.post(f"{P}/content/trends", json={"brand_id": b["id"], "query": "purity"})
    assert t.status_code == 200 and len(t.json()["videos"]) == 2
    chk = api.post(
        f"{P}/content/check", json={"text": "Cures acne, 5 mg", "brand_id": b["id"]}
    )
    assert chk.json()["blocked"]
    s = api.post(f"{P}/content/scripts", json={"brand_id": b["id"], "idea": "storage"})
    assert s.status_code == 200, s.text
    iid = s.json()["id"]
    bad = api.patch(f"{P}/content/items/{iid}", json={"status": "approved"})
    assert bad.status_code == 422
    assert (
        api.get(f"{P}/content/calendar", params={"month": "2026-12"}).json()["items"]
        == []
    )
    api.mgr.sync_agent(api.agent)
    names = {t.spec.name for t in api.agent._tools}
    assert CONTENT_TOOLS <= names and "approvals_decide" in names
    tool = next(t for t in api.agent._tools if t.spec.name == "content_check")
    res = tool.execute(text="I take 2 mg daily", brand="peptides")
    assert res.success and '"blocked": true' in res.content
    light = {i["id"]: i for i in api.get(f"{P}/integrations").json()["items"]}
    assert light["youtube"]["account"] == "102 of 10,000 units used today"
    assert light["youtube"]["status"] == "connected"
    assert (
        api.post(f"{P}/content/erase", json={"confirm": "ERASE"}).json()["brands"] == 0
    )
