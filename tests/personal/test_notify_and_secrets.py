"""Notification priorities, quiet hours and limits; where keys are kept."""

from __future__ import annotations

import json
import stat
import sys
from datetime import datetime, timedelta

import pytest

from openjarvis.modules.notify import NotificationCenter, category_of
from openjarvis.personal.secrets import INDEX_KEY, SecretBox
from openjarvis.personal.store import PersonalStore


@pytest.fixture
def clock():
    return {"t": datetime(2026, 12, 17, 12, 0)}


@pytest.fixture
def center(tmp_path, clock):
    return NotificationCenter(tmp_path / "n.json", clock=lambda: clock["t"])


def alert(i, cat="store.late"):
    return {
        "id": f"{cat.replace('.', ':')}:{i}",
        "title": f"A {i}",
        "body": "",
        "link": "/",
    }


def test_categories_from_ids():
    assert category_of({"id": "ws:shop-1:store:late:9"}) == "store.late"
    assert category_of({"id": "approvals:3"}) == "approvals"
    assert category_of({"id": "x", "kind": "briefing"}) == "briefing"
    assert category_of({"id": "markets:move:crypto:BTC:d:up"}) == "markets.move"
    assert category_of({"id": "who:knows"}) == "other"


def test_pops_once_a_day(center, clock):
    assert len(center.ingest([alert(1)])) == 1
    assert center.ingest([alert(1)]) == []
    clock["t"] += timedelta(hours=25)
    assert len(center.ingest([alert(1)])) == 1


def test_priorities(center):
    center.update_settings(
        categories={"store.low": "info", "store.return": "off", "markets.move": "daily"}
    )
    pops = center.ingest(
        [
            alert(1, "store.late"),
            alert(2, "store.low"),
            alert(3, "store.return"),
            alert(4, "markets.move"),
        ]
    )
    assert [p["category"] for p in pops] == ["store.late"]
    listed = {i["category"] for i in center.list()}
    assert listed == {"store.late", "store.low"}  # info is listed, not popped
    assert [i["category"] for i in center.held_for_briefing("daily")] == [
        "markets.move"
    ]
    assert center.unread() == 2


def test_quiet_hours_hold_until_morning_but_not_critical(center, clock):
    center.update_settings(
        quiet={"enabled": True, "start": "22:00", "end": "07:00"},
        categories={"markets.rule": "critical"},
    )
    clock["t"] = datetime(2026, 12, 17, 23, 30)
    assert center.in_quiet_hours()
    pops = center.ingest([alert(1, "store.late"), alert(2, "markets.rule")])
    assert [p["category"] for p in pops] == ["markets.rule"]
    clock["t"] = datetime(2026, 12, 18, 6, 59)
    assert center.ingest([]) == []
    clock["t"] = datetime(2026, 12, 18, 7, 0)
    assert [p["category"] for p in center.ingest([])] == ["store.late"]


def test_daily_limit(center):
    center.update_settings(daily_cap=2, categories={"markets.rule": "critical"})
    pops = center.ingest([alert(i) for i in range(4)] + [alert(9, "markets.rule")])
    assert len([p for p in pops if p["category"] == "store.late"]) == 2
    assert any(p["category"] == "markets.rule" for p in pops)
    assert len(center.list()) == 5  # all still in the list


def test_mark_read(center):
    center.ingest([alert(1), alert(2)])
    first = center.list()[0]["id"]
    center.mark_read([first])
    assert center.unread() == 1
    center.mark_read()
    assert center.unread() == 0


def test_mark_read_by_category(center):
    center.ingest(
        [alert(1), {"id": "approvals:1", "title": "1 waiting", "body": "", "link": "/"}]
    )
    assert center.mark_read(category="approvals") == 1
    assert [i["category"] for i in center.list() if not i["read"]] == ["store.late"]


def test_settings_are_checked(center):
    with pytest.raises(ValueError):
        center.update_settings(quiet={"enabled": True, "start": "25:00"})
    with pytest.raises(ValueError):
        center.update_settings(categories={"nope": "high"})
    with pytest.raises(ValueError):
        center.update_settings(categories={"store.late": "urgent"})
    with pytest.raises(ValueError):
        center.update_settings(daily_cap=-1)
    s = center.update_settings(
        quiet={"enabled": True, "start": "23:00", "end": "06:30"}
    )
    assert s["quiet"] == {"enabled": True, "start": "23:00", "end": "06:30"}


def test_notification_routes(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from openjarvis.modules.workspaces import WorkspaceManager
    from openjarvis.personal.routes import router

    app = FastAPI()
    app.state.workspaces = WorkspaceManager(
        tmp_path, PersonalStore(tmp_path / "p.json"), use_system_keyring=False
    )
    app.include_router(router)
    api = TestClient(app)
    p = "/v1/personal"
    s = api.get(f"{p}/notifications/settings").json()
    assert {c["id"] for c in s["categories"]} >= {"store.late", "markets.rule"}
    r = api.put(
        f"{p}/notifications/settings",
        json={"quiet": {"enabled": True, "start": "22:00", "end": "07:00"}},
    )
    assert r.json()["quiet"]["enabled"] is True
    bad = api.put(f"{p}/notifications/settings", json={"categories": {"x": "high"}})
    assert bad.status_code == 422
    data = api.get(f"{p}/notifications").json()
    assert data == {"items": [], "unread": 0, "quiet_now": data["quiet_now"]}
    assert api.post(f"{p}/notifications/read", json={}).json() == {"unread": 0}


# -- secrets ---------------------------------------------------------------------


class FakeVault:
    """Stands in for Windows Credential Manager."""

    def __init__(self, refuse=False):
        self.data: dict[tuple[str, str], str] = {}
        self.refuse = refuse

    def get_password(self, service, name):
        return self.data.get((service, name))

    def set_password(self, service, name, value):
        if self.refuse:
            raise RuntimeError("locked")
        self.data[(service, name)] = value

    def delete_password(self, service, name):
        self.data.pop((service, name), None)


def test_keys_go_to_the_credential_store(tmp_path):
    vault = FakeVault()
    box = SecretBox(tmp_path / "s.json", "ALFRED/x", backend=vault)
    box.set("api_key", "sk-secret")
    assert box.get("api_key") == "sk-secret"
    on_disk = (tmp_path / "s.json").read_text()
    assert "sk-secret" not in on_disk
    assert json.loads(on_disk) == {INDEX_KEY: ["api_key"]}
    assert box.where == ("windows" if sys.platform == "win32" else "keychain")
    box.set("api_key", "")
    assert box.get("api_key") == "" and vault.data == {}


def test_file_keys_move_in_when_the_store_appears(tmp_path):
    path = tmp_path / "s.json"
    SecretBox(path, "S", use_system=False).set("k", "v1")
    assert json.loads(path.read_text()) == {"k": "v1"}
    vault = FakeVault()
    box = SecretBox(path, "S", backend=vault)
    assert box.get("k") == "v1"
    assert vault.data == {("S", "k"): "v1"}
    assert "v1" not in path.read_text()


def test_a_refusing_store_keeps_the_key_in_the_file(tmp_path):
    box = SecretBox(tmp_path / "s.json", "S", backend=FakeVault(refuse=True))
    box.set("k", "v")
    assert box.get("k") == "v"
    assert json.loads((tmp_path / "s.json").read_text()) == {"k": "v"}
    assert box.names() == ["k"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_file_is_owner_only(tmp_path):
    box = SecretBox(tmp_path / "s.json", "S", use_system=False)
    box.set("k", "v")
    mode = stat.S_IMODE((tmp_path / "s.json").stat().st_mode)
    assert mode == 0o600


def test_clear_forgets_everything(tmp_path):
    vault = FakeVault()
    box = SecretBox(tmp_path / "s.json", "S", backend=vault)
    box.set("a", "1")
    box.set("b", "2")
    box.clear()
    assert vault.data == {} and not (tmp_path / "s.json").exists()


def test_reserved_name(tmp_path):
    with pytest.raises(ValueError):
        SecretBox(tmp_path / "s.json", "S", use_system=False).set(INDEX_KEY, "x")


def test_personal_store_uses_the_box(tmp_path):
    store = PersonalStore(tmp_path / "personal.json")
    store.set_secret("elevenlabs_api_key", "el")
    assert store.get_secret("elevenlabs_api_key") == "el"
    assert store.secret_box.where == "file" or sys.platform in ("win32", "darwin")
