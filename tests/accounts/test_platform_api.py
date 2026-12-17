"""Accounts and workspaces API: setup, isolation between workspaces, roles."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.accounts.routes import USER_HEADER, router
from openjarvis.accounts.store import PlatformStore


@pytest.fixture
def client(tmp_path):
    app = FastAPI()
    app.state.platform_store = PlatformStore(tmp_path / "platform.db")
    app.include_router(router)
    yield TestClient(app)
    app.state.platform_store.close()


def as_user(user_id: str) -> dict[str, str]:
    return {USER_HEADER: user_id}


@pytest.fixture
def family(client):
    """An admin owner with two workspaces, and two more people (the uncles)."""
    boot = client.post(
        "/v1/platform/bootstrap",
        json={
            "owner_name": "Owner",
            "workspace_name": "Robe Store",
            "workspace_kind": "ecommerce",
        },
    ).json()
    owner = boot["user"]["id"]
    store_ws = boot["workspace"]["id"]
    uncle_a = client.post(
        "/v1/platform/users", json={"display_name": "Uncle A"}, headers=as_user(owner)
    ).json()["id"]
    uncle_b = client.post(
        "/v1/platform/users", json={"display_name": "Uncle B"}, headers=as_user(owner)
    ).json()["id"]
    containers = client.post(
        "/v1/platform/workspaces",
        json={"name": "Container Sales", "kind": "containers", "owner_id": uncle_a},
        headers=as_user(owner),
    ).json()["id"]
    return {
        "owner": owner,
        "uncle_a": uncle_a,
        "uncle_b": uncle_b,
        "store": store_ws,
        "containers": containers,
    }


def test_status_before_and_after_setup(client):
    status = client.get("/v1/platform/status").json()
    assert status["initialized"] is False
    assert "ecommerce" in {k["id"] for k in status["workspace_kinds"]}
    client.post(
        "/v1/platform/bootstrap",
        json={"owner_name": "Owner", "workspace_name": "Home"},
    )
    assert client.get("/v1/platform/status").json()["initialized"] is True


def test_bootstrap_only_once(client, family):
    again = client.post(
        "/v1/platform/bootstrap",
        json={"owner_name": "Intruder", "workspace_name": "X"},
    )
    assert again.status_code == 409


def test_requests_need_a_known_profile(client, family):
    assert client.get("/v1/platform/me").status_code == 401
    assert client.get("/v1/platform/me", headers=as_user("usr_nope")).status_code == 401


def test_profiles_list_exposes_no_email_or_roles(client, family):
    profiles = client.get("/v1/platform/profiles").json()["profiles"]
    assert {p["display_name"] for p in profiles} == {"Owner", "Uncle A", "Uncle B"}
    assert all(set(p) == {"id", "display_name", "avatar_color"} for p in profiles)


def test_each_person_sees_only_their_workspaces(client, family):
    def names(user):
        data = client.get("/v1/platform/workspaces", headers=as_user(user)).json()
        return {w["name"]: w["role"] for w in data["workspaces"]}

    assert names(family["owner"]) == {"Robe Store": "owner", "Container Sales": "admin"}
    assert names(family["uncle_a"]) == {"Container Sales": "owner"}
    assert names(family["uncle_b"]) == {}


def test_non_members_get_404_for_everything(client, family):
    ws, outsider = family["containers"], as_user(family["uncle_b"])
    for method, path in [
        ("get", f"/v1/platform/workspaces/{ws}"),
        ("get", f"/v1/platform/workspaces/{ws}/members"),
        ("get", f"/v1/platform/workspaces/{ws}/settings"),
    ]:
        assert getattr(client, method)(path, headers=outsider).status_code == 404
    assert (
        client.patch(
            f"/v1/platform/workspaces/{ws}", json={"name": "Mine"}, headers=outsider
        ).status_code
        == 404
    )


def test_viewer_can_read_but_not_change(client, family):
    ws = family["containers"]
    added = client.post(
        f"/v1/platform/workspaces/{ws}/members",
        json={"user_id": family["uncle_b"], "role": "viewer"},
        headers=as_user(family["uncle_a"]),
    )
    assert added.status_code == 201
    viewer = as_user(family["uncle_b"])
    detail = client.get(f"/v1/platform/workspaces/{ws}", headers=viewer).json()
    assert detail["role"] == "viewer"
    settings = client.get(f"/v1/platform/workspaces/{ws}/settings", headers=viewer)
    assert settings.json()["can_edit"] is False
    put = client.put(
        f"/v1/platform/workspaces/{ws}/settings",
        json=settings.json()["settings"],
        headers=viewer,
    )
    assert put.status_code == 403


def test_last_owner_cannot_be_removed_or_demoted(client, family):
    ws, owner = family["containers"], as_user(family["uncle_a"])
    assert (
        client.delete(
            f"/v1/platform/workspaces/{ws}/members/{family['uncle_a']}", headers=owner
        ).status_code
        == 409
    )
    assert (
        client.patch(
            f"/v1/platform/workspaces/{ws}/members/{family['uncle_a']}",
            json={"role": "viewer"},
            headers=owner,
        ).status_code
        == 409
    )


def test_admin_cannot_remove_an_owner(client, family):
    # The platform admin is only an *admin* in Uncle A's workspace.
    resp = client.delete(
        f"/v1/platform/workspaces/{family['containers']}/members/{family['uncle_a']}",
        headers=as_user(family["owner"]),
    )
    assert resp.status_code == 403


def test_only_admins_create_people_and_workspaces(client, family):
    uncle = as_user(family["uncle_a"])
    assert (
        client.post(
            "/v1/platform/users", json={"display_name": "X"}, headers=uncle
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/v1/platform/workspaces", json={"name": "X"}, headers=uncle
        ).status_code
        == 403
    )


def test_regulated_workspaces_start_local_only(client, family):
    ws = client.post(
        "/v1/platform/workspaces",
        json={"name": "Peptides", "kind": "peptides"},
        headers=as_user(family["owner"]),
    ).json()["id"]
    settings = client.get(
        f"/v1/platform/workspaces/{ws}/settings", headers=as_user(family["owner"])
    ).json()["settings"]
    assert settings["privacy"]["data_retention"] == "local_only"
    assert settings["ai"]["allow_cloud"] is False


def test_settings_round_trip_and_validation(client, family):
    ws, owner = family["store"], as_user(family["owner"])
    current = client.get(f"/v1/platform/workspaces/{ws}/settings", headers=owner).json()
    assert current["applied"] is False
    settings = current["settings"]
    settings["personality"]["assistant_name"] = "Friday"
    settings["voice"]["tts_backend"] = "kokoro"
    settings["voice"]["voice_id"] = "bm_george"
    saved = client.put(
        f"/v1/platform/workspaces/{ws}/settings", json=settings, headers=owner
    )
    assert saved.status_code == 200
    again = client.get(f"/v1/platform/workspaces/{ws}/settings", headers=owner).json()
    assert again["settings"]["personality"]["assistant_name"] == "Friday"
    assert again["settings"]["voice"]["voice_id"] == "bm_george"

    settings["voice"]["tts_backend"] = "made-up"
    assert (
        client.put(
            f"/v1/platform/workspaces/{ws}/settings", json=settings, headers=owner
        ).status_code
        == 422
    )
    settings["voice"]["tts_backend"] = "kokoro"
    settings["unexpected"] = True
    assert (
        client.put(
            f"/v1/platform/workspaces/{ws}/settings", json=settings, headers=owner
        ).status_code
        == 422
    )


def test_archived_workspaces_are_hidden_and_owner_only(client, family):
    ws = family["containers"]
    assert (
        client.patch(
            f"/v1/platform/workspaces/{ws}",
            json={"archived": True},
            headers=as_user(family["owner"]),
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/v1/platform/workspaces/{ws}",
            json={"archived": True},
            headers=as_user(family["uncle_a"]),
        ).status_code
        == 200
    )
    listed = client.get(
        "/v1/platform/workspaces", headers=as_user(family["uncle_a"])
    ).json()["workspaces"]
    assert listed == []


def test_last_admin_keeps_admin_rights(client, family):
    resp = client.patch(
        f"/v1/platform/users/{family['owner']}",
        json={"is_admin": False},
        headers=as_user(family["owner"]),
    )
    assert resp.status_code == 409
    assert (
        client.patch(
            f"/v1/platform/users/{family['owner']}",
            json={"display_name": "Hacked"},
            headers=as_user(family["uncle_a"]),
        ).status_code
        == 403
    )
