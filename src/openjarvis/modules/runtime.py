"""The modules living inside one running server.

One ``ModuleRuntime`` per app (``app.state.modules_runtime``). It owns the
module settings, the approvals inbox and the store service, and keeps the
assistant's tool list in step with what is switched on: when the Store module
is on and connected, Alfred gets the store tools; when it is off, he doesn't.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Any, Optional

from openjarvis.modules.approval_tools import (
    TOOL_NAMES as APPROVAL_TOOL_NAMES,
)
from openjarvis.modules.approval_tools import (
    ApprovalsDecide,
    ApprovalsList,
    Heard,
)
from openjarvis.modules.approvals import ApprovalQueue
from openjarvis.modules.markets.service import MarketsService
from openjarvis.modules.markets.tools import TOOL_NAMES as MARKETS_TOOL_NAMES
from openjarvis.modules.markets.tools import markets_tools
from openjarvis.modules.registry import ModuleStore
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.store.tools import (
    TOOL_NAMES as STORE_TOOL_NAMES,
)
from openjarvis.modules.store.tools import (
    register_store_executors,
    store_tools,
)

logger = logging.getLogger(__name__)

DEFAULT_BRIEFING_TIME = "08:00"

TOOL_NAMES = STORE_TOOL_NAMES | APPROVAL_TOOL_NAMES | MARKETS_TOOL_NAMES


class ModuleRuntime:
    def __init__(
        self,
        secrets,  # PersonalStore
        modules: Optional[ModuleStore] = None,
        approvals: Optional[ApprovalQueue] = None,
        store: Optional[StoreService] = None,
        markets: Optional[MarketsService] = None,
        clock=datetime.now,  # this computer's local time
    ) -> None:
        self.clock = clock
        self.modules = modules or ModuleStore()
        self.approvals = approvals or ApprovalQueue()
        self.store = store or StoreService(self.modules, secrets)
        self.markets = markets or MarketsService(self.modules, secrets)
        # Alerts already shown, so each one pops up once.
        self._seen: set[str] = set()
        self._seen_lock = threading.Lock()
        # What the owner last said, so Alfred approves only when told to.
        self.heard = Heard()
        register_store_executors(lambda: self.store)

    # -- what Alfred can do ----------------------------------------------------

    def store_active(self) -> bool:
        return self.modules.enabled("store") and self.store.connected()

    def markets_active(self) -> bool:
        return self.modules.enabled("markets")

    def any_active(self) -> bool:
        return self.store_active() or self.markets_active()

    def tools(self) -> list:
        out: list = []
        if self.store_active():
            out += [
                *store_tools(self.store, self.approvals),
                ApprovalsList(self.approvals),
                ApprovalsDecide(self.approvals, self.heard),
            ]
        if self.markets_active():
            out += markets_tools(self.markets)
        return out

    def _listen_to(self, agent: Any) -> None:
        """Note each message the owner sends before the agent answers it."""
        if getattr(agent, "_jos_heard", None) is self.heard:
            return
        inner = agent.run
        heard = self.heard

        def run(input, *args, **kwargs):  # noqa: A002 - agent signature
            heard.note(input)
            return inner(input, *args, **kwargs)

        agent.run = run
        agent._jos_heard = heard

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
        wanted = self.tools()
        if wanted:
            try:
                self._listen_to(agent)
            except Exception:  # noqa: BLE001 - an agent we can't wrap
                logger.debug("Could not watch agent input", exc_info=True)
        for tool in wanted:
            tools.append(tool)
            if isinstance(table, dict):
                table[tool.spec.name] = tool

    def prompt_note(self) -> str:
        """What the assistant should know about the modules that are on."""
        notes = []
        if self.store_active():
            name = self.store.settings()["shop_name"] or "the owner's shop"
            notes.append(
                f"You look after the user's Shopify store, {name}. For questions "
                "about sales, orders, shipping, stock, products or profit, use the "
                "store_ tools rather than guessing, and quote their figures. You "
                "cannot change the store yourself: price changes, stock changes, "
                "discount codes and marking orders shipped are proposed with the "
                "store_propose_ tools and wait in the Approvals inbox until the "
                "user approves them. Say so plainly when you propose one. When the "
                "user tells you to approve or reject something, use approvals_list "
                "and approvals_decide."
            )
        if self.markets_active():
            notes.append(
                "You keep the user's stock and crypto watchlist. For prices and "
                "research use the markets_ tools (and web_search for wider news), "
                "and quote their figures with their dates. This is research only: "
                "never tell the user to buy, sell or hold, never predict prices, "
                "and present the facts for and against evenly. If asked what to "
                "do, give the facts and say the decision is theirs. You cannot "
                "trade."
            )
        return " ".join(notes)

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
        if self.markets_active():
            try:
                out.extend(self.markets.alerts())
            except Exception as exc:  # noqa: BLE001 - data source down
                logger.info("Market alerts unavailable: %s", exc)
        if not only_new:
            return out
        with self._seen_lock:
            fresh = [a for a in out if a["id"] not in self._seen]
            self._seen.update(a["id"] for a in fresh)
        daily = self._daily_briefing()
        if daily:
            fresh.insert(0, daily)
        return fresh

    # -- the daily briefing pop-up ---------------------------------------------

    def briefing_time(self) -> str:
        """'HH:MM' on this computer's clock, or '' for off."""
        value = self.modules.get("briefing").get("time", DEFAULT_BRIEFING_TIME)
        return value if value == "" or _valid_time(value) else DEFAULT_BRIEFING_TIME

    def set_briefing_time(self, value: str) -> str:
        value = (value or "").strip()
        if value and not _valid_time(value):
            raise ValueError("Use a time like 08:00, or leave it empty for off.")
        self.modules.update("briefing", time=value)
        return value

    def _daily_briefing(self) -> Optional[dict]:
        """Once a day, at or after the chosen time (or when the PC comes on)."""
        when = self.briefing_time()
        if not when or not self.any_active():
            return None
        now = self.clock()
        hour, minute = (int(x) for x in when.split(":"))
        if (now.hour, now.minute) < (hour, minute):
            return None
        today = now.date().isoformat()
        with self._seen_lock:
            if self.modules.get("briefing").get("last_given") == today:
                return None
            self.modules.update("briefing", last_given=today)
        text = self.briefing()
        if not text:
            return None
        return {
            "id": f"briefing:{today}",
            "title": "Your morning briefing",
            "body": text,
            "link": "/store" if self.store_active() else "/markets",
            "kind": "briefing",
        }

    def briefing(self) -> str:
        parts = []
        if self.store_active():
            try:
                parts.append(self.store.briefing())
            except Exception as exc:  # noqa: BLE001
                logger.info("Store briefing unavailable: %s", exc)
                parts.append("I couldn't reach the store just now.")
        if self.markets_active():
            try:
                parts.append(self.markets.briefing())
            except Exception as exc:  # noqa: BLE001
                logger.info("Market briefing unavailable: %s", exc)
        pending = self.approvals.pending_count()
        if pending:
            parts.append(
                f"{pending} {'thing is' if pending == 1 else 'things are'} "
                "waiting for your approval."
            )
        return " ".join(p for p in parts if p)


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


def _valid_time(value: str) -> bool:
    try:
        datetime.strptime(value, "%H:%M")
    except ValueError:
        return False
    return len(value) == 5
