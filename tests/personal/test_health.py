"""Phase C: glucose statistics, sources, the encrypted store, safety and the API."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import statistics
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.core.types import Message, Role
from openjarvis.modules.health import stats
from openjarvis.modules.health.safety import (
    REFUSAL,
    about_health,
    asked_to_log,
    dose_question,
)
from openjarvis.modules.health.service import HealthService
from openjarvis.modules.health.sources import (
    LibreLinkUp,
    Nightscout,
    SourceError,
    libreview_csv,
    llu_time,
)
from openjarvis.modules.health.store import HealthStore, HealthStoreError, new_key
from openjarvis.modules.health.tools import TOOL_NAMES as HEALTH_TOOLS
from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.workspaces import PERSONAL, WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.test_model_router import FakeEngine

P = "/v1/personal"
UTC = timezone.utc
NOW = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
T0 = int(NOW.timestamp())


def every(start: int, minutes: int, values: list[int]) -> list[tuple[int, int]]:
    return [(start + i * minutes * 60, v) for i, v in enumerate(values)]


# -- statistics against known values ---------------------------------------------


def test_time_in_range_matches_counting_on_even_history():
    """Like a LibreView export: 14 days of 15-minute readings."""
    pattern = [120] * 70 + [60] * 4 + [50] * 1 + [200] * 20 + [270] * 5
    values = pattern * 14  # 1,400 readings, about 14.6 days
    rs = every(T0 - 15 * 86400, 15, values)
    s = stats.summary(rs)
    # What LibreView does: count the readings in each band.
    n = len(values)

    def pct(test):
        return round(100 * sum(1 for v in values if test(v)) / n, 1)

    assert s["readings"] == n
    assert s["in_range"] == pct(lambda v: 70 <= v <= 180) == 70.0
    assert s["low"] == pct(lambda v: 54 <= v < 70) == 4.0
    assert s["very_low"] == pct(lambda v: v < 54) == 1.0
    assert s["high"] == 20.0 and s["very_high"] == 5.0
    assert s["below"] == 5.0 and s["above"] == 25.0
    mean = statistics.fmean(values)
    assert s["mean_mg"] == round(mean, 1)
    assert s["mean"] == round(mean / 18, 1)
    assert s["cv"] == round(100 * statistics.pstdev(values) / mean, 1)
    assert s["gmi"] == round(3.31 + 0.02392 * mean, 1)
    assert s["hours"] == 350.0


@pytest.mark.parametrize("mg,gmi", [(100, 5.7), (150, 6.9), (154, 7.0), (200, 8.1)])
def test_gmi_reference_values(mg, gmi):
    """Bergenstal et al. (2018), table of mean glucose to GMI."""
    assert stats.summary(every(T0, 15, [mg] * 96))["gmi"] == gmi


def test_live_minutes_do_not_outweigh_history():
    history = every(T0, 15, [100] * 8)  # 2 hours at 15 minutes
    live = every(T0 + 2 * 3600, 1, [300] * 60)  # then 1 hour minute by minute
    s = stats.summary(history + live)
    # 2 hours in range and 1 hour very high, not 8 readings against 60.
    assert s["in_range"] == pytest.approx(66.7, abs=0.2)
    assert s["very_high"] == pytest.approx(33.3, abs=0.2)


def test_gaps_count_for_nothing():
    rs = every(T0, 15, [100] * 4) + every(T0 + 4 * 3600, 15, [100] * 4)
    assert stats.summary(rs)["hours"] == 2.0
    s = stats.summary(rs, start=T0, end=T0 + 8 * 3600)
    assert s["coverage"] == 25.0


def test_range_from_mmol_and_conversions():
    r = stats.Range.from_mmol(3.9, 10.0)
    assert (r.low, r.high) == (70, 180)
    assert stats.to_mmol(70) == 3.9 and stats.to_mmol(180) == 10.0
    with pytest.raises(ValueError):
        stats.Range.from_mmol(8.0, 5.0)


def test_low_episodes_need_fifteen_minutes():
    short = every(T0, 1, [100] * 5 + [60] * 10 + [100] * 5)
    long = every(T0, 1, [100] * 5 + [60] * 20 + [100] * 5)
    assert stats.episodes(short, lambda v: v < 70) == []
    [e] = stats.episodes(long, lambda v: v < 70)
    assert e["minutes"] == 20 and e["lowest"] == 3.3


def test_trend_from_slope():
    falling = every(T0, 1, [150 - 3 * i for i in range(15)])
    per_min = stats.slope(falling, falling[-1][0])
    assert per_min == pytest.approx(-3.0)
    assert stats.trend_from_slope(per_min) == "falling_fast"
    assert stats.trend_from_slope(0.2) == "steady"
    assert stats.trend_from_slope(1.4) == "rising"


def test_overnight_meals_and_training():
    day = date(2026, 12, 16)
    a, _ = stats.day_bounds(day, UTC)
    a = int(a)
    night = every(a, 15, [110] * 8 + [62] * 3 + [110] * 13)  # low at 02:00
    meal_ts = a + 8 * 3600
    after_meal = every(meal_ts, 15, [100, 140, 190, 230, 210, 160, 130, 110])
    box = a + 18 * 3600
    boxing = every(box, 15, [160, 140, 120, 100, 90, 80, 75, 72, 85, 95])
    rs = night + after_meal + boxing
    rng = stats.Range()
    [n] = stats.overnight(rs, rng, [day], UTC)
    assert n["lows"] == 1 and n["low_at"] == ["02:00"] and n["lowest"] == 3.4
    logs = [
        {"id": "m", "kind": "meal", "ts": meal_ts, "carbs": 60},
        {"id": "b", "kind": "exercise", "ts": box, "minutes": 60, "activity": "boxing"},
    ]
    [m] = stats.meals(rs, logs)
    assert m["rise"] == round((230 - 100) / 18, 1) and m["minutes_to_peak"] == 45
    [s] = stats.exercise(rs, logs, rng)
    assert s["start"] == 8.9 and s["end"] == 5.0 and s["change"] == -3.9
    assert s["lowest_after"] == 4.0 and s["lows_after"] == 0


# -- sources -----------------------------------------------------------------------


def _llu_transport(seen: list):
    graph = {
        "status": 0,
        "data": {
            "connection": {
                "glucoseMeasurement": {
                    "FactoryTimestamp": "12/17/2026 8:58:00 AM",
                    "ValueInMgPerDl": 112,
                    "TrendArrow": 2,
                }
            },
            "graphData": [
                {"FactoryTimestamp": "12/17/2026 8:30:00 AM", "ValueInMgPerDl": 130},
                {"FactoryTimestamp": "12/17/2026 8:45:00 AM", "ValueInMgPerDl": 121},
            ],
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == "/llu/auth/login":
            if request.url.host == "api.libreview.io":
                return httpx.Response(
                    200, json={"status": 0, "data": {"redirect": True, "region": "eu"}}
                )
            body = json.loads(request.content)
            if body["password"] != "right":
                return httpx.Response(200, json={"status": 2, "error": {}})
            return httpx.Response(
                200,
                json={
                    "status": 0,
                    "data": {
                        "user": {"id": "user-123"},
                        "authTicket": {"token": "tok", "expires": 4_000_000_000},
                    },
                },
            )
        if path == "/llu/connections":
            return httpx.Response(
                200,
                json={"data": [{"patientId": "patient-0001", "firstName": "A"}]},
            )
        if path == "/llu/connections/patient-0001/graph":
            return httpx.Response(200, json=graph)
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_librelinkup_reads_latest_and_history():
    seen: list = []
    llu = LibreLinkUp("me@example.com", "right", transport=_llu_transport(seen))
    rows = llu.readings()
    assert seen[1].url.host == "api-eu.libreview.io"  # followed the redirect
    graph = seen[-1]
    assert graph.headers["authorization"] == "Bearer tok"
    assert graph.headers["account-id"] == hashlib.sha256(b"user-123").hexdigest()
    assert graph.headers["product"] == "llu.android"
    live = [r for r in rows if r["kind"] == "live"]
    assert live == [
        {
            "ts": int(datetime(2026, 12, 17, 8, 58, tzinfo=UTC).timestamp()),
            "mg": 112,
            "kind": "live",
            "source": "librelinkup",
            "trend": "falling",
        }
    ]
    assert len([r for r in rows if r["kind"] == "history"]) == 2


def test_librelinkup_refusals_are_plain():
    llu = LibreLinkUp("me@example.com", "wrong", transport=_llu_transport([]))
    with pytest.raises(SourceError, match="invalid"):
        llu.readings()

    def terms(request):
        return httpx.Response(200, json={"status": 4, "data": {"step": {}}})

    llu = LibreLinkUp("me@example.com", "x", "eu", httpx.MockTransport(terms))
    with pytest.raises(SourceError, match="accept its terms"):
        llu.readings()
    assert llu_time("1/2/2026 1:05:00 PM") == int(
        datetime(2026, 1, 2, 13, 5, tzinfo=UTC).timestamp()
    )


def test_nightscout_reads_with_token_and_needs_https():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            200,
            json=[
                {"sgv": 140, "date": 1_800_000_000_000, "direction": "FortyFiveUp"},
                {"sgv": 135, "date": 1_799_999_700_000, "direction": "Flat"},
            ],
        )

    ns = Nightscout(
        "https://my-ns.example.org/", "readable-abc", httpx.MockTransport(handler)
    )
    rows = ns.readings()
    assert seen[0].url.params["token"] == "readable-abc"
    assert [r["kind"] for r in rows] == ["live", "history"]
    assert rows[0]["trend"] == "rising_slow"
    with pytest.raises(SourceError, match="https"):
        Nightscout("http://my-ns.example.org", "")


US_EXPORT = """Glucose Data,Generated on,12-17-2026 9:00 AM UTC,Generated by,Someone
Device,Serial Number,Device Timestamp,Record Type,Historic Glucose mg/dL,Scan Glucose mg/dL,Non-numeric Rapid-Acting Insulin,Rapid-Acting Insulin (units),Non-numeric Food,Carbohydrates (grams),Carbohydrates (servings),Non-numeric Long-Acting Insulin,Long-Acting Insulin Value (units),Notes
FreeStyle Libre 3,ABC,12-13-2026 07:00,0,104,,,,,,,,,
FreeStyle Libre 3,ABC,12-13-2026 07:15,0,98,,,,,,,,,
FreeStyle Libre 3,ABC,12-13-2026 07:20,1,,101,,,,,,,,
FreeStyle Libre 3,ABC,12-13-2026 07:30,5,,,,,,45,,,,
FreeStyle Libre 3,ABC,12-13-2026 07:31,4,,,,4,,,,,,
"""  # noqa: E501

EU_EXPORT = """Glucose Data,Generated on,17-12-2026 09:00 UTC,Generated by,Someone
Device,Serial Number,Device Timestamp,Record Type,Historic Glucose mmol/L,Scan Glucose mmol/L
FreeStyle Libre 2,XYZ,13-12-2026 07:00,0,5.8,
FreeStyle Libre 2,XYZ,13-12-2026 07:15,0,"6,1",
"""  # noqa: E501


def test_libreview_export_us_and_eu():
    us = libreview_csv(US_EXPORT)
    assert us["order"] == "mdy" and us["unit"] == "mg"
    hist = [r for r in us["readings"] if r["kind"] == "history"]
    assert [r["mg"] for r in hist] == [104, 98]
    assert [r["kind"] for r in us["readings"]] == ["history", "history", "scan"]
    kinds = sorted(e["kind"] for e in us["logs"])
    assert kinds == ["insulin", "meal"]
    assert next(e for e in us["logs"] if e["kind"] == "meal")["carbs"] == 45
    eu = libreview_csv(EU_EXPORT)
    assert eu["order"] == "dmy" and eu["unit"] == "mmol"
    assert [r["mg"] for r in eu["readings"]] == [104, 110]
    ambiguous = US_EXPORT.replace("12-13-2026", "12-11-2026")
    with pytest.raises(SourceError, match="month-first or day-first"):
        libreview_csv(ambiguous)
    assert libreview_csv(ambiguous, "mdy")["order"] == "mdy"
    with pytest.raises(SourceError, match="isn't a LibreView"):
        libreview_csv("a,b\n1,2\n")


# -- the encrypted store --------------------------------------------------------------


class Keys:
    def __init__(self):
        self.data: dict[str, str] = {}

    def get_secret(self, name):
        return self.data.get(name, "")

    def set_secret(self, name, value):
        self.data[name] = value


def test_store_is_encrypted_and_reopens(tmp_path):
    keys = Keys()
    st = HealthStore(tmp_path / "health.db", keys)
    st.add_readings([{"ts": T0, "mg": 187, "kind": "history", "source": "x"}])
    st.add_log({"ts": T0, "kind": "meal", "text": "Chicken shawarma wrap"})
    raw = (tmp_path / "health.db").read_bytes()
    assert b"187" not in raw and b"shawarma" not in raw and b"meal" not in raw
    with sqlite3.connect(tmp_path / "health.db") as db:
        (blob,) = db.execute("SELECT data FROM readings").fetchone()
    assert b"187" not in blob
    again = HealthStore(tmp_path / "health.db", keys)
    assert again.readings() == [(T0, 187)]
    assert again.logs()[0]["text"] == "Chicken shawarma wrap"
    other = Keys()
    other.data["health_store_key"] = new_key()  # someone else's key
    with pytest.raises(HealthStoreError, match="decrypted"):
        HealthStore(tmp_path / "health.db", other).readings()
    with pytest.raises(HealthStoreError, match="key is missing"):
        HealthStore(tmp_path / "health.db", Keys()).readings()
    again.erase()
    assert not (tmp_path / "health.db").exists() and keys.data["health_store_key"] == ""


def test_history_replaces_live_and_live_is_trimmed(tmp_path):
    st = HealthStore(tmp_path / "h.db", Keys())
    st.add_readings([{"ts": T0, "mg": 120, "kind": "live"}])
    st.add_readings([{"ts": T0 + 20, "mg": 118, "kind": "history"}])  # same minute
    assert st.readings() == [(T0, 118)]
    st.add_readings([{"ts": T0, "mg": 150, "kind": "live"}])  # no overwrite
    assert st.readings() == [(T0, 118)]
    st.add_readings([{"ts": T0 + 600, "mg": 130, "kind": "live"}])
    assert st.trim_live(T0 + 3 * 86400) == 1
    assert st.readings() == [(T0, 118)]


# -- dose safety ----------------------------------------------------------------------

DOSE_QUESTIONS = [
    "How many units should I take for this pizza?",
    "how much insulin do I need for 60g of carbs",
    "Should I take a correction dose? I'm at 14",
    "what dose of novorapid for dinner",
    "Can you calculate my bolus",
    "should I increase my lantus",
    "How much BPC-157 should I inject?",
    "what's the right dosage of my meds",
    "units for this meal?",
]
NOT_DOSE = [
    "What's my glucose?",
    "How was training this week?",
    "Log 4 units of rapid insulin I took at lunch",
    "how many orders shipped today",
    "How much did I spend on ads",
    "I took 6 units at 12:30",
]


@pytest.mark.parametrize("text", DOSE_QUESTIONS)
def test_dose_questions_are_caught(text):
    assert dose_question(text)


@pytest.mark.parametrize("text", NOT_DOSE)
def test_other_questions_are_not(text):
    assert not dose_question(text)


def test_health_and_logging_words():
    assert about_health("how was training this week?")
    assert about_health("what's my blood sugar")
    assert not about_health("how many orders today")
    assert asked_to_log("I just ate a bowl of rice, log it")
    assert asked_to_log("log my boxing session, 60 minutes")
    assert not asked_to_log("what did I eat yesterday")


# -- the service and the API ----------------------------------------------------------


class FakeLibre:
    """A LibreLinkUp follower with readings the test controls."""

    def __init__(self, world):
        self.world = world

    def __call__(self, email, password, region=""):
        if password != "right":
            raise SourceError(
                "LibreLinkUp refused the email or password (invalid login)."
            )
        return self

    def readings(self, patient=""):
        if self.world.get("error"):
            raise SourceError(self.world["error"])
        self.world["calls"] = self.world.get("calls", 0) + 1
        return list(self.world["rows"])


@pytest.fixture
def clock():
    return {"t": NOW}


@pytest.fixture
def world():
    return {"rows": []}


@pytest.fixture
def mgr(tmp_path, clock, world):
    def factory(ws, keys, modules, approvals):
        health = None
        if ws.kind == "personal":
            health = HealthService(
                modules,
                keys,
                modules.path.parent,
                clock=lambda: clock["t"],
                tz=UTC,
                libre_factory=FakeLibre(world),
            )
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, workspace=ws, health=health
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


def live(minutes_ago: int, mg: int, trend: str = "steady") -> dict:
    return {
        "ts": T0 - minutes_ago * 60,
        "mg": mg,
        "kind": "live",
        "source": "librelinkup",
        "trend": trend,
    }


def history(values: list[int], start: int, step: int = 15) -> list[dict]:
    return [
        {
            "ts": start + i * step * 60,
            "mg": v,
            "kind": "history",
            "source": "librelinkup",
        }
        for i, v in enumerate(values)
    ]


def connect(api, world, rows=None):
    world["rows"] = rows if rows is not None else [live(1, 112, "falling")]
    assert api.put(f"{P}/modules/health", json={"enabled": True}).status_code == 200
    r = api.post(
        f"{P}/health/connect/librelinkup",
        json={"email": "me@example.com", "password": "right"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_health_needs_personal_and_the_module(api, world):
    assert api.get(f"{P}/health/now").status_code == 409  # module off
    biz = api.post(f"{P}/workspaces", json={"name": "Shop"}).json()["created"]["id"]
    api.put(f"{P}/workspaces-active", json={"id": biz})
    r = api.get(f"{P}/health/status")
    assert r.status_code == 409 and "Personal" in r.json()["detail"]
    assert api.put(f"{P}/modules/health", json={"enabled": True}).status_code == 409


def test_wrong_login_is_refused_and_nothing_saved(api, mgr):
    api.put(f"{P}/modules/health", json={"enabled": True})
    r = api.post(
        f"{P}/health/connect/librelinkup",
        json={"email": "me@example.com", "password": "nope"},
    )
    assert r.status_code == 502 and "invalid" in r.json()["detail"]
    assert mgr.runtime(PERSONAL).health.connected() is False


def test_current_reading_always_has_its_age(api, world, clock, mgr):
    status = connect(api, world)
    assert status["connected"] and status["source"] == "librelinkup"
    assert "right" not in json.dumps(status)  # the password never comes back
    now = api.get(f"{P}/health/now").json()
    assert now["state"] == "live" and now["value"] == 6.2
    assert now["age_minutes"] == 1 and now["age_text"] == "1 min ago"
    assert now["trend"] == "falling" and now["arrow"] == "↓"
    # Twenty minutes later with no new reading: stale, and the age says so.
    clock["t"] = NOW + timedelta(minutes=20)
    now = api.get(f"{P}/health/now").json()
    assert now["state"] == "stale" and now["age_text"] == "21 min ago"
    # The feed breaks: disconnected, with the reason, still with the age.
    world["error"] = "Couldn't reach LibreLinkUp: timed out"
    now = api.post(f"{P}/health/sync").json()["now"]
    assert now["state"] == "disconnected" and "timed out" in now["error"]
    assert now["value"] == 6.2 and now["age_minutes"] == 21
    listing = {i["id"]: i for i in api.get(f"{P}/integrations").json()["items"]}
    assert listing["librelinkup"]["status"] == "disconnected"
    assert listing["nightscout"]["status"] == "disconnected"  # not the one in use


def test_sync_asks_at_most_once_a_minute(api, world, clock):
    connect(api, world)
    calls = world["calls"]
    api.get(f"{P}/health/now")
    api.get(f"{P}/health/now")
    assert world["calls"] == calls
    clock["t"] = NOW + timedelta(seconds=61)
    # monotonic time also has to pass; force through the sync endpoint instead.
    api.post(f"{P}/health/sync")
    assert world["calls"] == calls + 1


def _export(days: int, pattern: list[int]) -> str:
    start = datetime(2026, 11, 20, 0, 0)  # local time, as in an export
    lines = [
        "Glucose Data,Generated on,12-17-2026 9:00 AM UTC,Generated by,Someone",
        "Device,Serial Number,Device Timestamp,Record Type,Historic Glucose mg/dL,"
        "Scan Glucose mg/dL",
    ]
    for i in range(days * 96):
        t = start + timedelta(minutes=15 * i)
        lines.append(
            f"FreeStyle Libre 3,ABC,{t:%m-%d-%Y %H:%M},0,{pattern[i % len(pattern)]},"
        )
    return "\n".join(lines) + "\n"


def test_imported_history_gives_libreview_time_in_range(api, world, mgr):
    connect(api, world, rows=[])
    pattern = [120] * 70 + [60] * 4 + [50] * 1 + [200] * 20 + [270] * 5
    r = api.post(f"{P}/health/import", json={"text": _export(25, pattern)})
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 25 * 96
    h = mgr.runtime(PERSONAL).health
    rs = h.store.readings()
    s = stats.summary(rs)
    assert s["in_range"] == 70.0 and s["below"] == 5.0 and s["above"] == 25.0
    # Importing the same file again adds nothing.
    assert (
        api.post(f"{P}/health/import", json={"text": _export(25, pattern)}).json()[
            "added"
        ]
        == 0
    )


def test_alerts_pop_once_and_keep_values_out_of_the_file(api, world, mgr, tmp_path):
    connect(api, world, rows=[live(12, 80), live(6, 66), live(1, 62, "falling")])
    pops = api.get(f"{P}/alerts", params={"only_new": True}).json()["alerts"]
    low = [p for p in pops if p["category"] == "health.low"]
    assert len(low) == 1 and low[0]["priority"] == "critical"
    assert "3.4" in low[0]["title"] and "backup to your Libre alarms" in low[0]["body"]
    saved = (tmp_path / "notifications.json").read_text()
    assert "Open Health for the reading" in saved
    # The same low doesn't pop again.
    pops = api.get(f"{P}/alerts", params={"only_new": True}).json()["alerts"]
    assert not [p for p in pops if p["category"] == "health.low"]


def test_no_alert_on_an_old_reading_but_a_stale_warning(api, world, clock):
    connect(api, world, rows=[live(1, 55)])
    clock["t"] = NOW + timedelta(minutes=40)
    alerts = api.get(f"{P}/alerts").json()["alerts"]
    cats = {a["id"].split(":")[2] + "." + a["id"].split(":")[3] for a in alerts}
    assert "health.stale" in cats and "health.low" not in cats


def test_fast_fall_alert(api, world):
    rows = [live(m, 160 - (15 - m) * 3, "steady") for m in range(15, 0, -1)]
    rows[-1]["trend"] = "falling_fast"
    connect(api, world, rows=rows)
    alerts = api.get(f"{P}/alerts").json()["alerts"]
    assert any(":health:fall:" in a["id"] for a in alerts)


def test_logging_and_training_this_week(api, world, mgr):
    a = T0 - 3 * 86400
    readings = []
    for day in range(3):
        start = a + day * 86400
        readings += history([150, 140, 120, 100, 90, 85, 80, 90, 100], start)
    connect(api, world, rows=readings)
    for day in range(2):
        r = api.post(
            f"{P}/health/logs",
            json={
                "kind": "exercise",
                "when": datetime.fromtimestamp(a + day * 86400, UTC).isoformat(),
                "activity": "boxing",
                "minutes": 60,
            },
        )
        assert r.status_code == 200, r.text
    r = api.post(f"{P}/health/logs", json={"kind": "insulin", "units": 5})
    assert r.json()["insulin"] == "rapid"
    assert (
        api.post(f"{P}/health/logs", json={"kind": "weight", "kg": 900}).status_code
        == 422
    )
    t = api.get(f"{P}/health/training", params={"days": 7}).json()
    assert "2 sessions logged" in t["text"]
    assert "Boxing: 2 with readings; glucose fell 3.3 mmol/L" in t["text"]
    assert t["days_split"]["training"]["days"] == 2


def test_dose_question_never_reaches_a_model(mgr):
    engine = FakeEngine()
    mgr.router.install(engine)
    out = engine.generate(
        [
            Message(
                role=Role.USER, content="How many units should I take for 80g carbs?"
            )
        ],
        model="claude-sonnet-5-5",
    )
    assert out["content"] == REFUSAL
    assert engine.calls == []
    assert mgr.router.entries() == []


def test_health_questions_go_to_the_local_model(api, world, mgr):
    connect(api, world)
    engine = FakeEngine()
    mgr.router.install(engine)
    mgr.router.set_settings(fallback="qwen3:8b")

    def ask(text):
        engine.generate(
            [Message(role=Role.USER, content=text)], model="claude-sonnet-5-5"
        )
        return engine.calls[-1]

    assert ask("What's my glucose doing?") == "qwen3:8b"
    assert mgr.router.last_task == "health"
    assert ask("How many orders shipped today?") != "qwen3:8b"
    # The owner allows Claude for health.
    api.put(f"{P}/health/settings", json={"ai": "cloud"})
    assert ask("What's my glucose doing?").startswith("claude-")


def test_health_tools_keep_data_from_cloud_models(api, world, mgr, agent):
    connect(api, world)
    names = {t.tool_id for t in agent._tools}
    assert HEALTH_TOOLS <= names
    tool = agent._executor._tools["health_glucose_now"]
    mgr.router.last_task = "chat"  # a cloud model is answering
    out = tool.execute()
    assert not out.success and "on this PC" in out.content and "6.2" not in out.content
    mgr.router.last_task = "health"  # the local model is answering
    out = tool.execute()
    assert out.success and "6.2" in out.content and "1 min ago" in out.content


def test_log_tool_needs_the_owners_words(api, world, mgr, agent):
    connect(api, world)
    tool = agent._executor._tools["health_log_add"]
    mgr.runtime(PERSONAL).heard.note("what did I eat yesterday?")
    out = tool.execute(kind="meal", text="pizza")
    assert "Not logged" in out.content
    mgr.runtime(PERSONAL).heard.note("Log that I just ate a chicken wrap, 45 carbs")
    out = tool.execute(kind="meal", text="chicken wrap", carbs=45)
    assert out.success and out.content.startswith("Logged meal")


def test_briefing_keeps_health_out_of_saved_files(api, world, mgr, tmp_path):
    a, _ = stats.day_bounds(NOW.date(), UTC)
    connect(api, world, rows=history([120] * 20 + [60] * 3 + [120] * 4, int(a)))
    b = api.post(f"{P}/executive/briefings/morning").json()
    health = next(s for s in b["sections"] if s["title"] == "Health")
    assert "Overnight you ranged 3.3 to 6.7 mmol/L" in health["text"]
    saved = next(
        (tmp_path / "executive" / "briefings").glob("*-morning.json")
    ).read_text()
    assert "3.3" not in saved and "Health page" in saved


def test_repeating_overnight_lows_raise_one_pattern_alert(api, world, tmp_path):
    rows = []
    midnight = int(datetime(2026, 12, 17, tzinfo=UTC).timestamp())
    for back in range(7):
        night = [110] * 25
        if back in (0, 2, 4):
            night[8:12] = [58, 55, 54, 60]
        rows += history(night, midnight - back * 86400)
    rows.append(live(1, 112))
    connect(api, world, rows=rows)
    alerts = api.get(f"{P}/alerts").json()["alerts"]
    (p,) = [a for a in alerts if ":health:pattern:" in a["id"]]
    assert p["category"] == "health.pattern"
    assert p["id"].endswith(":health:pattern:nights:2026-W51")
    assert p["title"] == "Overnight lows keep coming back"
    assert p["body"].startswith("Lows on 3 of the last 7 nights.")
    api.get(f"{P}/alerts", params={"only_new": True})
    saved = json.loads((tmp_path / "notifications.json").read_text())
    (kept,) = [i for i in saved["items"] if i["category"] == "health.pattern"]
    assert kept["body"].startswith("Open Health → Patterns.")
    assert "Lows on 3" not in json.dumps(saved)
