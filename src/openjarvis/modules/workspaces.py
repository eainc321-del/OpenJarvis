"""Workspaces inside one ALFRED install.

The owner has one **Personal** workspace (private: investments, and health
later) and any number of **business** workspaces (one per business: a
dropshipping store, the container business, ...). Each workspace has its own
folder under ``<ALFRED home>/workspaces/<id>/`` with its own:

- ``modules.json``: which modules are on, and their settings;
- ``approvals.json``: its approvals inbox;
- ``secrets.json``: its keys (in Windows Credential Manager when possible).

Isolation: each workspace gets its own ``ModuleRuntime`` built from its own
folder only, and module kinds are fixed per workspace (personal modules
can't be switched on in a business workspace). Alfred's tools while chatting
come from the *active* workspace only, so a business conversation can't read
personal data. The owner's own briefings and alerts gather every workspace,
because they are all the owner's; sharing a workspace with another person
comes with the hosted mode (master plan, phase H).

Settings that belong to the whole install (the list of workspaces, the
active one, the daily briefing time) live in ``workspaces.json``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from openjarvis.modules.approvals import ApprovalError, ApprovalQueue
from openjarvis.modules.notify import NotificationCenter, valid_time
from openjarvis.modules.registry import ModuleStore
from openjarvis.personal.secrets import SecretBox

logger = logging.getLogger(__name__)

PERSONAL = "personal"
KINDS = ("personal", "business")
MAX_WORKSPACES = 20
DEFAULT_BRIEFING_TIME = "08:00"

# Keys that belong to a module, moved out of the install-wide secrets file
# into the workspace that owns the module when upgrading an older install.
_STORE_KEYS = ("shopify_access_token", "shopify_client_id", "shopify_client_secret")
_MARKETS_KEYS = ("finnhub_api_key",)


@dataclass(frozen=True)
class Workspace:
    id: str
    name: str
    kind: str  # "personal" or "business"
    created_at: float
    template: str = ""  # templates.py, for business workspaces

    @property
    def private(self) -> bool:
        return self.kind == "personal"


class WorkspaceSecrets:
    """``get_secret`` / ``set_secret`` for one workspace (what modules expect)."""

    def __init__(self, box: SecretBox) -> None:
        self.box = box

    def get_secret(self, name: str) -> str:
        return self.box.get(name)

    def set_secret(self, name: str, value: str) -> None:
        self.box.set(name, value)


def _clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not name:
        raise ValueError("Give the workspace a name.")
    if len(name) > 40:
        raise ValueError("Keep the name under 40 characters.")
    return name


class WorkspaceManager:
    """Every workspace's runtime, the active one, and install-wide settings."""

    def __init__(
        self,
        home: Path,
        personal_store,  # PersonalStore: install-wide keys (AI, voice)
        runtime_factory: Optional[Callable[..., Any]] = None,
        clock: Callable[[], datetime] = datetime.now,
        use_system_keyring: bool = True,
        secret_backend: Any = None,  # the cloud worker's encrypted key file
    ) -> None:
        self.home = Path(home)
        self.secret_backend = secret_backend
        self.personal_store = personal_store
        self.clock = clock
        self.use_system_keyring = use_system_keyring
        self.path = self.home / "workspaces.json"
        self.root = self.home / "workspaces"
        self._runtime_factory = runtime_factory
        self._runtimes: dict[str, Any] = {}
        self._lock = threading.RLock()
        self.notifications = NotificationCenter(
            self.home / "notifications.json", clock=lambda: self.clock()
        )
        self.agent: Any = None
        self.hosted: Any = None  # a shared hosted install (ADR 0021)
        self.engine: Any = None  # the server's engine, for module writing
        self.model = ""
        self._upgrade()
        from openjarvis.modules.approval_tools import Heard
        from openjarvis.modules.executive.service import Executive

        # Goals, plans, briefings, recommendations, memory (ADR 0014).
        self.executive = Executive(self)
        self.heard = Heard()  # the owner's latest words, for the executive tools
        from openjarvis.modules.model_router import ModelRouter

        # Which model answers, what it costs, and the budget.
        self._queued: list[dict] = []
        self.router = ModelRouter(
            self.home, clock=lambda: self.clock(), notify=self._queue_alert
        )
        self.router.workspace = lambda: self.active().id
        self.executive.spend = self.router.week_text
        self.router.guard = _dose_guard
        self.router.health_model = self._health_model
        from openjarvis.modules.monitor import Monitor
        from openjarvis.modules.notify import label_of
        from openjarvis.modules.push import Push

        # Background checks and phone notifications (Phase G, ADR 0020).
        self.push = Push(self.home / "push.json", personal_store, labels=label_of)
        self.monitor = Monitor(
            self, push=self.push, clock=lambda: self.clock().timestamp()
        )
        from openjarvis.modules.worker import WorkerLink

        # The optional cloud worker for checks with the PC off.
        self.worker = WorkerLink(self, clock=lambda: self.clock().timestamp())
        self.monitor.covered = self.worker.covered
        self.monitor.link = self.worker

    def _health_model(self, texts: list[str]) -> Optional[str]:
        """The local model for a health question, when the owner keeps health local."""
        from openjarvis.modules.health.safety import about_health

        if not texts or self.active().id != PERSONAL:
            return None
        try:
            rt = self.runtime(PERSONAL)
        except Exception:  # noqa: BLE001
            return None
        if not getattr(rt, "health_active", lambda: False)():
            return None
        s = rt.health.settings()
        if s["ai"] != "local":
            return None
        follow_up = (
            len(texts) > 1 and len(texts[0].split()) <= 8 and about_health(texts[1])
        )
        if not (about_health(texts[0]) or follow_up):
            return None
        return s["local_model"] or self.router.settings()["fallback"] or None

    # -- the file -------------------------------------------------------------

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.home, prefix=".workspaces-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _upgrade(self) -> None:
        """First start: make Personal, and move an older install's modules in."""
        with self._lock:
            data = self._read()
            if data.get("workspaces"):
                return
            personal = Workspace(PERSONAL, "Personal", "personal", time.time())
            data = {"workspaces": [asdict(personal)], "active": PERSONAL}
            old_modules = self.home / "modules.json"
            old_approvals = self.home / "approvals.json"
            old: dict = {}
            if old_modules.exists():
                try:
                    old = json.loads(old_modules.read_text(encoding="utf-8")) or {}
                except (OSError, ValueError):
                    old = {}
            store = old.pop("store", None)
            briefing = old.pop("briefing", None)
            if briefing:
                data["briefing"] = briefing
            # Everything else (markets) is personal.
            self._folder(PERSONAL).mkdir(parents=True, exist_ok=True)
            if old:
                ModuleStore(self._folder(PERSONAL) / "modules.json")._write(old)
            self._move_keys(PERSONAL, _MARKETS_KEYS)
            if store and (store.get("enabled") or store.get("shop")):
                name = store.get("shop_name") or "My store"
                biz = Workspace(
                    _new_id(name), _clean_name(name), "business", time.time()
                )
                data["workspaces"].append(asdict(biz))
                self._folder(biz.id).mkdir(parents=True, exist_ok=True)
                ModuleStore(self._folder(biz.id) / "modules.json")._write(
                    {"store": store}
                )
                self._move_keys(biz.id, _STORE_KEYS)
                if old_approvals.exists():
                    shutil.move(old_approvals, self._folder(biz.id) / "approvals.json")
                data["active"] = biz.id
                logger.info("Moved the store into its own workspace, %s", biz.name)
            for f in (old_modules, old_approvals):
                if f.exists():
                    f.replace(f.with_suffix(".json.pre-workspaces"))
            self._write(data)

    def _move_keys(self, ws_id: str, names: tuple[str, ...]) -> None:
        if self.personal_store is None:
            return
        box = self._secrets(ws_id).box
        for name in names:
            value = self.personal_store.get_secret(name)
            if value:
                box.set(name, value)
                if box.get(name) == value:
                    self.personal_store.set_secret(name, "")

    # -- workspaces -----------------------------------------------------------

    def _folder(self, ws_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9-]{1,48}", ws_id):
            raise ValueError("Bad workspace id.")
        return self.root / ws_id

    def _secrets(self, ws_id: str) -> WorkspaceSecrets:
        return WorkspaceSecrets(
            SecretBox(
                self._folder(ws_id) / "secrets.json",
                f"ALFRED/{ws_id}",
                backend=self.secret_backend,
                use_system=self.use_system_keyring,
            )
        )

    def all_workspaces(self) -> list[Workspace]:
        """Every workspace, whoever is asking."""
        return [Workspace(**w) for w in self._read().get("workspaces") or []]

    def visible_ids(self) -> Optional[set]:
        """In a hosted install, the asker's workspaces; None means all."""
        from openjarvis.modules.hosted import CURRENT

        viewer = CURRENT.get()
        return None if viewer is None else set(viewer.roles)

    def list(self) -> list[Workspace]:
        seen = self.visible_ids()
        return [w for w in self.all_workspaces() if seen is None or w.id in seen]

    def get(self, ws_id: str) -> Workspace:
        for w in self.list():
            if w.id == ws_id:
                return w
        raise KeyError(ws_id)

    def active(self) -> Workspace:
        from openjarvis.modules.hosted import CURRENT

        viewer = CURRENT.get()
        if viewer is not None:
            return self.get(viewer.active)
        data = self._read()
        try:
            return self.get(data.get("active") or PERSONAL)
        except KeyError:
            return self.get(PERSONAL)

    def set_active(self, ws_id: str) -> Workspace:
        from openjarvis.modules.hosted import CURRENT

        viewer = CURRENT.get()
        if viewer is not None and self.hosted is not None:
            # Each person's own choice; nobody else's screen changes.
            ws = self.get(ws_id)
            self.hosted.members.choose(viewer.email, ws.id)
            viewer.active = ws.id
            return ws
        with self._lock:
            ws = self.get(ws_id)
            data = self._read()
            data["active"] = ws.id
            self._write(data)
        self.sync_agent()
        return ws

    def create(
        self, name: str, kind: str = "business", template: str = ""
    ) -> Workspace:
        if template:
            from openjarvis.modules.templates import BY_ID as TEMPLATES

            if template not in TEMPLATES:
                raise ValueError("Pick one of the listed templates.")
        if kind != "business":
            raise ValueError("There is one Personal workspace; new ones are business.")
        name = _clean_name(name)
        with self._lock:
            data = self._read()
            items = data.get("workspaces") or []
            if len(items) >= MAX_WORKSPACES:
                raise ValueError(f"Up to {MAX_WORKSPACES} workspaces.")
            if any(w["name"].lower() == name.lower() for w in items):
                raise ValueError("A workspace already has that name.")
            ws = Workspace(_new_id(name), name, kind, time.time(), template)
            items.append(asdict(ws))
            data["workspaces"] = items
            self._folder(ws.id).mkdir(parents=True, exist_ok=True)
            self._write(data)
        from openjarvis.modules.hosted import CURRENT

        viewer = CURRENT.get()
        if viewer is not None and viewer.is_owner:
            viewer.roles[ws.id] = "owner"  # hosted: the owner's, from now on
        if template:
            from openjarvis.modules.templates import apply

            apply(self.runtime(ws.id), template)
        return ws

    def rename(self, ws_id: str, name: str) -> Workspace:
        name = _clean_name(name)
        with self._lock:
            data = self._read()
            found = None
            for w in data.get("workspaces") or []:
                if w["id"] != ws_id and w["name"].lower() == name.lower():
                    raise ValueError("A workspace already has that name.")
                if w["id"] == ws_id:
                    w["name"] = name
                    found = w
            if found is None:
                raise KeyError(ws_id)
            self._write(data)
        return Workspace(**found)

    def delete(self, ws_id: str) -> None:
        """Delete a business workspace with its settings, inbox and keys."""
        if ws_id == PERSONAL:
            raise ValueError("The Personal workspace can't be deleted.")
        with self._lock:
            self.get(ws_id)
            self._secrets(ws_id).box.clear()
            data = self._read()
            data["workspaces"] = [
                w for w in data.get("workspaces") or [] if w["id"] != ws_id
            ]
            if data.get("active") == ws_id:
                data["active"] = PERSONAL
            self._write(data)
            self._runtimes.pop(ws_id, None)
            shutil.rmtree(self._folder(ws_id), ignore_errors=True)
            self.executive.forget_workspace(ws_id)
        if self.hosted is not None:
            self.hosted.members.forget_workspace(ws_id)
        self.sync_agent()

    # -- runtimes -------------------------------------------------------------

    def runtime(self, ws_id: Optional[str] = None):
        ws = self.get(ws_id) if ws_id else self.active()
        with self._lock:
            rt = self._runtimes.get(ws.id)
            if rt is None:
                folder = self._folder(ws.id)
                secrets = self._secrets(ws.id)
                modules = ModuleStore(folder / "modules.json")
                approvals = ApprovalQueue(folder / "approvals.json")
                if self._runtime_factory is not None:
                    rt = self._runtime_factory(ws, secrets, modules, approvals)
                else:
                    from openjarvis.modules.runtime import ModuleRuntime

                    rt = ModuleRuntime(
                        secrets, modules=modules, approvals=approvals, workspace=ws
                    )
                rt.model_task = lambda: self.router.last_task
                from openjarvis.modules.workforce import Workforce

                rt.workforce = Workforce(folder, clock=lambda: self.clock().timestamp())
                comms = getattr(rt, "comms", None)
                if comms is not None and comms.writer is None:
                    comms.writer = self.write
                for svc in (
                    getattr(rt, "whatsapp", None),
                    getattr(rt, "content", None),
                ):
                    if svc is not None and svc.writer is None:
                        svc.writer = self.write
                markets = getattr(rt, "markets", None)
                if markets is not None and getattr(markets, "writer", 1) is None:
                    markets.writer = self.write
                self._runtimes[ws.id] = rt
            return rt

    def runtimes(self) -> list:
        return [self.runtime(w.id) for w in self.list()]

    def sync_agent(self, agent: Any = None) -> None:
        """Alfred's tools follow the active workspace."""
        if agent is not None:
            self.agent = agent
        if self.hosted is not None:
            from openjarvis.modules.hosted import CURRENT

            if CURRENT.get() is not None:
                return  # in a hosted install the tools follow each chat instead
        if self.agent is not None:
            self.runtime().sync_agent(self.agent)
            self._sync_executive(self.agent)

    def chat_for(self, viewer: Any) -> None:
        """Hosted: point the assistant at the asker's workspace for one chat.

        Called with the chat lock held, so no other chat is running. The
        install-wide active workspace is set too, for tools that run on a
        worker thread without the asker's context.
        """
        with self._lock:
            data = self._read()
            data["active"] = viewer.active
            self._write(data)
        if self.agent is not None:
            self.runtime(viewer.active).sync_agent(self.agent)
            self._sync_executive(self.agent)

    def _queue_alert(self, alert: dict) -> None:
        with self._lock:
            if all(a["id"] != alert["id"] for a in self._queued):
                self._queued.append(alert)

    def write(self, system: str, user: str) -> str:
        """One model call for a module (an email draft or summary).

        Goes through the server's engine, so the router picks the model,
        records the cost and keeps to the budget.
        """
        engine = self.engine
        if engine is None:
            raise RuntimeError("No AI model is running.")
        from openjarvis.core.types import Message, Role

        msgs = [
            Message(role=Role.SYSTEM, content=system),
            Message(role=Role.USER, content=user),
        ]
        s = self.router.settings()
        models = [m for m in (s["chat"] if s["enabled"] else "", self.model) if m]
        error: Optional[Exception] = None
        for model in dict.fromkeys(models):
            try:
                out = engine.generate(
                    msgs, model=model, temperature=0.3, max_tokens=900
                )
            except Exception as exc:  # noqa: BLE001 - try the next model
                error = exc
                continue
            text = str((out or {}).get("content") or "").strip()
            if text:
                return text
        raise RuntimeError(f"The AI model couldn't write it ({error or 'no reply'}).")

    def install_router(self, app: Any) -> None:
        """Route the server's model calls (idempotent; cheap to repeat)."""
        self.engine = getattr(app.state, "engine", None) or self.engine
        self.model = getattr(app.state, "model", "") or self.model
        self.router.install(getattr(app.state, "engine", None))
        agent = getattr(app.state, "agent", None)
        self.router.install(getattr(agent, "_engine", None))

    def _sync_executive(self, agent: Any) -> None:
        """The executive tools are always there, for the active workspace."""
        from openjarvis.modules.executive.tools import TOOL_NAMES, executive_tools

        tools = getattr(agent, "_tools", None)
        table = getattr(getattr(agent, "_executor", None), "_tools", None)
        if not isinstance(tools, list) or not isinstance(table, dict):
            return  # not an agent that runs tools
        from openjarvis.modules.delegate import TOOL_NAMES as DELEGATE_NAMES
        from openjarvis.modules.delegate import WorkforceDelegate

        names = TOOL_NAMES | DELEGATE_NAMES
        tools[:] = [t for t in tools if getattr(t, "tool_id", "") not in names]
        for name in names:
            table.pop(name, None)
        extra = []
        if self.team():
            extra.append(WorkforceDelegate(self))
        for tool in [
            *executive_tools(self.executive, self.active(), self.heard),
            *extra,
        ]:
            tools.append(tool)
            table[tool.spec.name] = tool
        if getattr(agent, "_jos_exec_heard", None) is not self.heard:
            try:
                inner = agent.run
                heard = self.heard

                def run(input, *args, **kwargs):  # noqa: A002 - agent signature
                    heard.note(input)
                    return inner(input, *args, **kwargs)

                agent.run = run
                agent._jos_exec_heard = heard
            except Exception:  # noqa: BLE001 - an agent we can't wrap
                logger.debug("Could not watch agent input", exc_info=True)

    def team(self) -> list[tuple[str, str]]:
        """(department, name) of the agents ALFRED can hand work to here."""
        rt = self.runtime()
        wf = getattr(rt, "workforce", None)
        if wf is None:
            return []
        out = []
        for dept, _ in rt.tool_groups():
            if dept == "alfred" or any(d == dept for d, _ in out):
                continue
            prof = wf.profile(dept)
            if prof["delegation"]:
                out.append((dept, prof["name"]))
        return out

    def prompt_note(self) -> str:
        ws = self.active()
        rt = self.runtime()
        note = rt.prompt_note()
        team = self.team()
        if team:
            note = (
                note
                + "\n\nYou lead a team here: "
                + ", ".join(f"{n} ({d})" for d, n in team)
                + ". For a job that takes several steps inside one department, "
                "hand it over with workforce_delegate and check the report before "
                "you pass it on. Quick questions you answer yourself."
            ).strip()
        where = (
            "You are working in the owner's Personal workspace."
            if ws.private
            else f"You are working in the owner's '{ws.name}' business workspace. "
            "Personal matters (investments, health) belong to the Personal "
            "workspace: if asked, say the owner can switch to it."
        )
        return f"{where} {note} {self.executive.prompt_note(ws)}".strip()

    # -- approvals across workspaces ------------------------------------------

    def approvals(self, status: Optional[str] = None) -> list[dict]:
        out = []
        for ws in self.list():
            for item in self.runtime(ws.id).approvals.list(status):
                out.append({**item, "workspace": ws.id, "workspace_name": ws.name})
        out.sort(key=lambda i: i["created_at"], reverse=True)
        return out

    def pending_count(self) -> int:
        return sum(rt.approvals.pending_count() for rt in self.runtimes())

    def queue_for(self, item_id: str) -> ApprovalQueue:
        for rt in self.runtimes():
            if rt.approvals.has(item_id):
                return rt.approvals
        raise ApprovalError("No such approval.")

    # -- alerts, briefings ----------------------------------------------------

    def _approvals_alert(self) -> list[dict]:
        pending = self.pending_count()
        if not pending:
            return []
        return [
            {
                "id": f"approvals:{pending}",
                "title": f"{pending} waiting for your approval",
                "body": "Open Approvals to approve, edit or reject.",
                "link": "/approvals",
                "category": "approvals",
            }
        ]

    def module_alerts(self, module: str) -> list[dict]:
        """One module's alerts from every workspace, labelled with it."""
        out: list[dict] = []
        for ws in self.list():
            for alert in self.runtime(ws.id).module_alerts(module):
                out.append(
                    {
                        **alert,
                        "id": f"ws:{ws.id}:{alert['id']}",
                        "workspace": ws.id,
                        "workspace_name": ws.name,
                    }
                )
        return out

    def _module_alerts_all(self) -> list[dict]:
        from openjarvis.modules.runtime import ModuleRuntime

        out: list[dict] = []
        for module, _, _ in ModuleRuntime.ALERT_MODULES:
            out.extend(self.module_alerts(module))
        return out

    def _alerts(self) -> list[dict]:
        return self._approvals_alert() + self._module_alerts_all()

    def core_alerts(self) -> list[dict]:
        """Due now apart from the modules: briefing, reminders, approvals, budget."""
        daily = self._daily_briefing()
        later = self.executive.due()
        with self._lock:
            queued, self._queued = self._queued, []
        return ([daily] if daily else []) + later + queued + self._approvals_alert()

    def deliver(self, alerts: list[dict]) -> list[dict]:
        """Record alerts in the notification centre; the pop-ups due now."""
        if self.pending_count() == 0:
            # "N waiting for your approval" is out of date once all are answered.
            self.notifications.mark_read(category="approvals")
        return self.notifications.ingest(alerts)

    def alerts(self, only_new: bool = False) -> list[dict]:
        """Everything raised now; with only_new, what should pop up now."""
        if not only_new:
            return self._alerts()
        return self.deliver(self.core_alerts() + self._module_alerts_all())

    def briefing(self) -> str:
        parts = []
        for ws in self.list():
            text = self.runtime(ws.id).briefing()
            if text:
                parts.append(text if ws.private else f"{ws.name}: {text}")
        pending = self.pending_count()
        if pending:
            parts.append(
                f"{pending} {'thing is' if pending == 1 else 'things are'} "
                "waiting for your approval."
            )
        return " ".join(parts)

    def briefing_time(self) -> str:
        value = (self._read().get("briefing") or {}).get("time", DEFAULT_BRIEFING_TIME)
        return value if value == "" or valid_time(value) else DEFAULT_BRIEFING_TIME

    def set_briefing_time(self, value: str) -> str:
        value = (value or "").strip()
        if value and not valid_time(value):
            raise ValueError("Use a time like 08:00, or leave it empty for off.")
        with self._lock:
            data = self._read()
            data["briefing"] = {**(data.get("briefing") or {}), "time": value}
            self._write(data)
        return value

    def _daily_briefing(self) -> Optional[dict]:
        """Once a day, at or after the chosen time (or when the PC comes on)."""
        when = self.briefing_time()
        if not when or not self.executive.has_anything():
            return None
        now = self.clock()
        hour, minute = (int(x) for x in when.split(":"))
        if (now.hour, now.minute) < (hour, minute):
            return None
        today = now.date().isoformat()
        with self._lock:
            data = self._read()
            b = data.get("briefing") or {}
            if b.get("last_given") == today:
                return None
            data["briefing"] = {**b, "last_given": today}
            self._write(data)
        b = self.executive.briefing("morning")
        if not b["sections"]:
            return None
        text = b["spoken"]
        return {
            "id": f"briefing:{today}",
            "title": "Your morning briefing",
            "body": text,
            "stored_body": b["stored_spoken"],
            "link": "/",
            "kind": "briefing",
            "category": "briefing",
        }

    def describe(self, ws: Workspace) -> dict:
        rt = self.runtime(ws.id)
        on = [m["name"] for m in rt.modules.listing(ws.kind) if m["enabled"]]
        return {
            **asdict(ws),
            "private": ws.private,
            "active": ws.id == self.active().id,
            "modules_on": on,
            "pending": rt.approvals.pending_count(),
            "keys_kept_in": self._secrets(ws.id).box.where,
        }


def _dose_guard(text: str) -> Optional[str]:
    """A fixed refusal for dose questions, before any model sees them."""
    from openjarvis.modules.health.safety import REFUSAL, dose_question

    return REFUSAL if dose_question(text) else None


def _new_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "workspace"
    return f"{slug}-{uuid.uuid4().hex[:6]}"
