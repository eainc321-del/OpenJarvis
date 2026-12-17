"""The "Hey Alfred" listener and the server routes that coordinate it."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.personal.wake_routes import WakeHub, events
from openjarvis.wake import startup
from openjarvis.wake.detector import _ALFRED, sensitivity_to_threshold
from openjarvis.wake.service import WakeService


@pytest.fixture
def app(tmp_path):
    app = FastAPI()
    app.state.personal_store = PersonalStore(tmp_path / "personal.json")
    app.include_router(router)
    return app


@pytest.fixture
def client(app):
    return TestClient(app)


def test_state_defaults_to_alfred_listening(client):
    state = client.get("/v1/personal/wake/state").json()
    assert state["enabled"] is True
    assert state["assistant_name"] == "Alfred"
    assert state["busy"] is False
    assert state["listener_running"] is False

    client.post("/v1/personal/wake/heartbeat")
    assert client.get("/v1/personal/wake/state").json()["listener_running"] is True


def test_wake_word_follows_settings(client):
    settings = client.get("/v1/personal/settings").json()["settings"]
    settings["voice"]["wake_word"] = False
    client.put("/v1/personal/settings", json=settings)
    assert client.get("/v1/personal/wake/state").json()["enabled"] is False

    settings["voice"].update(wake_word=True, enabled=False)
    client.put("/v1/personal/settings", json=settings)
    assert client.get("/v1/personal/wake/state").json()["enabled"] is False


def test_busy_while_talking(client):
    client.put("/v1/personal/wake/busy", json={"busy": True})
    assert client.get("/v1/personal/wake/state").json()["busy"] is True
    client.put("/v1/personal/wake/busy", json={"busy": False})
    assert client.get("/v1/personal/wake/state").json()["busy"] is False


def test_trigger_reaches_open_windows(app, client):
    assert client.post("/v1/personal/wake/trigger").json() == {"delivered": 0}

    hub = WakeHub()
    app.state.wake_hub = hub

    async def scenario():
        class FakeRequest:
            def __init__(self):
                self.app = app

            async def is_disconnected(self):
                return False

        response = await events(FakeRequest())
        stream = response.body_iterator
        assert (await anext(stream)).startswith(": connected")
        assert hub.publish("wake") == 1
        chunk = await anext(stream)
        assert chunk.startswith("event: wake\n")
        await stream.aclose()
        assert hub.windows == set()

    asyncio.run(scenario())


def test_sensitivity_maps_to_threshold():
    assert sensitivity_to_threshold(0) == 0.8
    assert sensitivity_to_threshold(0.5) == 0.5
    assert sensitivity_to_threshold(1) == 0.2
    assert sensitivity_to_threshold(7) == 0.2


@pytest.mark.parametrize(
    "text,ok",
    [
        ("Hey Alfred.", True),
        ("hey, alfred!", True),
        ("Hey Al Fred", True),
        ("Hey Alex.", False),
        ("I'll fetch it", False),
        ("Hey Alfredo", False),
        ("Hey Alfie", False),
    ],
)
def test_double_check_spellings(text, ok):
    assert bool(_ALFRED.search(text)) is ok


class _Detector:
    def __init__(self, scores):
        self.scores = list(scores)

    def __call__(self, chunk):
        return self.scores.pop(0)

    def recent_audio(self, seconds=2.2):
        return np.zeros(16000, np.int16)

    def reset(self):
        pass


class _Verifier:
    def __init__(self, answer):
        self.answer = answer
        self.calls = 0

    def check(self, audio):
        self.calls += 1
        return self.answer, "text"


def _service(scores, answer, settle=0):
    woke = []
    s = WakeService(
        detector=_Detector(scores),
        verifier=_Verifier(answer),
        on_wake=lambda: woke.append(1),
        chime=False,
        settle_chunks=settle,
    )
    s.wake = lambda: woke.append(1)  # no thread in tests
    return s, woke


CHUNK = np.zeros(1280, np.int16)


def test_wakes_when_score_and_check_agree():
    s, woke = _service([0.1, 0.8], True)
    assert s.process(CHUNK) is False
    assert s.process(CHUNK) is True
    assert woke == [1]


def test_waits_for_the_whole_name_before_checking():
    s, woke = _service([0.9, 0.2, 0.3, 0.1], True, settle=3)
    assert [s.process(CHUNK) for _ in range(4)] == [False, False, False, True]
    assert s.verifier.calls == 1
    assert woke == [1]


def test_double_check_vetoes_a_doubtful_score():
    s, woke = _service([0.8], False)
    assert s.process(CHUNK) is False
    assert woke == []


def test_double_check_vetoes_even_a_confident_score():
    s, woke = _service([0.99], False)
    assert s.process(CHUNK) is False
    assert woke == []


def test_score_decides_when_double_check_unavailable():
    s, woke = _service([0.9], None)
    assert s.process(CHUNK) is True


def test_no_waking_while_paused_busy_or_off():
    for attr, value in (("paused", True), ("busy", True), ("enabled", False)):
        s, woke = _service([0.99], True)
        setattr(s.state, attr, value)
        assert s.process(CHUNK) is False
        assert woke == []
        assert s.verifier.calls == 0


def test_cooldown_after_waking():
    s, woke = _service([0.9, 0.9], True)
    assert s.process(CHUNK) is True
    assert s.process(CHUNK) is False
    assert woke == [1]


def test_startup_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(startup, "startup_file", lambda: tmp_path / "entry")
    path = startup.install()
    text = path.read_text()
    assert "-m" in text and "openjarvis.wake" in text
    assert startup.uninstall() is True
    assert startup.uninstall() is False


def test_windows_startup_runs_hidden():
    text = startup.startup_contents(home=r"C:\Users\me\.openjarvis", system="windows")
    assert 'sh.Run """' in text and ", 0, False" in text  # window style 0: hidden
    assert "OPENJARVIS_HOME" in text


def test_wake_up_opens_app_when_no_window(monkeypatch):
    from openjarvis.wake import launcher

    opened = []
    monkeypatch.setattr(launcher, "start_server", lambda: True)
    monkeypatch.setattr(launcher, "open_app", opened.append)
    with patch.object(launcher, "_request", return_value={"delivered": 0}):
        launcher.wake_up("Alfred")
    assert opened and opened[0].endswith("/chat?talk=1&greet=1")

    focused = []
    monkeypatch.setattr(
        launcher, "focus_window", lambda name: focused.append(name) or True
    )
    opened.clear()
    with patch.object(launcher, "_request", return_value={"delivered": 1}):
        launcher.wake_up("Alfred")
    assert opened == [] and focused == ["Alfred"]
