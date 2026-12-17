""" "What should I do today?": a ranked plan from facts ALFRED can check.

Each item says *why* it is on the list and *where that came from* (the
store, the markets watchlist, the calendar, a goal, the Approvals inbox), and
whether the reason is a checked fact or ALFRED's assumption. Ranking is plain
rules, not a model, so it is the same every time and costs nothing: the model
only reads it out.

The plan of each day is kept. When it is worked out again, the difference is
written down (what was added and why, what went and why) instead of
silently replacing the morning's plan.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Optional

from openjarvis.modules.executive.jsonfile import JsonFile

logger = logging.getLogger(__name__)

MAX_ITEMS = 12
KEEP_DAYS = 60

# Higher first. Kept in one place so the order is easy to read and test.
SCORE = {
    "event_soon": 95,
    "overdue_goal": 90,
    "late_orders": 85,
    "approvals": 80,
    "event": 70,
    "returns": 65,
    "today_goal": 60,
    "to_ship": 55,
    "immediate_goal": 75,
    "low_stock": 45,
    "market_rule": 40,
    "week_goal": 30,
}


def _item(
    key: str,
    title: str,
    why: str,
    source: str,
    kind: str,
    link: str = "",
    workspace: str = "personal",
    basis: str = "fact",
    when: str = "",
) -> dict:
    return {
        "key": key,
        "title": title,
        "why": why,
        "source": source,
        "basis": basis,  # "fact" (checked just now) or "assumption"
        "kind": kind,
        "score": SCORE[kind],
        "link": link,
        "workspace": workspace,
        "when": when,
    }


def gather(
    workspaces: list,  # [(Workspace, runtime)]
    goals: list[dict],
    events: Optional[list[dict]],
    calendar_note: str,
    now: datetime,
) -> tuple[list[dict], list[str]]:
    """Today's candidate items, and notes on what couldn't be checked."""
    from openjarvis.modules.executive.calendar import clock_time

    items: list[dict] = []
    gaps: list[str] = []

    # Calendar.
    if events is None:
        if calendar_note:
            gaps.append(calendar_note)
    else:
        for e in events:
            if e["all_day"]:
                items.append(
                    _item(
                        f"cal:{e['start']}:{e['title']}",
                        e["title"],
                        "On your calendar today (all day).",
                        "Google Calendar",
                        "event",
                        when="all day",
                    )
                )
                continue
            try:
                start = datetime.fromisoformat(e["start"])
            except ValueError:
                continue
            local = start.astimezone().replace(tzinfo=None)
            if local < now.replace(tzinfo=None):
                continue  # already started or over
            soon = (local - now.replace(tzinfo=None)).total_seconds() < 2 * 3600
            items.append(
                _item(
                    f"cal:{e['start']}:{e['title']}",
                    f"{e['title']} at {clock_time(e['start'])}",
                    "On your calendar"
                    + (", within the next two hours." if soon else " today.")
                    + (f" At {e['location']}." if e["location"] else ""),
                    "Google Calendar",
                    "event_soon" if soon else "event",
                    when=clock_time(e["start"]),
                )
            )

    # Goals.
    for g in goals:
        where = g["workspace"]
        if g["overdue"]:
            items.append(
                _item(
                    f"goal:{g['id']}",
                    g["title"],
                    f"Your goal was due {g['due']} and isn't done yet.",
                    "Your goals",
                    "overdue_goal",
                    "/executive",
                    where,
                )
            )
        elif g["horizon"] == "immediate":
            items.append(
                _item(
                    f"goal:{g['id']}",
                    g["title"],
                    "You marked this as needing doing right away.",
                    "Your goals",
                    "immediate_goal",
                    "/executive",
                    where,
                )
            )
        elif g["due_today"] or g["horizon"] == "today":
            items.append(
                _item(
                    f"goal:{g['id']}",
                    g["title"],
                    "You set this goal for today.",
                    "Your goals",
                    "today_goal",
                    "/executive",
                    where,
                )
            )
        elif g["horizon"] == "week":
            items.append(
                _item(
                    f"goal:{g['id']}",
                    g["title"],
                    "One of this week's goals. Suggested for today because "
                    "nothing more urgent is in the way (my assumption).",
                    "Your goals",
                    "week_goal",
                    "/executive",
                    where,
                    basis="assumption",
                )
            )

    # Each workspace's departments.
    for ws, rt in workspaces:
        prefix = "" if ws.private else f"{ws.name}: "
        pending = rt.approvals.pending_count()
        if pending:
            items.append(
                _item(
                    f"approvals:{ws.id}",
                    f"{prefix}answer {pending} approval"
                    + ("" if pending == 1 else "s"),
                    "Waiting in your Approvals inbox; nothing happens until you "
                    "decide.",
                    "Approvals inbox",
                    "approvals",
                    "/approvals",
                    ws.id,
                )
            )
        if rt.store_active():
            shop = rt.store.settings().get("shop_name") or ws.name
            try:
                ship = rt.store.to_ship()
                late = [o for o in ship if o["late"]]
                if late:
                    names = ", ".join(o["name"] for o in late[:4])
                    items.append(
                        _item(
                            f"store:late:{ws.id}",
                            f"{prefix}ship {len(late)} late order"
                            + ("" if len(late) == 1 else "s"),
                            f"{names} {'is' if len(late) == 1 else 'are'} "
                            "past the shipping deadline you set.",
                            f"Shopify ({shop}), checked {now:%H:%M}",
                            "late_orders",
                            "/store",
                            ws.id,
                        )
                    )
                waiting = len(ship) - len(late)
                if waiting > 0:
                    items.append(
                        _item(
                            f"store:ship:{ws.id}",
                            f"{prefix}ship {waiting} order"
                            + ("" if waiting == 1 else "s"),
                            "Paid and waiting to be sent.",
                            f"Shopify ({shop}), checked {now:%H:%M}",
                            "to_ship",
                            "/store",
                            ws.id,
                        )
                    )
                returns = rt.store.returns()
                if returns:
                    items.append(
                        _item(
                            f"store:returns:{ws.id}",
                            f"{prefix}answer {len(returns)} return request"
                            + ("" if len(returns) == 1 else "s"),
                            ", ".join(r["name"] for r in returns[:4])
                            + " asked to send something back.",
                            f"Shopify ({shop})",
                            "returns",
                            "/store",
                            ws.id,
                        )
                    )
                low = rt.store.low_stock()
                if low:
                    names = ", ".join(
                        f"{p['name']} ({p['stock']} left)" for p in low[:3]
                    )
                    items.append(
                        _item(
                            f"store:low:{ws.id}",
                            f"{prefix}reorder low stock",
                            f"Running low: {names}.",
                            f"Shopify ({shop})",
                            "low_stock",
                            "/store",
                            ws.id,
                        )
                    )
            except Exception as exc:  # noqa: BLE001 - shop unreachable
                logger.info("Plan: store unavailable: %s", exc)
                gaps.append(
                    f"I couldn't reach the {shop} store, so it isn't in the plan."
                )
        if rt.markets_active():
            try:
                for a in rt.markets.alerts():
                    if ":rule:" not in a["id"]:
                        continue
                    items.append(
                        _item(
                            f"markets:{a['id']}",
                            f"Look at your price alert: {a['title']}",
                            f"{a['body']} Research only; the decision is yours.",
                            "Markets watchlist (CoinGecko / Finnhub)",
                            "market_rule",
                            "/markets",
                            ws.id,
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                logger.info("Plan: markets unavailable: %s", exc)
                gaps.append("Market prices couldn't be checked just now.")
    return items, gaps


def rank(items: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out = []
    for it in sorted(items, key=lambda i: (-i["score"], i["when"] or "~", i["title"])):
        if it["key"] in seen:
            continue
        seen.add(it["key"])
        out.append(it)
    for n, it in enumerate(out[:MAX_ITEMS], 1):
        it["rank"] = n
    return out[:MAX_ITEMS]


class PlanBook:
    """Plans by day, with what changed and why."""

    def __init__(self, folder: Path, clock: Callable[[], datetime]) -> None:
        self.folder = Path(folder)
        self.clock = clock

    def _file(self, day: date) -> JsonFile:
        return JsonFile(self.folder / f"{day.isoformat()}.json", {})

    def get(self, day: date) -> Optional[dict]:
        data = self._file(day).read()
        return data or None

    def save(self, items: list[dict], gaps: list[str], done: list[dict]) -> dict:
        """Store today's plan; explain the difference from the last one."""
        now = self.clock()
        f = self._file(now.date())
        with f.lock:
            old = f.read()
            changes = list(old.get("changes") or [])
            if old.get("items"):
                change = _diff(old["items"], items, done, now)
                if change["added"] or change["removed"]:
                    changes.append(change)
            plan = {
                "day": now.date().isoformat(),
                "made_at": old.get("made_at")
                or now.astimezone().isoformat(timespec="seconds"),
                "updated_at": now.astimezone().isoformat(timespec="seconds"),
                "items": items,
                "gaps": gaps,
                "changes": changes[-30:],
            }
            f.write(plan)
        self._prune(now.date())
        return plan

    def _prune(self, today: date) -> None:
        try:
            for p in self.folder.glob("*.json"):
                try:
                    d = date.fromisoformat(p.stem)
                except ValueError:
                    continue
                if (today - d).days > KEEP_DAYS:
                    p.unlink(missing_ok=True)
        except OSError:
            pass


def _diff(old: list[dict], new: list[dict], done: list[dict], now: datetime) -> dict:
    before = {i["key"]: i for i in old}
    after = {i["key"]: i for i in new}
    done_keys = {f"goal:{g['id']}" for g in done}
    added = [
        {"title": i["title"], "why": i["why"]}
        for k, i in after.items()
        if k not in before
    ]
    removed = []
    for k, i in before.items():
        if k in after:
            continue
        if k in done_keys:
            reason = "You marked it done."
        elif k.startswith("cal:"):
            reason = "Its time has passed, or it left your calendar."
        elif k.startswith("goal:"):
            reason = "The goal was changed or dropped."
        elif k.startswith("approvals:"):
            reason = "You answered the approvals."
        else:
            reason = "It's no longer true when checked again."
        removed.append({"title": i["title"], "why": reason})
    return {
        "at": now.astimezone().isoformat(timespec="seconds"),
        "added": added,
        "removed": removed,
    }


def spoken(plan: dict, limit: int = 5) -> str:
    items = plan["items"]
    if not items:
        text = "Nothing needs you today from what I can see."
    else:
        bits = [f"{i['rank']}, {i['title']}" for i in items[:limit]]
        more = len(items) - limit
        text = "Here's today, most important first. " + ". ".join(bits) + "."
        if more > 0:
            text += f" And {more} more on the Executive page."
    if plan.get("changes"):
        last = plan["changes"][-1]
        if last["added"] or last["removed"]:
            text += (
                " Since the last plan: "
                + "; ".join(
                    [f"added {a['title']}" for a in last["added"][:2]]
                    + [
                        f"dropped {r['title']} ({r['why'].rstrip('.').lower()})"
                        for r in last["removed"][:2]
                    ]
                )
                + "."
            )
    for g in plan.get("gaps") or []:
        text += " " + g
    return text


def as_text(plan: dict) -> str:
    """For the model: every item with its reason and source."""
    lines = [f"Today's plan ({plan['day']}), ranked by fixed rules:"]
    for i in plan["items"]:
        lines.append(
            f"{i['rank']}. {i['title']} | why: {i['why']} | source: {i['source']} "
            f"| {i['basis']}"
        )
    if not plan["items"]:
        lines.append("Nothing found that needs the owner today.")
    for c in plan.get("changes", [])[-3:]:
        for a in c["added"]:
            lines.append(f"Changed at {c['at']}: added '{a['title']}' ({a['why']})")
        for r in c["removed"]:
            lines.append(f"Changed at {c['at']}: removed '{r['title']}' ({r['why']})")
    for g in plan.get("gaps") or []:
        lines.append(f"Not checked: {g}")
    return "\n".join(lines)
