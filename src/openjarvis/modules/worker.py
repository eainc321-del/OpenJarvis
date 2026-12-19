"""The cloud worker: ALFRED keeps checking while the PC is off.

A worker is this same program running on a small server the owner rents
(``docker compose up`` from ``deploy/worker``). It holds only what the owner
moves there, runs the same background checks as the PC (``monitor.py``),
and sends pop-ups to the owner's phone (``push.py``). It never sends email,
changes a shop or approves anything: it has no approvals inbox and no chat.

Pairing
    The worker makes a random pairing code on its first start. It is never
    written to a log: the owner shows it with the ``code`` command on the
    server (see deploy/worker/README.md) and pastes the worker's address and
    that code into ALFRED on the PC. Two keys are derived from the code
    (HKDF-SHA256): one to prove who is calling, one to encrypt everything
    sent either way (Fernet), so the worker's settings and keys are never
    readable in transit, even to a proxy in front of it.

What moves
    Per workspace, the owner picks modules from those the worker can run:
    shops, email, the business system, markets and glucose. Glucose moves
    only with an extra yes. For each, its settings and its own keys go;
    nothing else from the PC does (no chats, no memory, no approvals, no AI
    keys). Notification settings and the phone topic go too, so the worker
    follows the same priorities and quiet hours.

At rest on the worker
    Keys are kept in a file encrypted with ``ALFRED_WORKER_KEY``, a key the
    owner makes and keeps (``python -m openjarvis.modules.worker newkey``).
    Without it the worker doesn't start. Unlinking from the PC tells the
    worker to forget everything.

Back on the PC
    While the worker answers, the PC leaves phone pushes for the moved
    modules to it (no double pushes) and, every few minutes, brings back
    what the worker raised, into the notifications list (no second pop-up).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets as _secrets
import shutil
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
from fastapi import FastAPI, HTTPException, Request, Response

from openjarvis.modules.integrations import HEALTH

logger = logging.getLogger(__name__)

VERSION = 1
PAIR_SECRET = "worker_pair_code"
HEALTH_KEY = "worker"
REACHABLE_FOR = 15 * 60  # seconds after the last good contact
RESYNC_EVERY = 6 * 3600
WORKER_MODULES = ("store", "email", "ops", "markets", "health")
NEEDS_YES = ("health",)
# Which of a workspace's keys each module needs on the worker. Store keys for
# encrypted local data are left behind: the worker makes its own.
SECRET_PREFIXES: dict[str, tuple[str, ...]] = {
    "store": ("shopify_",),
    "email": ("email_app_password",),
    "ops": ("ops_api_token",),
    "markets": ("finnhub_api_key", "twelvedata_api_key"),
    "health": ("librelinkup_", "nightscout_token"),
}
_LOCAL = re.compile(r"^http://(127\.0\.0\.1|localhost|testserver)(:\d+)?$")


class WorkerError(RuntimeError):
    pass


# -- keys ------------------------------------------------------------------------


def new_code() -> str:
    return _secrets.token_urlsafe(32)


def derive(code: str) -> tuple[str, Any]:
    """(auth token, Fernet) from a pairing code."""
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    def one(info: bytes) -> bytes:
        return HKDF(
            algorithm=hashes.SHA256(), length=32, salt=b"alfred-worker-v1", info=info
        ).derive(code.strip().encode())

    auth = one(b"auth").hex()
    box = Fernet(base64.urlsafe_b64encode(one(b"sync")))
    return auth, box


def _seal(box, data: Any) -> bytes:
    return box.encrypt(json.dumps(data).encode())


def _open(box, token: bytes) -> Any:
    from cryptography.fernet import InvalidToken

    try:
        return json.loads(box.decrypt(token))
    except (InvalidToken, ValueError) as exc:
        raise WorkerError("Couldn't read that: wrong pairing code?") from exc


def valid_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not (url.startswith("https://") or _LOCAL.match(url)):
        raise ValueError("The worker's address must start with https://")
    if len(url) > 200:
        raise ValueError("That address is too long.")
    return url


def secret_module(name: str) -> Optional[str]:
    for module, prefixes in SECRET_PREFIXES.items():
        if any(name == p or name.startswith(p) for p in prefixes):
            return module
    return None


# -- on the PC: the link to the worker -----------------------------------------


class WorkerLink:
    def __init__(
        self,
        mgr,  # WorkspaceManager
        client_factory: Optional[Callable[[str], httpx.Client]] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.mgr = mgr
        self.path = Path(mgr.home) / "worker.json"
        self.client_factory = client_factory
        self.clock = clock
        self._lock = threading.RLock()

    # -- file --------

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".worker-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _set(self, **values: Any) -> dict:
        with self._lock:
            d = self._read()
            d.update(values)
            self._write(d)
            return d

    def code(self) -> str:
        return self.mgr.personal_store.get_secret(PAIR_SECRET) or ""

    def configured(self) -> bool:
        return bool(self._read().get("url") and self.code())

    # -- talking to it --------

    def _client(self, url: str) -> httpx.Client:
        if self.client_factory is not None:
            return self.client_factory(url)
        return httpx.Client(base_url=url, timeout=20)

    def _call(
        self,
        method: str,
        path: str,
        body: Any = None,
        url: str = "",
        code: str = "",
        params: Optional[dict] = None,
    ) -> Any:
        url = url or self._read().get("url", "")
        code = code or self.code()
        if not url or not code:
            raise WorkerError("Link a worker first.")
        auth, box = derive(code)
        headers = {"Authorization": f"Bearer {auth}"}
        content = _seal(box, body) if body is not None else None
        try:
            with self._client(url) as c:
                r = c.request(
                    method, path, content=content, headers=headers, params=params
                )
        except httpx.HTTPError as exc:
            msg = f"Couldn't reach the worker ({type(exc).__name__})."
            HEALTH.failed(HEALTH_KEY, msg)
            self._set(last_error=msg)
            raise WorkerError(msg) from exc
        if r.status_code == 401:
            msg = "The worker refused the pairing code."
            HEALTH.failed(HEALTH_KEY, msg)
            self._set(last_error=msg)
            raise WorkerError(msg)
        if r.status_code >= 400:
            msg = f"The worker answered {r.status_code}."
            HEALTH.failed(HEALTH_KEY, msg)
            self._set(last_error=msg)
            raise WorkerError(msg)
        HEALTH.ok(HEALTH_KEY)
        self._set(last_contact=self.clock(), last_error="")
        if r.headers.get("content-type", "").startswith("application/json"):
            return r.json()
        return _open(box, r.content)

    # -- the owner's choices --------

    def eligible(self) -> list[dict]:
        """Per workspace: the modules the worker can run, and whether each is on."""
        from openjarvis.modules.registry import CATALOG

        names = {m.id: m.name for m in CATALOG}
        chosen = self._read().get("chosen") or {}
        out = []
        for ws in self.mgr.list():
            rt = self.mgr.runtime(ws.id)
            on = set(rt.active_alert_modules())
            listing = {m["id"]: m for m in rt.modules.listing(ws.kind)}
            mods = [
                {
                    "id": m,
                    "name": names.get(m, m),
                    "on": m in on,
                    "moved": m in (chosen.get(ws.id) or []),
                    "needs_yes": m in NEEDS_YES,
                }
                for m in WORKER_MODULES
                if m in listing
            ]
            if mods:
                out.append({"id": ws.id, "name": ws.name, "modules": mods})
        return out

    def status(self) -> dict:
        d = self._read()
        now = self.clock()
        contact = d.get("last_contact") or 0
        reachable = bool(contact) and now - contact < REACHABLE_FOR
        return {
            "configured": self.configured(),
            "url": d.get("url", ""),
            "chosen": d.get("chosen") or {},
            "health_ok": bool(d.get("health_ok")),
            "last_sync": d.get("last_sync"),
            "last_contact": contact or None,
            "last_pull": d.get("last_pull"),
            "reachable": reachable,
            "error": d.get("last_error", ""),
            "remote": d.get("remote") or None,
            "eligible": self.eligible(),
            "pending_sync": self.configured() and d.get("synced_hash") != self._hash(),
        }

    def link(self, url: str, code: str) -> dict:
        url = valid_url(url)
        code = (code or "").strip()
        if len(code) < 20:
            raise ValueError(
                "Paste the whole pairing code (the worker's 'code' command shows it)."
            )
        remote = self._call("GET", "/v1/worker/status", url=url, code=code)
        self.mgr.personal_store.set_secret(PAIR_SECRET, code)
        self._set(url=url, remote=remote, synced_hash="")
        return self.status()

    def unlink(self) -> dict:
        if self.configured():
            try:
                self._call("POST", "/v1/worker/forget", body={})
            except WorkerError:
                logger.info("Worker unreachable while unlinking; forgetting here only")
        self.mgr.personal_store.set_secret(PAIR_SECRET, "")
        with self._lock:
            self._write({})
        return self.status()

    def choose(self, chosen: dict[str, list[str]], health_ok: bool = False) -> dict:
        allowed = {w["id"]: {m["id"] for m in w["modules"]} for w in self.eligible()}
        clean: dict[str, list[str]] = {}
        for ws_id, mods in (chosen or {}).items():
            if ws_id not in allowed:
                raise ValueError("No such workspace.")
            bad = set(mods) - allowed[ws_id]
            if bad:
                raise ValueError(f"The worker can't run {', '.join(sorted(bad))}.")
            if any(m in NEEDS_YES for m in mods) and not health_ok:
                raise ValueError(
                    "Glucose moves only if you confirm: readings and your "
                    "LibreLinkUp login would be kept on the worker."
                )
            if mods:
                clean[ws_id] = sorted(set(mods))
        self._set(chosen=clean, health_ok=bool(health_ok))
        return self.status()

    # -- what goes --------

    def bundle(self) -> dict:
        d = self._read()
        chosen = d.get("chosen") or {}
        spaces = []
        for ws in self.mgr.list():
            mods = chosen.get(ws.id) or []
            if not mods:
                continue
            rt = self.mgr.runtime(ws.id)
            box = self.mgr._secrets(ws.id).box
            settings = {m: rt.modules.get(m) for m in mods}
            keys = {}
            for name in box.names():
                if secret_module(name) in mods:
                    value = box.get(name)
                    if value:
                        keys[name] = value
            spaces.append(
                {
                    "id": ws.id,
                    "name": ws.name,
                    "kind": ws.kind,
                    "modules": settings,
                    "secrets": keys,
                }
            )
        n = self.mgr.notifications.settings()
        push = self.mgr.push.settings()
        from openjarvis.modules.push import SECRET_TOKEN, SECRET_TOPIC

        return {
            "v": VERSION,
            "workspaces": spaces,
            "notifications": {
                "quiet": n["quiet"],
                "daily_cap": n["daily_cap"],
                "categories": {c["id"]: c["priority"] for c in n["categories"]},
            },
            "push": {
                "enabled": push["enabled"],
                "server": push["server"],
                "detail": push["detail"],
                "topic": self.mgr.personal_store.get_secret(SECRET_TOPIC) or "",
                "token": self.mgr.personal_store.get_secret(SECRET_TOKEN) or "",
            },
        }

    def _hash(self) -> str:
        try:
            raw = json.dumps(self.bundle(), sort_keys=True).encode()
        except Exception:  # noqa: BLE001 - a module that can't be read
            return ""
        return hashlib.sha256(raw).hexdigest()

    def sync(self) -> dict:
        b = self.bundle()
        reply = self._call(
            "POST", "/v1/worker/sync", body={**b, "sent_at": self.clock()}
        )
        self._set(
            last_sync=self.clock(),
            synced_hash=hashlib.sha256(
                json.dumps(b, sort_keys=True).encode()
            ).hexdigest(),
            remote=reply,
        )
        return self.status()

    def pull(self) -> int:
        after = self._read().get("last_pull") or ""
        items = self._call("GET", "/v1/worker/events", params={"after": after}) or []
        if not isinstance(items, list):
            return 0
        added = self.mgr.notifications.record(items, via="worker")
        newest = max((i.get("at", "") for i in items), default="")
        if newest:
            self._set(last_pull=newest)
        return added

    def tick(self) -> list[dict]:
        """For the monitor: keep the worker current; bring back its alerts."""
        if not self.configured():
            return []
        d = self._read()
        stale = self.clock() - (d.get("last_sync") or 0) > RESYNC_EVERY
        if d.get("chosen") and (stale or d.get("synced_hash") != self._hash()):
            self.sync()
        self.pull()
        return []

    def check(self) -> dict:
        """One read-only call: is the worker there and does it know us?"""
        remote = self._call("GET", "/v1/worker/status")
        self._set(remote=remote)
        return self.status()

    def covered(self) -> set[str]:
        s = self.status()
        if not (s["configured"] and s["reachable"]):
            return set()
        return {f"{ws}:{m}" for ws, mods in s["chosen"].items() for m in mods}


def link_status(mgr) -> dict:
    return mgr.worker.status()


# -- on the worker ----------------------------------------------------------------


class EncryptedFileBackend:
    """Keys in one file, encrypted with the owner's ALFRED_WORKER_KEY."""

    def __init__(self, path: Path, key: str) -> None:
        from cryptography.fernet import Fernet

        self.path = Path(path)
        self.box = Fernet(key.encode() if isinstance(key, str) else key)
        self._lock = threading.Lock()

    def _load(self) -> dict:
        try:
            return json.loads(self.box.decrypt(self.path.read_bytes()))
        except FileNotFoundError:
            return {}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".keys-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(self.box.encrypt(json.dumps(data).encode()))
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def get_password(self, service: str, name: str) -> Optional[str]:
        with self._lock:
            return (self._load().get(service) or {}).get(name)

    def set_password(self, service: str, name: str, value: str) -> None:
        with self._lock:
            data = self._load()
            data.setdefault(service, {})[name] = value
            self._save(data)

    def delete_password(self, service: str, name: str) -> None:
        with self._lock:
            data = self._load()
            (data.get(service) or {}).pop(name, None)
            self._save(data)

    def wipe(self) -> None:
        with self._lock:
            self.path.unlink(missing_ok=True)


class Worker:
    """The worker's own install: workspaces, checks and phone delivery."""

    def __init__(
        self,
        home: Path,
        key: str,
        push_transport: Optional[httpx.BaseTransport] = None,
        runtime_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        from openjarvis.modules.monitor import Monitor
        from openjarvis.modules.notify import label_of
        from openjarvis.modules.push import Push
        from openjarvis.modules.workspaces import WorkspaceManager
        from openjarvis.personal.secrets import SecretBox
        from openjarvis.personal.store import PersonalStore

        if not key:
            raise WorkerError(
                "Set ALFRED_WORKER_KEY first. Make one with: "
                "python -m openjarvis.modules.worker newkey"
            )
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self.keys = EncryptedFileBackend(self.home / "keys.enc", key)
        backend = self.keys

        class _Personal(PersonalStore):
            @property
            def secret_box(self):  # type: ignore[override]
                if getattr(self, "_box", None) is None:
                    self._box = SecretBox(
                        self.secrets_path, "ALFRED", backend=backend, use_system=False
                    )
                return self._box

        self.personal = _Personal(self.home / "personal.json")
        self.mgr = WorkspaceManager(
            self.home,
            self.personal,
            runtime_factory=runtime_factory,
            use_system_keyring=False,
            secret_backend=backend,
        )
        self.mgr.push = Push(
            self.home / "push.json", self.personal, push_transport, labels=label_of
        )
        self.monitor = Monitor(self.mgr, push=self.mgr.push, where="worker")
        self.mgr.monitor = self.monitor
        # No briefings, reminders or approvals here: those stay on the PC.
        self.monitor.update("core", enabled=False)
        self.started = time.time()
        self._lock = threading.RLock()
        code = self.keys.get_password("ALFRED-worker", "pair_code")
        if not code:
            code = new_code()
            self.keys.set_password("ALFRED-worker", "pair_code", code)
            logger.warning(
                "Made a pairing code. Show it with the 'code' command; "
                "it is not written to this log."
            )
        self.auth, self.box = derive(code)

    def code(self) -> str:
        return self.keys.get_password("ALFRED-worker", "pair_code") or ""

    def allowed(self, header: str) -> bool:
        token = header[7:] if header.startswith("Bearer ") else ""
        return hmac.compare_digest(token.encode(), self.auth.encode())

    def status(self) -> dict:
        meta = self._meta()
        spaces = []
        for ws in self.mgr.list():
            mods = self.mgr.runtime(ws.id).active_alert_modules()
            if mods:
                spaces.append({"id": ws.id, "name": ws.name, "modules": mods})
        return {
            "version": VERSION,
            "started": self.started,
            "running": self.monitor.running(),
            "last_sync": meta.get("last_sync"),
            "workspaces": spaces,
            "push": {
                k: v
                for k, v in self.mgr.push.settings().items()
                if k in ("enabled", "server", "detail", "last_sent")
            },
            "jobs": [j for j in self.monitor.jobs() if j["relevant"] and j["enabled"]],
        }

    def _meta(self) -> dict:
        try:
            return json.loads((self.home / "worker-meta.json").read_text())
        except (OSError, ValueError):
            return {}

    def apply(self, bundle: dict) -> dict:
        """Take the PC's chosen workspaces, settings and keys."""
        from openjarvis.modules.push import SECRET_TOKEN, SECRET_TOPIC
        from openjarvis.modules.registry import ModuleStore

        if bundle.get("v") != VERSION:
            raise WorkerError("This worker needs updating to match the PC.")
        mgr = self.mgr
        with self._lock:
            data = mgr._read()
            spaces = {s["id"]: s for s in bundle.get("workspaces") or []}
            items = []
            for s in spaces.values():
                ws_id = s["id"]
                mgr._folder(ws_id)  # checks the id
                items.append(
                    {
                        "id": ws_id,
                        "name": str(s.get("name", ws_id))[:60],
                        "kind": "personal"
                        if s.get("kind") == "personal"
                        else "business",
                        "created_at": time.time(),
                    }
                )
            if not any(i["id"] == "personal" for i in items):
                items.insert(
                    0,
                    {
                        "id": "personal",
                        "name": "Personal",
                        "kind": "personal",
                        "created_at": time.time(),
                    },
                )
            # Workspaces no longer sent: forget their keys and data.
            for old in data.get("workspaces") or []:
                if old["id"] not in spaces:
                    mgr._secrets(old["id"]).box.clear()
                    shutil.rmtree(mgr._folder(old["id"]), ignore_errors=True)
            data["workspaces"] = items
            data["active"] = "personal"
            mgr._write(data)
            for ws_id, s in spaces.items():
                folder = mgr._folder(ws_id)
                folder.mkdir(parents=True, exist_ok=True)
                mods = {
                    m: cfg
                    for m, cfg in (s.get("modules") or {}).items()
                    if m in WORKER_MODULES and isinstance(cfg, dict)
                }
                ModuleStore(folder / "modules.json")._write(mods)
                box = mgr._secrets(ws_id).box
                sent = {
                    k: v
                    for k, v in (s.get("secrets") or {}).items()
                    if secret_module(k) in mods and isinstance(v, str)
                }
                for name in box.names():
                    if secret_module(name) is not None and name not in sent:
                        box.set(name, "")
                for name, value in sent.items():
                    if box.get(name) != value:
                        box.set(name, value)
            with mgr._lock:
                mgr._runtimes.clear()
            n = bundle.get("notifications") or {}
            try:
                mgr.notifications.update_settings(
                    quiet=n.get("quiet"),
                    daily_cap=n.get("daily_cap"),
                    categories=n.get("categories"),
                )
            except ValueError:
                logger.warning("Notification settings from the PC were refused")
            p = bundle.get("push") or {}
            self.personal.set_secret(SECRET_TOPIC, p.get("topic") or "")
            self.personal.set_secret(SECRET_TOKEN, p.get("token") or "")
            try:
                mgr.push.update(
                    enabled=bool(p.get("enabled")) and bool(p.get("topic")),
                    server=p.get("server") or None,
                    detail=p.get("detail") or None,
                    when="always",
                )
            except ValueError:
                logger.warning("Phone settings from the PC were refused")
            meta = {"last_sync": time.time()}
            (self.home / "worker-meta.json").write_text(json.dumps(meta))
        return self.status()

    def events(self, after: str = "") -> list[dict]:
        return self.mgr.notifications.since(after)

    def forget(self) -> None:
        """Unlinked on the PC: drop every workspace, key and alert."""
        with self._lock:
            for ws in self.mgr.list():
                self.mgr._secrets(ws.id).box.clear()
            shutil.rmtree(self.mgr.root, ignore_errors=True)
            for name in (
                "workspaces.json",
                "notifications.json",
                "push.json",
                "personal-secrets.json",
                "worker-meta.json",
            ):
                (self.home / name).unlink(missing_ok=True)
            pair = self.code()
            self.keys.wipe()
            # Keep the pairing code, so the owner can link again.
            self.keys.set_password("ALFRED-worker", "pair_code", pair)
            with self.mgr._lock:
                self.mgr._runtimes.clear()
            self.mgr._upgrade()


def create_worker_app(worker: Worker):
    app = FastAPI(
        title="ALFRED worker", docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.worker = worker

    def check(request: Request) -> None:
        if not worker.allowed(request.headers.get("authorization", "")):
            time.sleep(0.5)  # slow down guessing
            raise HTTPException(401, "Not paired.")

    def sealed(data: Any) -> Response:
        return Response(_seal(worker.box, data), media_type="application/octet-stream")

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    @app.get("/v1/worker/status")
    def status(request: Request) -> Response:
        check(request)
        return sealed(worker.status())

    @app.post("/v1/worker/sync")
    async def sync(request: Request) -> Response:
        check(request)
        body = await request.body()
        if len(body) > 2_000_000:
            raise HTTPException(413, "Too big.")
        try:
            bundle = _open(worker.box, body)
            return sealed(worker.apply(bundle))
        except WorkerError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/v1/worker/events")
    def events(request: Request, after: str = "") -> Response:
        check(request)
        return sealed(worker.events(after[:40]))

    @app.post("/v1/worker/forget")
    def forget(request: Request) -> Response:
        check(request)
        worker.forget()
        return sealed({"forgotten": True})

    return app


def main(argv: Optional[list[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="alfred-worker")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="run the worker")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8100)
    sub.add_parser("newkey", help="make a key for ALFRED_WORKER_KEY")
    sub.add_parser("code", help="show the pairing code")
    args = parser.parse_args(argv)
    if args.cmd == "newkey":
        from cryptography.fernet import Fernet

        print(Fernet.generate_key().decode())
        return 0
    home = Path(os.environ.get("ALFRED_WORKER_HOME", "/data"))
    key = os.environ.get("ALFRED_WORKER_KEY", "")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    worker = Worker(home, key)
    if args.cmd == "code":
        print(worker.code())
        return 0
    import uvicorn

    print("ALFRED worker ready. Show the pairing code with the 'code' command.")
    print(f"Started {datetime.now():%Y-%m-%d %H:%M}", flush=True)
    worker.monitor.start()
    uvicorn.run(create_worker_app(worker), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
