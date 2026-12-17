"""Model routing, the cost ledger and budgets (ADR 0014)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.core.types import Message, Role
from openjarvis.engine._stubs import InferenceEngine, StreamChunk
from openjarvis.modules.model_router import ModelRouter
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router as personal_router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor

P = "/v1/personal"


class FakeEngine(InferenceEngine):
    engine_id = "fake"

    def __init__(self, usage: bool = True) -> None:
        self.calls: list[str] = []
        self.usage = usage

    def generate(self, messages, *, model="", temperature=0.7, max_tokens=1024, **kw):
        self.calls.append(model)
        out = {"content": "x" * 400, "model": model}
        if self.usage:
            out["usage"] = {
                "prompt_tokens": 100_000,
                "completion_tokens": 10_000,
                "total_tokens": 110_000,
            }
        return out

    async def stream(self, messages, *, model="", **kw):
        self.calls.append(model)
        for t in ("Hello ", "there"):
            yield t

    async def stream_full(self, messages, *, model="", **kw):
        self.calls.append(model)
        yield StreamChunk(content="a" * 4000)
        yield StreamChunk(finish_reason="stop")

    def list_models(self):
        return ["qwen3:8b", "claude-sonnet-5-5"]

    def health(self):
        return True


def say(text: str) -> list[Message]:
    return [
        Message(role=Role.SYSTEM, content="You are Alfred."),
        Message(role=Role.USER, content=text),
    ]


@pytest.fixture
def clock():
    return {"t": datetime(2026, 12, 17, 10, 0)}


@pytest.fixture
def notes():
    return []


@pytest.fixture
def router(tmp_path, clock, notes):
    r = ModelRouter(tmp_path, clock=lambda: clock["t"], notify=notes.append)
    return r


def test_tasks_pick_the_model(router):
    eng = FakeEngine()
    router.install(eng)
    router.install(eng)  # idempotent
    eng.generate(say("hi"), model="claude-sonnet-5-5")
    eng.generate(
        say("Write a deep research report on the pet supplies market"),
        model="claude-sonnet-5-5",
    )
    eng.generate(
        say("What should I do about the late orders today?"), model="claude-opus-5-5"
    )
    eng.generate(say("hi"), model="qwen3:8b")  # local: untouched, not kept
    assert eng.calls == [
        "claude-haiku-5-5",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "qwen3:8b",
    ]
    rows = router.entries()
    assert [r["task"] for r in rows] == ["quick", "deep", "chat"]
    assert rows[1]["cost"] == pytest.approx(0.6)  # 100k in, 10k out at Opus prices
    assert rows[0]["requested"] == "claude-sonnet-5-5"


def test_routing_off_keeps_the_owners_pick(router):
    router.set_settings(enabled=False)
    eng = FakeEngine()
    router.install(eng)
    eng.generate(say("hi"), model="claude-sonnet-5-5")
    assert eng.calls == ["claude-sonnet-5-5"]


def test_settings_are_checked(router):
    with pytest.raises(ValueError):
        router.set_settings(chat="qwen3:8b")
    with pytest.raises(ValueError):
        router.set_settings(fallback="claude-haiku-5-5")
    with pytest.raises(ValueError):
        router.set_settings(daily_usd=-1)
    with pytest.raises(ValueError):
        router.set_settings(warn_pct=100)


def test_warn_at_80_then_block_at_100(router, notes):
    router.set_settings(daily_usd=1.0, monthly_usd=100.0)
    eng = FakeEngine()
    router.install(eng)
    # Sonnet: 100k in + 10k out = $0.30 a call.
    for _ in range(3):
        eng.generate(say("tell me about my week"), model="claude-sonnet-5-5")
    assert [n["id"] for n in notes] == ["budget:today:2026-12-17:80"]
    eng.generate(say("tell me about my week"), model="claude-sonnet-5-5")
    assert notes[-1]["id"] == "budget:today:2026-12-17:100"
    assert "paused" in notes[-1]["body"]
    before = len(eng.calls)
    out = eng.generate(say("and now?"), model="claude-sonnet-5-5")
    assert len(eng.calls) == before  # nothing sent to the cloud
    assert "reached today's AI budget ($1.00)" in out["content"]
    assert router.status()["over"] == "daily"
    router.allow_today()
    eng.generate(say("and now?"), model="claude-sonnet-5-5")
    assert len(eng.calls) == before + 1


def test_over_budget_uses_the_local_fallback(router, clock):
    router.set_settings(daily_usd=0.5, fallback="qwen3:8b")
    eng = FakeEngine()
    router.install(eng)
    eng.generate(say("tell me about my week"), model="claude-sonnet-5-5")
    eng.generate(say("tell me about my week"), model="claude-sonnet-5-5")
    eng.generate(say("tell me about my week"), model="claude-sonnet-5-5")
    assert eng.calls[-1] == "qwen3:8b"
    assert (
        router.entries()[-1]["task"] == "fallback" and router.entries()[-1]["cost"] == 0
    )
    clock["t"] = datetime(2026, 12, 18, 9, 0)  # a new day
    eng.generate(say("tell me about my week"), model="claude-sonnet-5-5")
    assert eng.calls[-1] == "claude-sonnet-5-5"


def test_streams_are_routed_and_estimated(router):
    eng = FakeEngine(usage=False)
    router.install(eng)

    async def run():
        parts = [c async for c in eng.stream(say("hello"), model="claude-sonnet-5-5")]
        chunks = [
            c
            async for c in eng.stream_full(
                say("Plan our business strategy"), model="claude-sonnet-5-5"
            )
        ]
        return parts, chunks

    parts, chunks = asyncio.run(run())
    assert "".join(parts) == "Hello there" and chunks[0].content == "a" * 4000
    rows = router.entries()
    assert [r["model"] for r in rows] == ["claude-haiku-5-5", "claude-opus-5-5"]
    assert all(r["estimated"] for r in rows)
    assert rows[1]["completion_tokens"] == 1000
    report = router.report()
    assert report["estimated_share"] == 1.0
    assert set(report["by_task"]) == {"quick", "deep"}


def test_blocked_stream_says_why(router):
    router.set_settings(daily_usd=0.0001)
    eng = FakeEngine()
    router.install(eng)
    eng.generate(say("tell me about my week"), model="claude-sonnet-5-5")

    async def run():
        return [
            c async for c in eng.stream_full(say("more"), model="claude-sonnet-5-5")
        ]

    (chunk,) = asyncio.run(run())
    assert "budget" in chunk.content and chunk.finish_reason == "stop"


def test_non_engines_are_left_alone(router):
    thing = SimpleNamespace(generate=lambda *a, **k: {"content": "ok"})
    router.install(thing)
    assert not hasattr(thing, "_jos_router")


def test_costs_routes_and_budget_notification(tmp_path):
    mgr = WorkspaceManager(
        tmp_path, PersonalStore(tmp_path / "p.json"), use_system_keyring=False
    )
    mgr.clock = lambda: datetime(2026, 12, 17, 10, 0)
    app = FastAPI()
    app.state.workspaces = mgr
    app.state.personal_store = mgr.personal_store
    eng = FakeEngine()
    app.state.engine = eng
    app.state.agent = SimpleNamespace(
        _tools=[], _executor=ToolExecutor([]), _engine=eng
    )
    app.include_router(personal_router)
    api = TestClient(app)
    data = api.get(f"{P}/costs").json()
    assert data["local_models"] == ["qwen3:8b"]
    assert data["settings"]["chat"] == "claude-sonnet-5-5"
    r = api.put(f"{P}/costs/settings", json={"daily_usd": 0.5})
    assert r.json()["settings"]["daily_usd"] == 0.5
    assert api.put(f"{P}/costs/settings", json={"chat": "llama"}).status_code == 422
    eng.generate(say("tell me about my week"), model="claude-sonnet-5-5")
    eng.generate(say("tell me about my week"), model="claude-sonnet-5-5")
    alerts = api.get(f"{P}/alerts?only_new=true").json()["alerts"]
    assert [a["title"] for a in alerts if a.get("category") == "budget"] == [
        "You've reached today's AI budget"
    ]
    assert api.get(f"{P}/costs").json()["status"]["over"] == "daily"
    assert api.post(f"{P}/costs/allow-today").json()["allowed_today"] is True
    # The weekly review mentions what AI cost.
    assert "$0.60 on AI this week" in mgr.router.week_text(mgr.clock())
