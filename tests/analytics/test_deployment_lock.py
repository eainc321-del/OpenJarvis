"""OPENJARVIS_DISABLE_ANALYTICS / DO_NOT_TRACK lock analytics off everywhere."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
import tomllib
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.analytics.client import AnalyticsClient
from openjarvis.analytics.identity import analytics_locked_off, is_analytics_enabled
from openjarvis.cli._analytics_consent import apply_analytics_choice
from openjarvis.core.config import AnalyticsConfig, JarvisConfig
from openjarvis.core.events import EventBus
from openjarvis.server import analytics_routes


@pytest.fixture(autouse=True)
def _clear_lock_env(monkeypatch):
    monkeypatch.delenv("OPENJARVIS_DISABLE_ANALYTICS", raising=False)
    monkeypatch.delenv("DO_NOT_TRACK", raising=False)


@pytest.mark.parametrize("name", ["OPENJARVIS_DISABLE_ANALYTICS", "DO_NOT_TRACK"])
@pytest.mark.parametrize("value", ["1", "true", " YES ", "on"])
def test_truthy_values_lock_analytics_off(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    assert analytics_locked_off() is True
    assert is_analytics_enabled(AnalyticsConfig(enabled=True)) is False


@pytest.mark.parametrize("value", ["", "0", "false", "no", "none"])
def test_other_values_leave_config_in_charge(monkeypatch, value):
    monkeypatch.setenv("DO_NOT_TRACK", value)
    assert analytics_locked_off() is False
    assert is_analytics_enabled(AnalyticsConfig(enabled=True)) is True


def test_locked_client_never_starts_sdk(monkeypatch):
    monkeypatch.setenv("OPENJARVIS_DISABLE_ANALYTICS", "1")
    started = MagicMock()
    monkeypatch.setattr(AnalyticsClient, "_init_sdk", started)
    client = AnalyticsClient(AnalyticsConfig(enabled=True), anon_id="x")
    assert client.enabled is False
    started.assert_not_called()


@pytest.fixture
def locked_app(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_DISABLE_ANALYTICS", "1")
    path = tmp_path / "config.toml"
    path.write_text("[analytics]\nenabled = true\n")
    cfg = JarvisConfig()
    cfg._config_path = path
    cfg.analytics.enabled = True
    cfg.analytics.anon_id_path = str(tmp_path / "anon_id")
    app = FastAPI()
    app.state.config = cfg
    app.state.bus = EventBus()
    app.include_router(analytics_routes.router)
    yield app, path, cfg
    analytics_routes.stop_analytics(app)


def test_identity_reports_lock_and_hides_consent(locked_app):
    app, _, cfg = locked_app
    body = TestClient(app).get("/v1/analytics/identity").json()
    assert body["enabled"] is False
    assert body["locked"] is True
    assert body["key"] == ""
    assert body["anon_id"] == ""
    # The lock counts as a recorded choice, so clients skip the dialog.
    assert body["choice_recorded"] is True
    assert not Path(cfg.analytics.anon_id_path).exists()


def test_opt_in_is_refused_while_locked(locked_app):
    app, path, _ = locked_app
    before = path.read_text()
    response = TestClient(app).post("/v1/analytics/preference", json={"enabled": True})
    assert response.status_code == 403
    assert path.read_text() == before
    assert getattr(app.state, "analytics_client", None) is None


def test_opt_out_still_allowed_while_locked(locked_app):
    app, path, _ = locked_app
    response = TestClient(app).post("/v1/analytics/preference", json={"enabled": False})
    assert response.status_code == 200
    assert tomllib.loads(path.read_text())["analytics"]["enabled"] is False


def test_cli_init_records_off_without_prompting(monkeypatch):
    monkeypatch.setenv("DO_NOT_TRACK", "1")
    prompt = MagicMock(return_value=True)
    monkeypatch.setattr(
        "openjarvis.cli._analytics_consent.ask_analytics_consent", prompt
    )
    out = apply_analytics_choice("[engine]\n", None, prompt=True)
    prompt.assert_not_called()
    data = tomllib.loads(out)["analytics"]
    assert data == {"enabled": False, "choice_recorded": True}
    # Even an explicit --analytics flag is overridden by the lock.
    assert (
        tomllib.loads(apply_analytics_choice("", True, prompt=False))["analytics"][
            "enabled"
        ]
        is False
    )
