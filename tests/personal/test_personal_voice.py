"""The owner's voice and personality settings reach the speech routes."""

from __future__ import annotations

import os
import stat
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.personal.models import BUTLER_VOICE_ID, AssistantSettings
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.personal.voice import system_prompt, tts_preferences
from openjarvis.server.api_routes import speech_router
from openjarvis.speech.tts import TTSResult


@pytest.fixture
def store(tmp_path):
    return PersonalStore(tmp_path / "personal.json")


@pytest.fixture
def app(store, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    app = FastAPI()
    app.state.personal_store = store
    app.include_router(router)
    app.include_router(speech_router)
    yield app
    if getattr(app.state, "elevenlabs_key_from_store", False):
        os.environ.pop("ELEVENLABS_API_KEY", None)


@pytest.fixture
def client(app):
    return TestClient(app)


def _save(client, change):
    settings = client.get("/v1/personal/settings").json()["settings"]
    change(settings)
    assert client.put("/v1/personal/settings", json=settings).status_code == 200


def _tts(backend_id, audio=b"RIFF"):
    backend = MagicMock()
    backend.backend_id = backend_id
    backend.health.return_value = True
    backend.synthesize.return_value = TTSResult(
        audio=audio, format="wav", voice_id="v", sample_rate=24000
    )
    return backend


def test_default_voice_is_the_butler_on_elevenlabs(app):
    backend, voice_id, speed, local_only = tts_preferences(
        app, "kokoro", "bm_george", 1.0
    )
    assert (backend, voice_id, speed, local_only) == (
        "elevenlabs",
        BUTLER_VOICE_ID,
        1.0,
        False,
    )


def test_auto_falls_back_to_config(app, client):
    def change(s):
        s["voice"]["tts_backend"] = "auto"
        s["voice"]["voice_id"] = ""

    _save(client, change)
    assert tts_preferences(app, "kokoro", "bm_lewis", 1.1) == (
        "kokoro",
        "bm_lewis",
        1.1,
        False,
    )


def test_local_only_privacy_keeps_voice_on_this_computer(app, client):
    _save(client, lambda s: s["privacy"].update(data_retention="local_only"))
    backend, voice_id, _, local_only = tts_preferences(app, "kokoro", "", 1.0)
    # The ElevenLabs voice ID means nothing to the local voice, so it's dropped.
    assert (backend, voice_id, local_only) == ("kokoro", "", True)


def test_synthesis_uses_saved_voice_and_switches_when_settings_change(client):
    eleven, kokoro = _tts("elevenlabs"), _tts("kokoro")
    picks = []

    def discover(preferred, attempted=None):
        picks.append((preferred, attempted))
        return eleven if preferred == "elevenlabs" else kokoro

    with patch(
        "openjarvis.speech._tts_discovery.get_tts_backend", side_effect=discover
    ):
        response = client.post("/v1/speech/synthesize", json={"text": "Evening."})
        assert response.status_code == 200
        assert eleven.synthesize.call_args.kwargs["voice_id"] == BUTLER_VOICE_ID

        _save(client, lambda s: s["voice"].update(tts_backend="kokoro", voice_id=""))
        client.post("/v1/speech/synthesize", json={"text": "Evening."})
        assert kokoro.synthesize.call_args.kwargs["voice_id"] == "bm_george"

    assert [p for p, _ in picks] == ["elevenlabs", "kokoro"]


def test_cloud_voice_failure_falls_back_to_the_local_voice(client):
    eleven, kokoro = _tts("elevenlabs"), _tts("kokoro", audio=b"local")
    eleven.synthesize.side_effect = RuntimeError("ElevenLabs request failed")

    def discover(preferred, attempted=None):
        return eleven if preferred == "elevenlabs" else kokoro

    with patch(
        "openjarvis.speech._tts_discovery.get_tts_backend", side_effect=discover
    ):
        response = client.post("/v1/speech/synthesize", json={"text": "Evening."})
    assert response.status_code == 200
    assert response.content == b"local"
    assert kokoro.synthesize.call_args.kwargs["voice_id"] == "bm_george"


def test_stt_backend_follows_settings(app, client):
    startup = SimpleNamespace(backend_id="faster-whisper", health=lambda: True)
    chosen = SimpleNamespace(backend_id="deepgram", health=lambda: True)
    app.state.speech_backend = startup
    assert client.get("/v1/speech/health").json()["backend"] == "faster-whisper"

    _save(client, lambda s: s["voice"].update(stt_backend="deepgram"))
    with patch(
        "openjarvis.speech._discovery.get_speech_backend", return_value=chosen
    ) as found:
        assert client.get("/v1/speech/health").json()["backend"] == "deepgram"
        assert client.get("/v1/speech/health").json()["backend"] == "deepgram"
    assert found.call_count == 1
    assert found.call_args.args[0].speech.backend == "deepgram"


def test_elevenlabs_key_is_saved_privately_and_never_returned(app, client, store):
    assert client.get("/v1/personal/voice/elevenlabs").json() == {
        "configured": False,
        "from_environment": False,
    }
    r = client.put("/v1/personal/voice/elevenlabs", json={"api_key": " sk_test1 "})
    assert r.json() == {"configured": True, "from_environment": False}
    assert "sk_test1" not in r.text
    assert os.environ["ELEVENLABS_API_KEY"] == "sk_test1"
    assert store.get_secret("elevenlabs_api_key") == "sk_test1"
    assert "sk_test1" not in store.path.read_text() if store.path.exists() else True
    if os.name == "posix":
        assert stat.S_IMODE(store.secrets_path.stat().st_mode) == 0o600

    r = client.put("/v1/personal/voice/elevenlabs", json={"api_key": ""})
    assert r.json()["configured"] is False
    assert "ELEVENLABS_API_KEY" not in os.environ

    bad = client.put("/v1/personal/voice/elevenlabs", json={"api_key": "a b"})
    assert bad.status_code == 422


def test_environment_key_is_left_alone(client, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "from-shell")
    client.put("/v1/personal/voice/elevenlabs", json={"api_key": "saved"})
    assert os.environ["ELEVENLABS_API_KEY"] == "from-shell"
    assert client.get("/v1/personal/voice/elevenlabs").json() == {
        "configured": True,
        "from_environment": True,
    }


def test_system_prompt_reflects_personality():
    settings = AssistantSettings()
    settings.personality.assistant_name = "Alfred"
    settings.personality.address_user_as = "sir"
    settings.personality.formality = "formal"
    settings.personality.humor = "dry"
    settings.personality.notes = "I run an online store."
    text = system_prompt(settings, voice=True)
    assert text.startswith("You are Alfred")
    assert '"sir"' in text
    assert "dry" in text
    assert "read aloud" in text
    assert text.endswith("I run an online store.")
    assert "read aloud" not in system_prompt(settings)


def test_system_prompt_endpoint(client):
    _save(client, lambda s: s["personality"].update(assistant_name="Friday"))
    prompt = client.get("/v1/personal/system-prompt?voice=true").json()["prompt"]
    assert prompt.startswith("You are Friday")
    assert "read aloud" in prompt
