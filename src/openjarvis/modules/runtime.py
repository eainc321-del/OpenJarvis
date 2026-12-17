"""The modules living inside one running server.

One ``ModuleRuntime`` per app (``app.state.modules_runtime``). It owns the
module settings, the approvals inbox and the store service, and keeps the
assistant's tool list in step with what is switched on: when the Store module
is on and connected, Alfred gets the store tools; when it is off, he doesn't.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Optional

from openjarvis.modules.approvals import ApprovalQueue
from openjarvis.modules.registry import ModuleStore
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.store.tools import (
    TOOL_NAMES,
    register_store_executors,
    store_tools,
)

logger = logging.getLogger(__name__)


class ModuleRuntime:
    def __init__(
        self,
        secrets,  # PersonalStore
        modules: Optional[ModuleStore] = None,
        approvals: Optional[ApprovalQueue] = None,
        store: Optional[StoreService] = None,
    ) -> None:
        self.modules = modules or ModuleStore()
        self.approvals = approvals or ApprovalQueue()
        self.store = store or StoreService(self.modules, secrets)
        # Alerts already shown, so each one pops up once.
        self._seen: set[str] = set()
        self._seen_lock = threading.Lock()
        register_store_executors(lambda: self.store)

    # -- what Alfred can do ----------------------------------------------------

    def store_active(self) -> bool:
        return self.modules.enabled("store") and self.store.connected()

    def tools(self) -> list:
        return store_tools(self.store, self.approvals) if self.store_active() else []

    def sync_agent(self, agent: Any) -> None:
        """Give the assistant the tools of the modules that are on."""
        if agent is None:
            return
        tools = getattr(agent, "_tools", None)
        if not isinstance(tools, list):
            return
        executor = getattr(agent, "_executor", None)
        table = getattr(executor, "_tools", None)
        tools[:] = [t for t in tools if getattr(t, "tool_id", "") not in TOOL_NAMES]
        if isinstance(table, dict):
            for name in TOOL_NAMES:
                table.pop(name, None)
        for tool in self.tools():
            tools.append(tool)
            if isinstance(table, dict):
                table[tool.spec.name] = tool

    def prompt_note(self) -> str:
        """What the assistant should know about the modules that are on."""
        if not self.store_active():
            return ""
        name = self.store.settings()["shop_name"] or "the owner's shop"
        return (
            f"You look after the user's Shopify store, {name}. For questions "
            "about sales, orders, shipping, stock, products or profit, use the "
            "store_ tools rather than guessing, and quote their figures. You "
            "cannot change the store yourself: price changes, discount codes "
            "and marking orders shipped are proposed with the store_propose_ "
            "tools and wait in the Approvals inbox until the user approves them. "
            "Say so plainly when you propose one."
        )

    # -- alerts ----------------------------------------------------------------

    def alerts(self, only_new: bool = False) -> list[dict]:
        out: list[dict] = []
        pending = self.approvals.pending_count()
        if pending:
            out.append(
                {
                    "id": f"approvals:{pending}",
                    "title": f"{pending} waiting for your approval",
                    "body": "Open Approvals to approve or reject.",
                    "link": "/approvals",
                }
            )
        if self.store_active():
            try:
                out.extend(self.store.alerts())
            except Exception as exc:  # noqa: BLE001 - shop unreachable
                logger.info("Store alerts unavailable: %s", exc)
        if not only_new:
            return out
        with self._seen_lock:
            fresh = [a for a in out if a["id"] not in self._seen]
            self._seen.update(a["id"] for a in fresh)
        return fresh

    def briefing(self) -> str:
        parts = []
        if self.store_active():
            try:
                parts.append(self.store.briefing())
            except Exception as exc:  # noqa: BLE001
                logger.info("Store briefing unavailable: %s", exc)
                parts.append("I couldn't reach the store just now.")
        pending = self.approvals.pending_count()
        if pending:
            parts.append(
                f"{pending} {'thing is' if pending == 1 else 'things are'} "
                "waiting for your approval."
            )
        return " ".join(parts)


def get_runtime(app) -> ModuleRuntime:
    rt = getattr(app.state, "modules_runtime", None)
    if rt is None:
        from openjarvis.personal.store import PersonalStore

        secrets = getattr(app.state, "personal_store", None)
        if secrets is None:
            secrets = PersonalStore()
            app.state.personal_store = secrets
        rt = ModuleRuntime(secrets)
        app.state.modules_runtime = rt
    return rt


def start_modules(app) -> None:
    """At server start: hand Alfred the tools of the modules already on."""
    rt = get_runtime(app)
    rt.sync_agent(getattr(app.state, "agent", None))
