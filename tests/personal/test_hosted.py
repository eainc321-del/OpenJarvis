# ruff: noqa: F811 - pytest fixtures shared from test_background
"""Phase H: shared hosted mode — sign-in, roles, isolation, audit, backups."""

from __future__ import annotations

import base64
import json
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.modules import hosted as H
from openjarvis.personal.routes import router
from openjarvis.tools._stubs import ToolExecutor
from tests.personal.test_background import (  # noqa: F401 - shared fixtures
    P,
    clock,
    fresh_health,
    mgr,
    ntfy,
    shop,
)

ISSUER = "https://id.example.com"
CLIENT = "alfred-test-client"
OWNER = "owner@example.com"
UNCLE = "uncle@example.com"
URL = "http://localhost"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


class Issuer:
    """A pretend OpenID Connect provider with its own RSA key."""

    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "k1"
        self.codes: dict[str, dict] = {}
        self.token_posts: list[dict] = []

    def jwk(self) -> dict:
        nums = self.key.public_key().public_numbers()
        n = nums.n.to_bytes((nums.n.bit_length() + 7) // 8, "big")
        e = nums.e.to_bytes((nums.e.bit_length() + 7) // 8, "big")
        return {"kty": "RSA", "kid": self.kid, "n": _b64(n), "e": _b64(e)}

    def token(self, key=None, alg="RS256", kid=None, **claims) -> str:
        now = time.time()
        body = {
            "iss": ISSUER,
            "aud": CLIENT,
            "exp": now + 600,
            "iat": now,
            "email_verified": True,
            **claims,
        }
        head = _b64(json.dumps({"alg": alg, "kid": kid or self.kid}).encode())
        payload = _b64(json.dumps(body).encode())
        sig = (key or self.key).sign(
            f"{head}.{payload}".encode(), padding.PKCS1v15(), hashes.SHA256()
        )
        return f"{head}.{payload}.{_b64(sig)}"

    def transport(self) -> httpx.MockTransport:
        def handle(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/.well-known/openid-configuration":
                return httpx.Response(
                    200,
                    json={
                        "issuer": ISSUER,
                        "authorization_endpoint": f"{ISSUER}/authorize",
                        "token_endpoint": f"{ISSUER}/token",
                        "jwks_uri": f"{ISSUER}/jwks",
                    },
                )
            if req.url.path == "/jwks":
                return httpx.Response(200, json={"keys": [self.jwk()]})
            if req.url.path == "/token":
                form = parse_qs(req.content.decode())
                self.token_posts.append(form)
                grant = self.codes.pop(form["code"][0], None)
                if grant is None:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                return httpx.Response(
                    200,
                    json={
                        "id_token": self.token(
                            email=grant["email"], nonce=grant["nonce"]
                        )
                    },
                )
            return httpx.Response(404)

        return httpx.MockTransport(handle)


ENV = {
    "ALFRED_HOSTED": "1",
    "ALFRED_PUBLIC_URL": URL,
    "ALFRED_OWNER_EMAIL": OWNER,
    "ALFRED_OIDC_CLIENT_ID": CLIENT,
    "ALFRED_OIDC_CLIENT_SECRET": "s" * 24,
    "ALFRED_OIDC_ISSUER": ISSUER,
}


@pytest.fixture
def issuer():
    return Issuer()


@pytest.fixture
def site(mgr, issuer):
    """A hosted install with two shared workspaces: the shop and Containers."""
    mgr.create("Containers", template="containers")
    app = FastAPI()
    app.state.personal_store = mgr.personal_store
    app.state.workspaces = mgr
    app.state.agent = SimpleNamespace(_tools=[], _executor=ToolExecutor([]))
    app.include_router(router)
    hosted = H.install(app, mgr, env=ENV)
    hosted.oidc._http = httpx.Client(transport=issuer.transport())
    return SimpleNamespace(app=app, hosted=hosted, mgr=mgr, issuer=issuer)


def ids(mgr):
    return {w.name: w.id for w in mgr.all_workspaces()}


def sign_in(site, email: str) -> TestClient:
    c = TestClient(site.app, base_url=URL)
    r = c.get("/auth/login", follow_redirects=False)
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["client_id"] == [CLIENT]
    code = f"code-{email}"
    site.issuer.codes[code] = {"email": email, "nonce": q["nonce"][0]}
    r = c.get(
        "/auth/callback",
        params={"state": q["state"][0], "code": code},
        follow_redirects=False,
    )
    c.last = r
    return c


def add(site, email, ws_name, role):
    owner = H.Viewer(OWNER, site.hosted.members.roles_for(OWNER), "", True)
    site.hosted.members.set(owner, ids(site.mgr)[ws_name], email, role)


# -- settings ------------------------------------------------------------------


def test_off_by_default_and_refuses_half_settings():
    assert H.HostedConfig.from_env({}) is None
    with pytest.raises(H.HostedError, match="CLIENT"):
        H.HostedConfig.from_env({**ENV, "ALFRED_OIDC_CLIENT_SECRET": ""})
    with pytest.raises(H.HostedError, match="https"):
        H.HostedConfig.from_env({**ENV, "ALFRED_PUBLIC_URL": "http://alfred.example"})
    with pytest.raises(H.HostedError, match="EMAIL"):
        H.HostedConfig.from_env({**ENV, "ALFRED_OWNER_EMAIL": "nobody"})
    cfg = H.HostedConfig.from_env({**ENV, "ALFRED_OIDC_ISSUER": ""})
    assert cfg.issuer == H.GOOGLE and cfg.provider == "Google"
    assert "s" * 24 not in repr(cfg)  # the client secret is never printed


def test_local_install_has_no_sign_in(mgr):
    app = FastAPI()
    app.state.personal_store = mgr.personal_store
    app.state.workspaces = mgr
    app.include_router(router)
    assert H.install(app, mgr, env={}) is None
    c = TestClient(app)
    assert c.get("/auth/config").json() == {"hosted": False}
    assert c.get("/auth/me").status_code == 404
    assert c.get(f"{P}/workspaces").status_code == 200


# -- the ID token ----------------------------------------------------------------


def test_id_token_checks(issuer):
    keys = lambda refresh: [issuer.jwk()]  # noqa: E731
    ok = dict(issuer=ISSUER, client_id=CLIENT, nonce="n1")
    claims = H.verify_id_token(
        issuer.token(email="Uncle@Example.com", nonce="n1"), keys, **ok
    )
    assert claims["email"] == "uncle@example.com"

    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    bad = {
        "signature": issuer.token(key=other, email=UNCLE, nonce="n1"),
        "another app": issuer.token(email=UNCLE, nonce="n1", aud="someone-else"),
        "wrong provider": issuer.token(email=UNCLE, nonce="n1", iss="https://evil"),
        "expired": issuer.token(email=UNCLE, nonce="n1", exp=time.time() - 3600),
        "browser": issuer.token(email=UNCLE, nonce="other"),
        "verified": issuer.token(email=UNCLE, nonce="n1", email_verified=False),
        "key": issuer.token(email=UNCLE, nonce="n1", kid="unknown"),
    }
    for why, token in bad.items():
        with pytest.raises(H.HostedError, match=why):
            H.verify_id_token(token, keys, **ok)
    head = _b64(json.dumps({"alg": "none"}).encode())
    body = _b64(json.dumps({"email": UNCLE, "nonce": "n1"}).encode())
    with pytest.raises(H.HostedError, match="algorithm"):
        H.verify_id_token(f"{head}.{body}.", keys, **ok)
    with pytest.raises(H.HostedError, match="malformed"):
        H.verify_id_token("not-a-token", keys, **ok)


def test_rotated_key_is_fetched_again(issuer):
    calls = []

    def keys(refresh):
        calls.append(refresh)
        return [issuer.jwk()] if refresh else [{**issuer.jwk(), "kid": "old"}]

    H.verify_id_token(
        issuer.token(email=UNCLE, nonce="n"),
        keys,
        issuer=ISSUER,
        client_id=CLIENT,
        nonce="n",
    )
    assert calls == [False, True]


# -- signing in ----------------------------------------------------------------


def test_sign_in_flow(site):
    assert TestClient(site.app).get("/auth/config").json() == {
        "hosted": True,
        "provider": "your sign-in",
    }
    anon = TestClient(site.app, base_url=URL)
    assert anon.get(f"{P}/workspaces").status_code == 401
    assert anon.get("/auth/me").status_code == 401

    c = sign_in(site, OWNER)
    assert c.last.status_code == 302 and c.last.headers["location"] == "/"
    cookie = c.last.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    me = c.get("/auth/me").json()
    assert me["owner"] and {w["name"] for w in me["workspaces"]} == {
        "Demo shop",
        "Containers",
    }
    # The PKCE verifier and client secret went to the token endpoint only.
    post = site.issuer.token_posts[-1]
    assert post["code_verifier"][0] and post["client_secret"] == ["s" * 24]

    # Signing out ends the session on the server too.
    assert c.post("/auth/logout").json() == {"ok": True}
    assert c.get(f"{P}/workspaces").status_code == 401


def test_stranger_and_replayed_state_are_refused(site):
    c = sign_in(site, "stranger@example.com")
    assert c.last.status_code == 302
    where = parse_qs(urlparse(c.last.headers["location"]).query)
    assert "hasn't been added" in where["signin_error"][0]
    assert "set-cookie" not in c.last.headers
    r = c.get(
        "/auth/callback",
        params={"state": "made-up", "code": "x"},
        follow_redirects=False,
    )
    assert "expired" in r.headers["location"]
    assert c.get(f"{P}/workspaces").status_code == 401
    entries = site.hosted.audit.entries()
    assert entries[0]["event"] == "sign-in refused"


# -- isolation -------------------------------------------------------------------


def test_members_see_only_their_workspaces(site):
    shop_id = ids(site.mgr)["Demo shop"]
    cont_id = ids(site.mgr)["Containers"]
    add(site, UNCLE, "Containers", "operator")
    c = sign_in(site, UNCLE)

    listing = c.get(f"{P}/workspaces").json()
    assert [w["id"] for w in listing["workspaces"]] == [cont_id]
    assert listing["active"] == cont_id
    # Not a member: the shop doesn't exist as far as the uncle can tell.
    assert c.put(f"{P}/workspaces-active", json={"id": shop_id}).status_code == 404
    assert c.put(f"{P}/workspaces/{shop_id}", json={"name": "Mine"}).status_code == 403

    # An approval in the shop never shows up for the uncle.
    q = site.mgr.runtime(shop_id).approvals
    q.register("demo", lambda params: "done")
    secret = q.propose("store", "demo", "Secret change", "details", {})
    titles = json.dumps(c.get(f"{P}/approvals").json())
    assert "Secret change" not in titles
    r = c.post(f"{P}/approvals/{secret['id']}/approve")
    assert r.status_code in (404, 409, 422)
    assert q.list("pending")[0]["id"] == secret["id"]  # untouched

    # Health and the owner's own settings: never for a member.
    assert c.get(f"{P}/health/status").status_code == 404
    assert c.get(f"{P}/costs").status_code == 403
    assert c.get(f"{P}/settings").status_code == 200  # the assistant's name
    assert c.put(f"{P}/settings", json={}).status_code == 403
    assert c.get("/v1/connectors").status_code == 403

    # The owner's screen doesn't move when the uncle picks a workspace.
    o = sign_in(site, OWNER)
    o.put(f"{P}/workspaces-active", json={"id": shop_id})
    assert c.get(f"{P}/workspaces").json()["active"] == cont_id
    assert o.get(f"{P}/workspaces").json()["active"] == shop_id
    # Health is not reachable even for the owner in a hosted install.
    assert o.get(f"{P}/health/status").status_code == 404


def test_notifications_are_filtered(site):
    shop_id = ids(site.mgr)["Demo shop"]
    cont_id = ids(site.mgr)["Containers"]
    site.mgr.notifications.ingest(
        [
            {
                "id": "a",
                "title": "Shop news",
                "category": "store",
                "workspace": shop_id,
            },
            {
                "id": "b",
                "title": "Container news",
                "category": "store",
                "workspace": cont_id,
            },
            {"id": "c", "title": "Budget", "category": "budget"},
        ]
    )
    add(site, UNCLE, "Containers", "viewer")
    c = sign_in(site, UNCLE)
    titles = [i["title"] for i in c.get(f"{P}/notifications").json()["items"]]
    assert "Shop news" not in titles and "Budget" not in titles
    assert c.get(f"{P}/alerts", params={"only_new": True}).json() == {"alerts": []}


# -- roles -----------------------------------------------------------------------


def test_roles(site):
    cont_id = ids(site.mgr)["Containers"]
    add(site, "viewer@example.com", "Containers", "viewer")
    add(site, "op@example.com", "Containers", "operator")
    add(site, "admin@example.com", "Containers", "admin")
    v = sign_in(site, "viewer@example.com")
    op = sign_in(site, "op@example.com")
    ad = sign_in(site, "admin@example.com")

    assert v.get(f"{P}/modules").status_code == 200
    assert v.post(f"{P}/approvals/x/approve").status_code == 403
    assert op.post(f"{P}/approvals/x/approve").status_code in (404, 409, 422)
    assert op.put(f"{P}/modules/ops", json={"enabled": False}).status_code == 403
    assert ad.put(f"{P}/modules/ops", json={"enabled": False}).status_code != 403
    # Only the owner makes new shared workspaces.
    assert ad.post(f"{P}/workspaces", json={"name": "New"}).status_code == 403

    # Members: admins add operators, only the owner adds admins.
    r = ad.put(
        f"/auth/members/{cont_id}", json={"email": "new@example.com", "role": "viewer"}
    )
    assert r.status_code == 200
    r = ad.put(
        f"/auth/members/{cont_id}", json={"email": "x@example.com", "role": "admin"}
    )
    assert r.status_code == 403
    r = op.put(
        f"/auth/members/{cont_id}", json={"email": "y@example.com", "role": "viewer"}
    )
    assert r.status_code == 403
    r = ad.put(f"/auth/members/{cont_id}", json={"email": OWNER, "role": "viewer"})
    assert r.status_code == 422
    o = sign_in(site, OWNER)
    r = o.put(
        f"/auth/members/{cont_id}", json={"email": "x@example.com", "role": "admin"}
    )
    assert r.status_code == 200
    emails = {m["email"] for m in r.json()["members"]}
    assert {OWNER, "x@example.com", "new@example.com"} <= emails


def test_cross_site_requests_and_removal(site):
    cont_id = ids(site.mgr)["Containers"]
    add(site, UNCLE, "Containers", "operator")
    c = sign_in(site, UNCLE)
    r = c.post(
        f"{P}/approvals/x/approve", headers={"Origin": "https://evil.example.com"}
    )
    assert r.status_code == 403
    o = sign_in(site, OWNER)
    r = o.post(f"/auth/members/{cont_id}/remove", json={"email": UNCLE})
    assert r.status_code == 200
    # Removed from the last workspace: signed out everywhere at once.
    assert c.get(f"{P}/workspaces").status_code == 401


def test_audit(site):
    cont_id = ids(site.mgr)["Containers"]
    add(site, UNCLE, "Containers", "operator")
    add(site, "aud@example.com", "Containers", "auditor")
    c = sign_in(site, UNCLE)
    c.post(f"{P}/approvals/x/approve")
    c.put(f"{P}/modules/ops", json={"enabled": False})  # refused, still logged
    assert c.get("/auth/audit").status_code == 403

    a = sign_in(site, "aud@example.com")
    entries = a.get("/auth/audit").json()["entries"]
    paths = [(e.get("path"), e.get("status")) for e in entries]
    assert (f"{P}/modules/ops", 403) in paths
    assert any(p == f"{P}/approvals/x/approve" for p, _ in paths)
    assert all(e.get("workspace") == cont_id for e in entries)
    # Bodies are never logged, and sign-ins are only for the owner to read.
    assert "enabled" not in json.dumps(entries)
    o = sign_in(site, OWNER)
    events = [e.get("event") for e in o.get("/auth/audit").json()["entries"]]
    assert "signed in" in events


def test_needed_role_table():
    nr = H.needed_role
    assert nr("POST", "/v1/chat/completions") == "operator"
    assert nr("GET", f"{P}/health/today") is None
    assert nr("GET", f"{P}/store/overview") == "viewer"
    assert nr("POST", f"{P}/store/connect") == "admin"
    assert nr("POST", f"{P}/store/refresh") == "operator"
    assert nr("PUT", f"{P}/workforce/store") == "admin"
    assert nr("POST", f"{P}/workforce/store/task") == "operator"
    assert nr("PUT", f"{P}/voice/elevenlabs") == "owner"
    assert nr("GET", "/v1/models") == "owner"
    assert nr("GET", f"{P}/settings") == "viewer"
    assert nr("PUT", f"{P}/settings") == "owner"


# -- backups ---------------------------------------------------------------------


def test_backup_and_restore(tmp_path):
    home = tmp_path / "data"
    (home / "workspaces" / "shop").mkdir(parents=True)
    (home / "workspaces" / "shop" / "secrets.json").write_text('{"k": "v"}')
    (home / "workspaces.json").write_text("{}")
    (home / "backups").mkdir()
    (home / "backups" / "old.backup").write_text("x")
    key = Fernet.generate_key().decode()

    with pytest.raises(H.HostedError, match="BACKUP_KEY"):
        H.backup(home, tmp_path / "out", "")
    made = [H.backup(home, tmp_path / "out", key, keep=2) for _ in range(3)]
    assert b'"k"' not in made[-1].read_bytes()  # encrypted
    assert len(list((tmp_path / "out").glob("*.backup"))) <= 2

    with pytest.raises(H.HostedError, match="Wrong backup key"):
        H.restore(made[-1], tmp_path / "r1", Fernet.generate_key().decode())
    assert H.restore(made[-1], tmp_path / "r2", key) == 2
    assert (tmp_path / "r2" / "workspaces" / "shop" / "secrets.json").exists()
    assert not (tmp_path / "r2" / "backups").exists()
    with pytest.raises(H.HostedError, match="empty folder"):
        H.restore(made[-1], tmp_path / "r2", key)


def test_chat_uses_the_askers_workspace(site):
    cont_id = ids(site.mgr)["Containers"]
    add(site, UNCLE, "Containers", "operator")
    add(site, "viewer@example.com", "Containers", "viewer")
    seen = []
    site.mgr.chat_for = lambda viewer: seen.append(viewer.active)
    c = sign_in(site, UNCLE)
    # No chat route in this small app: the gate still runs first.
    c.post("/v1/chat/completions", json={"messages": []})
    assert seen == [cont_id]
    v = sign_in(site, "viewer@example.com")
    assert v.post("/v1/chat/completions", json={}).status_code == 403
    assert seen == [cont_id]


def test_fresh_install_lets_the_owner_in(tmp_path, issuer):
    from openjarvis.modules.workspaces import WorkspaceManager
    from openjarvis.personal.store import PersonalStore

    fresh = WorkspaceManager(
        tmp_path / "srv",
        PersonalStore(tmp_path / "srv" / "personal.json"),
        use_system_keyring=False,
    )
    app = FastAPI()
    app.state.personal_store = fresh.personal_store
    app.state.workspaces = fresh
    app.include_router(router)
    hosted = H.install(app, fresh, env=ENV)
    hosted.oidc._http = httpx.Client(transport=issuer.transport())
    site = SimpleNamespace(app=app, hosted=hosted, mgr=fresh, issuer=issuer)
    c = sign_in(site, OWNER)
    assert (
        c.last.status_code == 302 and "signin_error" not in c.last.headers["location"]
    )
    names = [w["name"] for w in c.get(f"{P}/workspaces").json()["workspaces"]]
    assert names == ["Shared business"]  # never the Personal workspace
    r = c.post(f"{P}/workspaces", json={"name": "Peptides", "template": "peptides"})
    assert r.status_code == 200, r.text
    assert {w["name"] for w in r.json()["workspaces"]} == {
        "Shared business",
        "Peptides",
    }
