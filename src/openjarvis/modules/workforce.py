"""ALFRED's workforce: one agent per department (Phase H, ADR 0021).

Each department of a workspace (the store, email, operations, markets,
health, WhatsApp, content) is shown as an agent with a role, the tools it
uses, what it may do on its own, what needs the owner's yes, what it never
does, a monthly AI budget, a log of what it did and how it's going. ALFRED
leads them and can hand one a task (``delegate.py``).

Nothing here gives an agent new powers: an agent uses exactly the tools its
module already gives ALFRED, and anything that changes something still
waits in Approvals. The owner can rename an agent, add standing
instructions, set its budget and stop ALFRED from handing it work.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from openjarvis.modules.executive.jsonfile import JsonFile

MAX_LOG = 2000
NAME_MAX = 40
NOTE_MAX = 600
COLORS = ("ice", "emerald", "amber", "violet", "rose", "slate")
MAX_BUDGET = 1000.0


@dataclass(frozen=True)
class Department:
    id: str
    name: str  # default display name
    title: str
    module: Optional[str]  # the module it works for; None for ALFRED himself
    duties: tuple[str, ...]
    alone: tuple[str, ...]  # may do without asking
    asks: tuple[str, ...]  # needs the owner's yes (Approvals)
    never: tuple[str, ...]

    def record(self) -> dict:
        return {
            "id": self.id,
            "default_name": self.name,
            "title": self.title,
            "module": self.module,
            "duties": list(self.duties),
            "permissions": {
                "alone": list(self.alone),
                "asks": list(self.asks),
                "never": list(self.never),
            },
        }


CHIEF = "alfred"

DEPARTMENTS: tuple[Department, ...] = (
    Department(
        CHIEF,
        "ALFRED",
        "Chief of staff",
        None,
        (
            "Plans your day, writes the briefings, keeps goals and memory",
            "Hands work to the right department and checks what comes back",
            "Asks you before anything changes",
        ),
        ("Read every department's figures", "Write plans and briefings"),
        ("Approve an item, only when you say so in your own words",),
        ("Spend money", "Approve anything on its own"),
    ),
    Department(
        "store",
        "Store manager",
        "E-commerce",
        "store",
        (
            "Watches sales, orders to ship, returns, stock and margins",
            "Finds rising and falling products, bundles and low margins",
            "Proposes price, stock, discount and shipping changes",
        ),
        ("Read orders, products, stock and payouts",),
        ("Change a price or stock level", "Create a discount", "Mark an order shipped"),
        ("Refund money", "Delete products", "Change anything without your yes"),
    ),
    Department(
        "email",
        "Inbox manager",
        "Communications",
        "email",
        (
            "Sorts mail, flags what's waiting or overdue",
            "Matches customer mail to orders and drafts replies",
            "Keeps the supplier quote table",
        ),
        (
            "Read and sort mail",
            "Write drafts",
            "Send checked delivery updates, only at automation level 3",
        ),
        ("Send a reply",),
        (
            "Open links or attachments",
            "Send payment details",
            "Reply to a suspected scam",
        ),
    ),
    Department(
        "ops",
        "Operations analyst",
        "Operations",
        "ops",
        (
            "Reads today's deliveries, money owed, inquiries and stock",
            "Raises late deliveries and overdue invoices",
        ),
        ("Read the business system through its read-only API",),
        (),
        ("Change anything in the business system",),
    ),
    Department(
        "markets",
        "Market researcher",
        "Markets",
        "markets",
        (
            "Watches your list, price lines and big moves",
            "Reads charts, company accounts and labelled news",
            "Writes research reports with sources",
        ),
        ("Read prices, accounts and news", "Write research reports"),
        (),
        ("Buy or sell", "Tell you to buy, sell or hold", "Connect to a broker"),
    ),
    Department(
        "health",
        "Health monitor",
        "Personal health",
        "health",
        (
            "Watches glucose: lows, highs, fast falls, missing readings, patterns",
            "Summarises time in range and training",
        ),
        ("Read glucose and your logs",),
        (),
        (
            "Advise a dose",
            "Diagnose",
            "Send health data to a cloud AI unless you allow it",
        ),
    ),
    Department(
        "whatsapp",
        "Chat analyst",
        "WhatsApp",
        "whatsapp",
        (
            "Reads the chats you export for quotes, decisions, promises and dates",
            "Compares supplier quotes and drafts replies",
        ),
        ("Read exported chats", "Write reply drafts"),
        (),
        ("Connect to WhatsApp", "Send a message"),
    ),
    Department(
        "content",
        "Content producer",
        "Content",
        "content",
        (
            "Researches what works on YouTube and scores ideas",
            "Writes original scripts and runs the rules check",
            "Keeps the library and calendar",
        ),
        ("Research videos", "Write scripts", "Plan the calendar"),
        ("Approve a script for a regulated brand (with a named reviewer)",),
        ("Post anything", "Copy someone else's content", "Make medical claims"),
    ),
)

BY_ID = {d.id: d for d in DEPARTMENTS}
BY_MODULE = {d.module: d for d in DEPARTMENTS if d.module}


def department_for_module(module: Optional[str]) -> str:
    d = BY_MODULE.get(module or "")
    return d.id if d else CHIEF


class Workforce:
    """One workspace's agents: their settings and what they did."""

    def __init__(self, folder: Path, clock: Callable[[], float] = time.time) -> None:
        self.folder = Path(folder)
        self.clock = clock
        self.file = JsonFile(self.folder / "workforce.json", {})
        self.log_path = self.folder / "workforce-log.jsonl"
        self._lock = threading.Lock()

    # -- the owner's choices --------

    def profile(self, dept_id: str) -> dict:
        d = BY_ID[dept_id]
        p = (self.file.read().get(dept_id) or {}) if dept_id in BY_ID else {}
        color = (
            p.get("color")
            if p.get("color") in COLORS
            else COLORS[list(BY_ID).index(dept_id) % len(COLORS)]
        )
        return {
            "name": p.get("name") or d.name,
            "note": p.get("note") or "",
            "color": color,
            "monthly_usd": float(p.get("monthly_usd") or 0.0),
            "delegation": p.get("delegation", True) is not False,
        }

    def update(
        self,
        dept_id: str,
        name: Optional[str] = None,
        note: Optional[str] = None,
        color: Optional[str] = None,
        monthly_usd: Optional[float] = None,
        delegation: Optional[bool] = None,
    ) -> dict:
        if dept_id not in BY_ID:
            raise KeyError(dept_id)
        with self.file.lock:
            data = self.file.read()
            p = dict(data.get(dept_id) or {})
            if name is not None:
                name = " ".join(str(name).split())
                if len(name) > NAME_MAX:
                    raise ValueError(f"Keep the name to {NAME_MAX} characters.")
                p["name"] = name  # "" goes back to the default
            if note is not None:
                note = str(note).strip()
                if len(note) > NOTE_MAX:
                    raise ValueError(f"Keep instructions to {NOTE_MAX} characters.")
                p["note"] = note
            if color is not None:
                if color not in COLORS:
                    raise ValueError("Pick one of the listed colours.")
                p["color"] = color
            if monthly_usd is not None:
                v = float(monthly_usd)
                if not 0 <= v <= MAX_BUDGET:
                    raise ValueError(f"Use a budget between $0 and ${MAX_BUDGET:,.0f}.")
                p["monthly_usd"] = round(v, 2)
            if delegation is not None:
                if dept_id == CHIEF and not delegation:
                    raise ValueError(
                        "ALFRED always works; switch a department off instead."
                    )
                p["delegation"] = bool(delegation)
            data[dept_id] = p
            self.file.write(data)
        return self.profile(dept_id)

    def names(self) -> dict[str, str]:
        return {d.id: self.profile(d.id)["name"] for d in DEPARTMENTS}

    # -- what they did --------

    def log(self, dept_id: str, kind: str, **fields: Any) -> dict:
        entry = {"at": self.clock(), "agent": dept_id, "kind": kind, **fields}
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            self._trim()
        return entry

    def _trim(self) -> None:
        try:
            lines = self.log_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
        if len(lines) > MAX_LOG * 1.2:
            self.log_path.write_text(
                "\n".join(lines[-MAX_LOG:]) + "\n", encoding="utf-8"
            )

    def entries(self, dept_id: Optional[str] = None, since: float = 0.0) -> list[dict]:
        out = []
        try:
            with open(self.log_path, encoding="utf-8") as f:
                for line in f:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if dept_id and e.get("agent") != dept_id:
                        continue
                    if e.get("at", 0) >= since:
                        out.append(e)
        except OSError:
            pass
        return out

    def watch(self, tools: list, dept_id: str, via: Callable[[], str]) -> list:
        """Log each call of these tools under ``dept_id``."""
        for tool in tools:
            if getattr(tool, "_jos_watched", None) == dept_id:
                continue
            inner = tool.execute
            name = getattr(tool, "tool_id", "") or tool.spec.name

            def execute(_inner=inner, _name=name, **params: Any):
                start = time.monotonic()
                ok, error = True, ""
                try:
                    result = _inner(**params)
                    ok = bool(getattr(result, "success", True))
                    if not ok:
                        error = str(getattr(result, "content", ""))[:200]
                    return result
                except Exception as exc:
                    ok, error = False, str(exc)[:200]
                    raise
                finally:
                    self.log(
                        dept_id,
                        "tool",
                        tool=_name,
                        ok=ok,
                        error=error,
                        ms=int((time.monotonic() - start) * 1000),
                        via=via(),
                    )

            tool.execute = execute
            tool._jos_watched = dept_id
        return tools

    # -- the picture --------

    def performance(self, dept_id: str, approvals: list[dict], spent: float) -> dict:
        since = self.clock() - 30 * 86400
        rows = self.entries(dept_id, since)
        tools = [r for r in rows if r.get("kind") == "tool"]
        tasks = [r for r in rows if r.get("kind") == "task"]
        mine = [
            a
            for a in approvals
            if department_for_module(a.get("module")) == dept_id
            and (a.get("created_at") or 0) >= since
        ]
        count = {
            s: sum(1 for a in mine if a.get("status") == s)
            for s in ("pending", "done", "approved", "rejected", "failed", "expired")
        }
        decided = (
            count["done"] + count["approved"] + count["rejected"] + count["failed"]
        )
        return {
            "days": 30,
            "tool_calls": len(tools),
            "tool_failures": sum(1 for t in tools if not t.get("ok")),
            "tasks": len(tasks),
            "tasks_failed": sum(1 for t in tasks if not t.get("ok")),
            "proposals": len(mine),
            "approved": count["done"] + count["approved"] + count["failed"],
            "rejected": count["rejected"],
            "waiting": count["pending"],
            "approval_rate": round(
                (count["done"] + count["approved"] + count["failed"]) / decided, 2
            )
            if decided
            else None,
            "spent_usd": round(spent, 4),
            "last_active": max((r.get("at", 0) for r in rows), default=None),
        }


def listing(mgr) -> dict:
    """The active workspace's team, as the Workforce page shows it."""
    from openjarvis.modules.registry import module_info

    ws = mgr.active()
    rt = mgr.runtime()
    wf = rt.workforce
    groups: dict[str, list] = {}
    for dept, group in rt.tool_groups():
        groups.setdefault(dept, []).extend(group)
    spent = mgr.router.spent_by_agent(ws.id)
    approvals = rt.approvals.list()
    out = []
    for d in DEPARTMENTS:
        if d.module:
            info = module_info(d.module)
            if info is None or not info.fits(rt.kind):
                continue
            on = rt.on(d.module)
            tools = groups.get(d.id, [])
            state = "working" if tools else ("needs_setup" if on else "off")
        else:
            from openjarvis.modules.executive.tools import executive_tools

            tools = [
                *executive_tools(mgr.executive, ws, mgr.heard),
                *groups.get(CHIEF, []),
            ]
            state = "working"
        prof = wf.profile(d.id)
        recent = list(reversed(wf.entries(d.id)[-15:]))
        out.append(
            {
                **d.record(),
                **prof,
                "state": state,
                "tools": [
                    {"name": t.spec.name, "description": t.spec.description}
                    for t in tools
                ],
                "performance": wf.performance(d.id, approvals, spent.get(d.id, 0.0)),
                "recent": recent,
            }
        )
    return {
        "workspace": {"id": ws.id, "name": ws.name, "kind": ws.kind},
        "agents": out,
        "colors": list(COLORS),
    }
