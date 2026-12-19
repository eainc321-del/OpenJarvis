"""Shared hosted mode: sign-in, members and roles, audit, backups (ADR 0021).

Off unless ``ALFRED_HOSTED=1``. ALFRED on the owner's PC never uses any of
this: it stays bound to 127.0.0.1 with no sign-in, as before.

A hosted ALFRED is a *separate* install on a server the owner controls, for
the business workspaces the owner shares with family. In it:

- everyone signs in with OpenID Connect (Google by default; any standard
  provider works by changing the issuer and client id);
- only people the owner (or a workspace admin) added can get in, and each
  sees only the workspaces they are a member of, with a role in each:
  owner, admin, operator, viewer or auditor (ADR 0007);
- the Personal workspace and health data are never reachable at all;
- every change is written to an audit log; backups are encrypted.

Settings come from environment variables only, so no secret is ever in a
file in the repository::

    ALFRED_HOSTED=1
    ALFRED_PUBLIC_URL=https://alfred.example.com
    ALFRED_OWNER_EMAIL=owner@example.com
    ALFRED_OIDC_CLIENT_ID=...            # from the provider's console
    ALFRED_OIDC_CLIENT_SECRET=...        # never logged, never shown
    ALFRED_OIDC_ISSUER=https://accounts.google.com   # the default
    ALFRED_BACKUP_KEY=...                # for encrypted backups
"""

from __future__ import annotations

import asyncio
import base64
import contextvars
import hashlib
import io
import json
import logging
import os
import re
import secrets
import sys
import tarfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlencode, urlparse

from openjarvis.modules.executive.jsonfile import JsonFile

logger = logging.getLogger(__name__)

ROLES = ("owner", "admin", "operator", "viewer", "auditor")
RANK = {"auditor": 0, "viewer": 0, "operator": 1, "admin": 2, "owner": 3}
ROLE_TEXT = {
    "owner": "Everything, including adding admins.",
    "admin": "Settings, connections and members (not owners).",
    "operator": "Day-to-day work: approvals, tasks, chat. No settings.",
    "viewer": "Can look, can't change anything.",
    "auditor": "Can look and read the audit log.",
}
COOKIE = "alfred_session"
SESSION_DAYS = 7
LOGIN_TTL = 600  # seconds to finish signing in
MAX_PENDING = 200
AUDIT_MAX = 5000
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,24}$")
GOOGLE = "https://accounts.google.com"

# Who is asking, for this request only (None on the owner's PC and in the
# background monitor, which see every workspace as before).
CURRENT: contextvars.ContextVar[Optional["Viewer"]] = contextvars.ContextVar(
    "alfred_viewer", default=None
)


class HostedError(Exception):
    """Something the person can read and fix (bad setting, refused sign-in)."""


# -- settings -------------------------------------------------------------------


@dataclass
class HostedConfig:
    public_url: str
    owner: str
    client_id: str
    client_secret: str = field(repr=False)
    issuer: str = GOOGLE

    @property
    def redirect_uri(self) -> str:
        return self.public_url.rstrip("/") + "/auth/callback"

    @property
    def provider(self) -> str:
        return "Google" if self.issuer.rstrip("/") == GOOGLE else "your sign-in"

    @classmethod
    def from_env(cls, env: Optional[dict] = None) -> Optional["HostedConfig"]:
        """The settings, None when hosted mode is off, HostedError if half set."""
        env = os.environ if env is None else env
        if str(env.get("ALFRED_HOSTED", "")).strip().lower() not in (
            "1",
            "true",
            "yes",
            "on",
        ):
            return None
        cfg = cls(
            public_url=str(env.get("ALFRED_PUBLIC_URL", "")).strip().rstrip("/"),
            owner=str(env.get("ALFRED_OWNER_EMAIL", "")).strip().lower(),
            client_id=str(env.get("ALFRED_OIDC_CLIENT_ID", "")).strip(),
            client_secret=str(env.get("ALFRED_OIDC_CLIENT_SECRET", "")).strip(),
            issuer=str(env.get("ALFRED_OIDC_ISSUER", "") or GOOGLE).strip().rstrip("/"),
        )
        cfg.check()
        return cfg

    def check(self) -> None:
        url = urlparse(self.public_url)
        local = url.hostname in ("localhost", "127.0.0.1")
        if url.scheme != "https" and not (url.scheme == "http" and local):
            raise HostedError("ALFRED_PUBLIC_URL must be an https:// address.")
        if not EMAIL_RE.match(self.owner):
            raise HostedError("ALFRED_OWNER_EMAIL must be the owner's sign-in email.")
        if not self.client_id or not self.client_secret:
            raise HostedError(
                "ALFRED_OIDC_CLIENT_ID and ALFRED_OIDC_CLIENT_SECRET are needed."
            )
        if urlparse(self.issuer).scheme != "https":
            raise HostedError("ALFRED_OIDC_ISSUER must be an https:// address.")

    @property
    def secure_cookie(self) -> bool:
        return self.public_url.startswith("https://")


# -- ID token checks (RS256, no extra dependency) -------------------------------


def _b64(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _rsa_key(jwk: dict):
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers

    n = int.from_bytes(_b64(jwk["n"]), "big")
    e = int.from_bytes(_b64(jwk["e"]), "big")
    return RSAPublicNumbers(e, n).public_key()


def verify_id_token(
    token: str,
    keys: Callable[[bool], list[dict]],
    *,
    issuer: str,
    client_id: str,
    nonce: str,
    now: Optional[float] = None,
) -> dict:
    """Check an ID token's signature and claims; return the claims.

    ``keys(refresh)`` gives the provider's JWKS keys (refresh=True after a
    key id it didn't know, since providers rotate keys).
    """
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    now = time.time() if now is None else now
    try:
        head_b64, body_b64, sig_b64 = token.split(".")
        header = json.loads(_b64(head_b64))
        claims = json.loads(_b64(body_b64))
        signature = _b64(sig_b64)
    except (ValueError, TypeError) as exc:
        raise HostedError("The sign-in token was malformed.") from exc
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise HostedError("The sign-in token was malformed.")
    if header.get("alg") != "RS256":
        raise HostedError("The sign-in token used an unexpected algorithm.")
    kid = header.get("kid")

    def find(refresh: bool) -> Optional[dict]:
        for k in keys(refresh):
            if k.get("kty") == "RSA" and (kid is None or k.get("kid") == kid):
                return k
        return None

    jwk = find(False) or find(True)
    if jwk is None:
        raise HostedError("The sign-in token's key is unknown.")
    try:
        _rsa_key(jwk).verify(
            signature,
            f"{head_b64}.{body_b64}".encode("ascii"),
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
    except (InvalidSignature, ValueError, KeyError) as exc:
        raise HostedError("The sign-in token's signature is wrong.") from exc

    issuers = {issuer.rstrip("/")}
    if issuer.rstrip("/") == GOOGLE:
        issuers.add("accounts.google.com")  # Google uses both spellings
    if str(claims.get("iss", "")).rstrip("/") not in issuers:
        raise HostedError("The sign-in token came from the wrong provider.")
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    if client_id not in auds:
        raise HostedError("The sign-in token was for another app.")
    if len(auds) > 1 and claims.get("azp") != client_id:
        raise HostedError("The sign-in token was for another app.")
    try:
        exp = float(claims["exp"])
        iat = float(claims.get("iat", now))
    except (KeyError, TypeError, ValueError) as exc:
        raise HostedError("The sign-in token has no expiry.") from exc
    if exp < now - 60:
        raise HostedError("The sign-in token has expired. Sign in again.")
    if iat > now + 300:
        raise HostedError("The sign-in token is from the future.")
    if not nonce or not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise HostedError("The sign-in didn't match this browser. Try again.")
    email = str(claims.get("email", "")).strip().lower()
    verified = claims.get("email_verified")
    if not email or verified not in (True, "true"):
        raise HostedError("Your sign-in has no verified email address.")
    claims["email"] = email
    return claims


class OIDC:
    """Authorization code + PKCE against a standard OpenID Connect provider."""

    def __init__(self, cfg: HostedConfig, http: Any = None) -> None:
        self.cfg = cfg
        self._http = http
        self._discovery: Optional[dict] = None
        self._disc_at = 0.0
        self._jwks: list[dict] = []
        self._jwks_at = 0.0
        self._lock = threading.Lock()

    def _client(self):
        if self._http is None:
            import httpx

            self._http = httpx.Client(timeout=10.0, follow_redirects=False)
        return self._http

    def discovery(self) -> dict:
        with self._lock:
            if self._discovery and time.time() - self._disc_at < 3600:
                return self._discovery
        url = self.cfg.issuer.rstrip("/") + "/.well-known/openid-configuration"
        resp = self._client().get(url)
        if resp.status_code != 200:
            raise HostedError("Could not reach the sign-in provider.")
        data = resp.json()
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if urlparse(str(data.get(key, ""))).scheme != "https":
                raise HostedError("The sign-in provider's settings look wrong.")
        with self._lock:
            self._discovery, self._disc_at = data, time.time()
        return data

    def keys(self, refresh: bool = False) -> list[dict]:
        with self._lock:
            fresh = time.time() - self._jwks_at < 3600
            # A refresh at most once a minute, so a bad token can't hammer it.
            if self._jwks and (fresh and not refresh):
                return self._jwks
            if self._jwks and refresh and time.time() - self._jwks_at < 60:
                return self._jwks
        resp = self._client().get(self.discovery()["jwks_uri"])
        if resp.status_code != 200:
            raise HostedError("Could not read the sign-in provider's keys.")
        keys = [k for k in (resp.json().get("keys") or []) if isinstance(k, dict)]
        with self._lock:
            self._jwks, self._jwks_at = keys, time.time()
        return keys

    def login_url(self, state: str, nonce: str, verifier: str) -> str:
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        query = {
            "response_type": "code",
            "client_id": self.cfg.client_id,
            "redirect_uri": self.cfg.redirect_uri,
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return self.discovery()["authorization_endpoint"] + "?" + urlencode(query)

    def finish(self, code: str, verifier: str, nonce: str) -> dict:
        resp = self._client().post(
            self.discovery()["token_endpoint"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.cfg.redirect_uri,
                "client_id": self.cfg.client_id,
                "client_secret": self.cfg.client_secret,
                "code_verifier": verifier,
            },
            headers={"Accept": "application/json"},
        )
        if resp.status_code != 200:
            raise HostedError("The sign-in provider refused the sign-in.")
        token = (resp.json() or {}).get("id_token")
        if not isinstance(token, str):
            raise HostedError("The sign-in provider sent no ID token.")
        return verify_id_token(
            token,
            self.keys,
            issuer=self.cfg.issuer,
            client_id=self.cfg.client_id,
            nonce=nonce,
        )


# -- members, sessions, audit ---------------------------------------------------


@dataclass
class Viewer:
    """The signed-in person for one request."""

    email: str
    roles: dict[str, str]  # workspace id -> role
    active: str
    is_owner: bool = False

    def role(self, ws_id: Optional[str] = None) -> str:
        return self.roles.get(ws_id or self.active, "")


class Members:
    """Who may use which shared workspace, and their role there."""

    def __init__(self, folder: Path, owner: str, workspaces: Callable[[], list]):
        self.file = JsonFile(Path(folder) / "members.json", {})
        self.owner = owner.lower()
        self.workspaces = workspaces  # () -> business workspaces, as Workspace

    def _data(self) -> dict:
        data = self.file.read()
        data.setdefault("members", {})
        data.setdefault("active", {})
        return data

    def _shared(self) -> list:
        return [w for w in self.workspaces() if w.kind == "business"]

    def roles_for(self, email: str) -> dict[str, str]:
        email = email.lower()
        shared = [w.id for w in self._shared()]
        if email == self.owner:
            return {ws: "owner" for ws in shared}
        members = self._data()["members"]
        out = {}
        for ws in shared:
            role = (members.get(ws) or {}).get(email)
            if role in ROLES:
                out[ws] = role
        return out

    def listing(self, ws_id: str) -> list[dict]:
        rows = [{"email": self.owner, "role": "owner", "fixed": True}]
        for email, role in sorted((self._data()["members"].get(ws_id) or {}).items()):
            if email != self.owner:
                rows.append({"email": email, "role": role, "fixed": False})
        return rows

    def set(self, by: Viewer, ws_id: str, email: str, role: str) -> None:
        email = email.strip().lower()
        if not EMAIL_RE.match(email):
            raise HostedError("That isn't an email address.")
        if role not in ROLES:
            raise HostedError("Pick owner, admin, operator, viewer or auditor.")
        if ws_id not in {w.id for w in self._shared()}:
            raise KeyError(ws_id)
        mine = by.role(ws_id)
        if RANK.get(mine, -1) < RANK["admin"]:
            raise PermissionError("Only an admin or the owner can add people.")
        if email == self.owner:
            raise HostedError("The owner's access can't be changed.")
        if RANK[role] >= RANK["admin"] and mine != "owner":
            raise PermissionError("Only the owner can make someone an admin.")
        with self.file.lock:
            data = self._data()
            current = (data["members"].get(ws_id) or {}).get(email)
            if current in ("admin", "owner") and mine != "owner":
                raise PermissionError("Only the owner can change an admin.")
            data["members"].setdefault(ws_id, {})[email] = role
            self.file.write(data)

    def remove(self, by: Viewer, ws_id: str, email: str) -> None:
        email = email.strip().lower()
        mine = by.role(ws_id)
        if RANK.get(mine, -1) < RANK["admin"]:
            raise PermissionError("Only an admin or the owner can remove people.")
        if email == self.owner:
            raise HostedError("The owner can't be removed.")
        with self.file.lock:
            data = self._data()
            current = (data["members"].get(ws_id) or {}).get(email)
            if current is None:
                raise KeyError(email)
            if current in ("admin", "owner") and mine != "owner":
                raise PermissionError("Only the owner can remove an admin.")
            del data["members"][ws_id][email]
            self.file.write(data)

    def forget_workspace(self, ws_id: str) -> None:
        with self.file.lock:
            data = self._data()
            data["members"].pop(ws_id, None)
            self.file.write(data)

    def chosen(self, email: str) -> str:
        return str(self._data()["active"].get(email.lower(), ""))

    def choose(self, email: str, ws_id: str) -> None:
        with self.file.lock:
            data = self._data()
            data["active"][email.lower()] = ws_id
            self.file.write(data)


class Sessions:
    """Signed-in browsers. Only a hash of each session id is kept on disk."""

    def __init__(self, folder: Path, clock: Callable[[], float] = time.time):
        self.file = JsonFile(Path(folder) / "sessions.json", {})
        self.clock = clock

    @staticmethod
    def _hash(sid: str) -> str:
        return hashlib.sha256(sid.encode()).hexdigest()

    def start(self, email: str) -> str:
        sid = secrets.token_urlsafe(32)
        now = self.clock()
        with self.file.lock:
            data = {
                k: v
                for k, v in self.file.read().items()
                if isinstance(v, dict) and v.get("exp", 0) > now
            }
            data[self._hash(sid)] = {
                "email": email.lower(),
                "exp": now + SESSION_DAYS * 86400,
                "at": now,
            }
            self.file.write(data)
        return sid

    def email(self, sid: str) -> str:
        if not sid or len(sid) > 100:
            return ""
        row = self.file.read().get(self._hash(sid))
        if not isinstance(row, dict) or row.get("exp", 0) <= self.clock():
            return ""
        return str(row.get("email", ""))

    def end(self, sid: str) -> None:
        with self.file.lock:
            data = self.file.read()
            if data.pop(self._hash(sid), None) is not None:
                self.file.write(data)

    def end_all(self, email: str) -> None:
        with self.file.lock:
            data = {
                k: v
                for k, v in self.file.read().items()
                if not (isinstance(v, dict) and v.get("email") == email.lower())
            }
            self.file.write(data)


class Audit:
    """Who did what, when. Bodies are never logged, only the route."""

    def __init__(self, folder: Path, clock: Callable[[], float] = time.time):
        self.path = Path(folder) / "audit.jsonl"
        self.clock = clock
        self._lock = threading.Lock()

    def add(self, **entry: Any) -> None:
        entry = {"at": round(self.clock(), 3), **entry}
        line = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
            self._trim()

    def _trim(self) -> None:
        try:
            if self.path.stat().st_size < AUDIT_MAX * 120:
                return
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
        if len(lines) > AUDIT_MAX:
            self.path.write_text("\n".join(lines[-AUDIT_MAX:]) + "\n", "utf-8")

    def entries(self, workspaces: Optional[set] = None, limit: int = 200) -> list:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in reversed(lines):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if workspaces is not None and e.get("workspace") not in workspaces:
                continue
            out.append(e)
            if len(out) >= limit:
                break
        return out


# -- what each role may do ------------------------------------------------------

# Under /v1/personal/: what a member of a shared workspace may reach at all.
SHARED = {
    "modules",
    "store",
    "approvals",
    "workspaces",
    "workspace-templates",
    "workspaces-active",
    "notifications",
    "markets",
    "briefing",
    "alerts",
    "workforce",
    "integrations",
    "executive",
    "memory",
    "email",
    "ops",
    "whatsapp",
    "content",
}
# Never in a hosted install: health stays on the owner's own PC (ADR 0015),
# and the wake word listens on the owner's own microphone.
NEVER = {"health", "events", "heartbeat", "busy", "trigger", "state"}
# The owner's assistant settings members' apps read to start (never write).
READABLE = {"status", "settings", "system-prompt"}
# Writes that change settings, keys, connections or people: admin and up.
ADMIN_WRITES = [
    re.compile(p)
    for p in (
        r"^/modules(/|$)",
        r"^/integrations(/|$)",
        r"^/workspaces/",
        r"^/store/(connect|disconnect|settings|stores)",
        r"^/markets/(key|history-key|settings|research-settings)",
        r"^/workforce/[^/]+$",
        r"^/email/(connect|disconnect|settings|account|accounts|automation)",
        r"^/ops/(connect|disconnect|settings|key)",
        r"^/whatsapp/(settings|delete|forget)",
        r"^/content/(settings|keys?)",
        r"^/notifications/settings",
        r"^/briefing/schedule",
    )
]
PREFIX = "/v1/personal"
CHAT = "/v1/chat/completions"
SAFE = ("GET", "HEAD", "OPTIONS")


def needed_role(method: str, path: str) -> Optional[str]:
    """The least role a request needs, "owner" for owner-only, None = refused."""
    if path == CHAT:
        return "operator"
    if not path.startswith(PREFIX + "/"):
        return "owner"  # install-wide settings: only the owner
    rest = path[len(PREFIX) :]
    seg = rest.strip("/").split("/", 1)[0]
    if seg in NEVER:
        return None
    if seg in READABLE and method in SAFE:
        return "viewer"  # the assistant's name and manner, for everyone's app
    if seg not in SHARED:
        return "owner"  # costs, background, profile, voice, settings
    if method in SAFE:
        return "viewer"
    if rest == "/workspaces" and method == "POST":
        return "owner"  # a new shared workspace
    if rest == "/workspaces-active":
        return "viewer"  # each person picks their own; changes nobody else's
    if any(p.match(rest) for p in ADMIN_WRITES):
        return "admin"
    return "operator"


def allowed(viewer: Viewer, need: Optional[str]) -> bool:
    if need is None:
        return False
    if need == "owner":
        return viewer.is_owner
    role = viewer.role()
    if need == "viewer":
        return role in ROLES
    return RANK.get(role, -1) >= RANK[need]


# -- the gate -------------------------------------------------------------------


class Hosted:
    """Everything a hosted install needs, kept on ``app.state.hosted``."""

    def __init__(
        self,
        cfg: HostedConfig,
        mgr: Any,
        folder: Path,
        oidc: Optional[OIDC] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.cfg = cfg
        self.mgr = mgr
        self.clock = clock
        self.members = Members(folder, cfg.owner, mgr.all_workspaces)
        self.sessions = Sessions(folder, clock)
        self.audit = Audit(folder, clock)
        self.oidc = oidc or OIDC(cfg)
        self._pending: dict[str, dict] = {}
        self._plock = threading.Lock()
        self.chat_lock = asyncio.Lock()
        mgr.hosted = self

    # sign-in ------------------------------------------------------------------

    def begin(self, next_path: str = "/") -> str:
        state = secrets.token_urlsafe(24)
        nonce = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(48)
        if not next_path.startswith("/") or next_path.startswith("//"):
            next_path = "/"
        now = self.clock()
        with self._plock:
            self._pending = {k: v for k, v in self._pending.items() if v["exp"] > now}
            if len(self._pending) >= MAX_PENDING:
                raise HostedError("Too many sign-ins at once. Try again shortly.")
            self._pending[state] = {
                "nonce": nonce,
                "verifier": verifier,
                "exp": now + LOGIN_TTL,
                "next": next_path,
            }
        return self.oidc.login_url(state, nonce, verifier)

    def finish(self, state: str, code: str) -> tuple[str, str]:
        """Finish a sign-in: (session id, where to go next)."""
        with self._plock:
            pending = self._pending.pop(state or "", None)
        if pending is None or pending["exp"] < self.clock():
            raise HostedError("That sign-in link has expired. Try again.")
        claims = self.oidc.finish(code, pending["verifier"], pending["nonce"])
        email = claims["email"]
        if not self.members.roles_for(email):
            self.audit.add(email=email, event="sign-in refused", status=403)
            raise PermissionError(
                "This account hasn't been added to any shared workspace. "
                "Ask the owner to add it."
            )
        self.audit.add(email=email, event="signed in", status=200)
        return self.sessions.start(email), pending["next"]

    # each request -------------------------------------------------------------

    def viewer(self, sid: str) -> Optional[Viewer]:
        email = self.sessions.email(sid)
        if not email:
            return None
        roles = self.members.roles_for(email)
        if not roles:
            return None
        active = self.members.chosen(email)
        if active not in roles:
            active = sorted(roles)[0]
        return Viewer(email, roles, active, is_owner=email == self.cfg.owner)

    def me(self, v: Viewer) -> dict:
        names = {w.id: w.name for w in self.mgr.all_workspaces()}
        return {
            "hosted": True,
            "email": v.email,
            "owner": v.is_owner,
            "active": v.active,
            "role": v.role(),
            "roles": ROLE_TEXT,
            "workspaces": [
                {"id": ws, "name": names.get(ws, ws), "role": role}
                for ws, role in sorted(
                    v.roles.items(), key=lambda x: names.get(x[0], "")
                )
            ],
        }


def _cookie(scope: dict) -> str:
    for name, value in scope.get("headers") or []:
        if name == b"cookie":
            for part in value.decode("latin-1").split(";"):
                k, _, v = part.strip().partition("=")
                if k == COOKIE:
                    return v
    return ""


def _header(scope: dict, key: bytes) -> str:
    for name, value in scope.get("headers") or []:
        if name == key:
            return value.decode("latin-1")
    return ""


class HostedGate:
    """ASGI middleware: sign-in, membership and role on every API request."""

    def __init__(self, app: Any, hosted: Hosted) -> None:
        self.app = app
        self.hosted = hosted

    @staticmethod
    def _gated(path: str) -> bool:
        return (
            path.startswith("/v1/")
            or path.startswith("/api/")
            or path in ("/metrics", "/openapi.json", "/docs", "/redoc")
            or path.startswith(("/metrics/", "/docs/", "/redoc/"))
        )

    async def _deny(self, send, status: int, detail: str) -> None:
        body = json.dumps({"detail": detail}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):  # noqa: ANN001
        if scope["type"] == "websocket":
            # Live voice and event streams are local-PC features.
            if self._gated(scope.get("path", "")):
                await send({"type": "websocket.close", "code": 4401})
                return
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        if not self._gated(path):
            return await self.app(scope, receive, send)
        h = self.hosted
        # A cross-site page can't use the session: SameSite=Lax stops the
        # cookie, and any Origin that isn't ours is refused for changes.
        origin = _header(scope, b"origin")
        if method not in SAFE and origin and origin.rstrip("/") != h.cfg.public_url:
            return await self._deny(send, 403, "Requests must come from ALFRED.")
        viewer = h.viewer(_cookie(scope))
        if viewer is None:
            return await self._deny(send, 401, "Sign in first.")
        need = needed_role(method, path)
        if need is None:
            return await self._deny(send, 404, "Not found.")
        if not allowed(viewer, need):
            # Refused changes are logged; refused reads are the app asking
            # for pages a role can't open, and would drown the log.
            if method not in SAFE:
                h.audit.add(
                    email=viewer.email,
                    workspace=viewer.active,
                    method=method,
                    path=path,
                    status=403,
                    event="refused",
                )
            what = "the owner" if need == "owner" else f"the {need} role or above"
            return await self._deny(send, 403, f"That needs {what}.")

        status = {"code": 0}

        async def watch(message):  # noqa: ANN001
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        token = CURRENT.set(viewer)
        try:
            if path == CHAT:
                # One chat at a time, so the assistant's tools belong to the
                # asker's workspace for the whole answer.
                async with h.chat_lock:
                    h.mgr.chat_for(viewer)
                    await self.app(scope, receive, watch)
            else:
                await self.app(scope, receive, watch)
        finally:
            CURRENT.reset(token)
            if method not in SAFE:
                h.audit.add(
                    email=viewer.email,
                    workspace=viewer.active,
                    method=method,
                    path=path,
                    status=status["code"],
                )


# -- wiring ---------------------------------------------------------------------


def install(app: Any, mgr: Any, env: Optional[dict] = None) -> Optional[Hosted]:
    """Add the sign-in routes and the gate when hosted mode is on."""
    from openjarvis.modules.hosted_routes import public_router, router

    app.include_router(public_router)
    cfg = HostedConfig.from_env(env)
    app.state.hosted = None
    if cfg is None:
        return None
    folder = Path(mgr.home) / "hosted"
    hosted = Hosted(cfg, mgr, folder)
    if not any(w.kind == "business" for w in mgr.all_workspaces()):
        # The owner needs one shared workspace to sign in to at all.
        mgr.create("Shared business")
    app.state.hosted = hosted
    app.include_router(router)
    app.add_middleware(HostedGate, hosted=hosted)
    logger.info("Hosted mode: sign-in with %s for %s", cfg.provider, cfg.public_url)
    return hosted


# -- backups --------------------------------------------------------------------

SKIP_DIRS = {"backups", "cache", "__pycache__", "logs"}


def _fernet(key: str):
    from cryptography.fernet import Fernet

    if not key:
        raise HostedError("Set ALFRED_BACKUP_KEY (make one with: backup-key).")
    try:
        return Fernet(key.encode())
    except ValueError as exc:
        raise HostedError("ALFRED_BACKUP_KEY isn't a valid backup key.") from exc


def backup(home: Path, out_dir: Path, key: str, keep: int = 14) -> Path:
    """An encrypted copy of the whole data folder; keeps the newest ``keep``."""
    f = _fernet(key)
    home, out_dir = Path(home), Path(out_dir)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in sorted(home.rglob("*")):
            rel = path.relative_to(home)
            if rel.parts and rel.parts[0] in SKIP_DIRS:
                continue
            if path.is_file() and not path.is_symlink():
                tar.add(path, arcname=str(rel), recursive=False)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    target = out_dir / f"alfred-{stamp}.backup"
    tmp = target.with_suffix(".part")
    tmp.write_bytes(f.encrypt(buf.getvalue()))
    os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    old = sorted(out_dir.glob("alfred-*.backup"))
    for stale in old[: max(0, len(old) - keep)]:
        stale.unlink(missing_ok=True)
    return target


def restore(archive: Path, home: Path, key: str) -> int:
    """Unpack a backup into an *empty* folder; returns the number of files."""
    f = _fernet(key)
    home = Path(home)
    if home.exists() and any(home.iterdir()):
        raise HostedError("Restore into an empty folder, then point ALFRED at it.")
    from cryptography.fernet import InvalidToken

    try:
        data = f.decrypt(Path(archive).read_bytes())
    except InvalidToken as exc:
        raise HostedError("Wrong backup key, or the backup is damaged.") from exc
    home.mkdir(parents=True, exist_ok=True)
    count = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar.getmembers():
            target = (home / member.name).resolve()
            if not member.isfile() or home.resolve() not in target.parents:
                continue  # only plain files, only inside the folder
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tar.extractfile(member)
            if src is None:
                continue
            target.write_bytes(src.read())
            os.chmod(target, 0o600)
            count += 1
    return count


def main(argv: Optional[list[str]] = None) -> int:
    """``python -m openjarvis.modules.hosted backup|restore|backup-key``."""
    import argparse

    p = argparse.ArgumentParser(prog="alfred-hosted")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("backup-key", help="print a new backup key")
    b = sub.add_parser("backup", help="encrypted backup of the data folder")
    b.add_argument("out_dir")
    b.add_argument("--keep", type=int, default=14)
    r = sub.add_parser("restore", help="restore a backup into an empty folder")
    r.add_argument("archive")
    r.add_argument("folder")
    args = p.parse_args(argv)
    if args.cmd == "backup-key":
        from cryptography.fernet import Fernet

        print(Fernet.generate_key().decode())
        return 0
    key = os.environ.get("ALFRED_BACKUP_KEY", "")
    try:
        if args.cmd == "backup":
            from openjarvis.core.paths import get_config_dir

            print(backup(Path(get_config_dir()), Path(args.out_dir), key, args.keep))
        else:
            n = restore(Path(args.archive), Path(args.folder), key)
            print(f"Restored {n} files")
    except HostedError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
