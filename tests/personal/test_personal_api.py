"""Private profile and assistant settings for a single-owner install."""

from __future__ import annotations

import os
import stat

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore


@pytest.fixture
def store(tmp_path):
    return PersonalStore(tmp_path / "personal.json")


@pytest.fixture
def client(store):
    app = FastAPI()
    app.state.personal_store = store
    app.include_router(router)
    return TestClient(app)


def test_first_run_then_named(client):
    assert client.get("/v1/personal/status").json() == {
        "initialized": False,
        "profile": None,
    }
    saved = client.put("/v1/personal/profile", json={"display_name": "  Alex  "})
    assert saved.status_code == 200
    status = client.get("/v1/personal/status").json()
    assert status["initialized"] is True
    assert status["profile"]["display_name"] == "Alex"


def test_rename_keeps_creation_time(client):
    first = client.put("/v1/personal/profile", json={"display_name": "A"}).json()
    second = client.put("/v1/personal/profile", json={"display_name": "B"}).json()
    assert second["created_at"] == first["created_at"]
    assert second["display_name"] == "B"


@pytest.mark.parametrize("name", ["", "   ", "x" * 61])
def test_bad_names_rejected(client, name):
    assert (
        client.put("/v1/personal/profile", json={"display_name": name}).status_code
        == 422
    )


def test_settings_defaults_round_trip_and_validation(client):
    current = client.get("/v1/personal/settings").json()
    assert "voice" in current["applied"]
    settings = current["settings"]
    assert settings["personality"]["assistant_name"] == "Alfred"
    assert settings["voice"]["enabled"] is True
    assert settings["voice"]["tts_backend"] == "elevenlabs"

    settings["personality"]["assistant_name"] = "Friday"
    settings["voice"]["tts_backend"] = "kokoro"
    settings["privacy"]["data_retention"] = "local_only"
    assert client.put("/v1/personal/settings", json=settings).status_code == 200
    again = client.get("/v1/personal/settings").json()["settings"]
    assert again["personality"]["assistant_name"] == "Friday"
    assert again["privacy"]["data_retention"] == "local_only"

    bad = {**settings, "voice": {**settings["voice"], "tts_backend": "made-up"}}
    assert client.put("/v1/personal/settings", json=bad).status_code == 422
    extra = {**settings, "unexpected": True}
    assert client.put("/v1/personal/settings", json=extra).status_code == 422


def test_file_is_private_to_the_owner(store):
    store.set_profile("Alex")
    if os.name == "posix":
        mode = stat.S_IMODE(store.path.stat().st_mode)
        assert mode == 0o600


def test_damaged_file_falls_back_to_defaults(store):
    store.path.write_text("{not json", encoding="utf-8")
    assert store.get_profile() is None
    assert store.get_settings().personality.assistant_name == "Alfred"
    store.set_profile("Alex")
    assert store.get_profile().display_name == "Alex"
