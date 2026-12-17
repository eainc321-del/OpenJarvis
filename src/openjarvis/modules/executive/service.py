"""The executive layer of one ALFRED install (ADR 0014).

Ties goals, today's plan, briefings, recommendations, memory and the
read-only calendar to the workspaces:

- the **Personal** workspace sees everything the owner has (every
  workspace's goals, stores and markets, and the calendar);
- a **business** workspace sees only its own goals, memory and departments.

Nothing here spends money: plans and briefings are put together from the
departments' own figures by fixed rules, and the model only reads them out.
"""

from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from openjarvis.modules.executive import plan as planmod
from openjarvis.modules.executive.calendar import (
    CalendarError,
    GoogleCalendar,
    clock_time,
)
from openjarvis.modules.executive.goals import HORIZON_LABEL, GoalBook
from openjarvis.modules.executive.jsonfile import JsonFile
from openjarvis.modules.executive.memory import MemoryBook
from openjarvis.modules.executive.recommend import RecommendationBook
from openjarvis.modules.notify import valid_time

logger = logging.getLogger(__name__)

DEFAULT_EVENING = "18:00"
WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
BRIEFING_KINDS = ("morning", "evening", "weekly")
KEEP_BRIEFINGS = 90


class Executive:
    def __init__(self, mgr) -> None:  # WorkspaceManager
        self.mgr = mgr
        self.home = Path(mgr.home) / "executive"
        self.goals = GoalBook(self.home / "goals.json", clock=lambda: mgr.clock())
        self.plans = planmod.PlanBook(self.home / "plans", clock=lambda: mgr.clock())
        self.settings_file = JsonFile(self.home / "settings.json", {})
        self._calendar: Optional[GoogleCalendar] = None
        self._books: dict[tuple[str, str], Any] = {}
        self._lock = threading.RLock()
        # Set by the model router once it exists (for the weekly cost line).
        self.spend: Any = None

    # -- per-workspace books --------------------------------------------------

    def memory(self, ws_id: str) -> MemoryBook:
        return self._book("memory", ws_id)

    def recommendations(self, ws_id: str) -> RecommendationBook:
        return self._book("recs", ws_id)

    def _book(self, kind: str, ws_id: str):
        self.mgr.get(ws_id)  # raises KeyError for an unknown workspace
        with self._lock:
            book = self._books.get((kind, ws_id))
            if book is None:
                folder = self.mgr._folder(ws_id)
                if kind == "memory":
                    book = MemoryBook(
                        folder / "memory.json", clock=lambda: self.mgr.clock()
                    )
                else:
                    book = RecommendationBook(
                        folder / "recommendations.json", clock=lambda: self.mgr.clock()
                    )
                self._books[(kind, ws_id)] = book
            return book

    def forget_workspace(self, ws_id: str) -> None:
        """A business workspace was deleted: its goals go too."""
        self.goals.forget_workspace(ws_id)
        with self._lock:
            for key in [k for k in self._books if k[1] == ws_id]:
                self._books.pop(key, None)

    def visible(self, ws_id: Optional[str] = None) -> set[str]:
        ws = self.mgr.get(ws_id) if ws_id else self.mgr.active()
        if ws.private:
            return {w.id for w in self.mgr.list()}
        return {ws.id}

    # -- calendar -------------------------------------------------------------

    def calendar(self) -> GoogleCalendar:
        with self._lock:
            if self._calendar is None:
                from openjarvis.modules.workspaces import PERSONAL

                self._calendar = GoogleCalendar(
                    self.mgr._secrets(PERSONAL), clock=lambda: self.mgr.clock()
                )
            return self._calendar

    def events(self, day) -> tuple[Optional[list[dict]], str]:
        """(events or None, why not)."""
        cal = self.calendar()
        if not cal.connected():
            return None, ""
        try:
            return cal.events(day), ""
        except CalendarError as exc:
            return None, f"Your calendar couldn't be read: {exc}"

    # -- settings ---------------------------------------------------------------

    def settings(self) -> dict:
        s = self.settings_file.read()
        evening = s.get("evening", DEFAULT_EVENING)
        if evening and not valid_time(evening):
            evening = DEFAULT_EVENING
        weekly = s.get("weekly_day", "sunday")
        return {
            "morning": self.mgr.briefing_time(),
            "evening": evening,
            "weekly_day": weekly if weekly in WEEKDAYS else "sunday",
        }

    def set_settings(
        self, evening: Optional[str] = None, weekly_day: Optional[str] = None
    ) -> dict:
        with self.settings_file.lock:
            s = self.settings_file.read()
            if evening is not None:
                evening = evening.strip()
                if evening and not valid_time(evening):
                    raise ValueError(
                        "Use a time like 18:00, or leave it empty for off."
                    )
                s["evening"] = evening
            if weekly_day is not None:
                day = weekly_day.strip().lower()
                if day not in WEEKDAYS:
                    raise ValueError("Pick a day of the week.")
                s["weekly_day"] = day
            self.settings_file.write(s)
        return self.settings()

    # -- today's plan -------------------------------------------------------------

    def _pairs(self, ws_ids: set[str]) -> list:
        return [(w, self.mgr.runtime(w.id)) for w in self.mgr.list() if w.id in ws_ids]

    def today_plan(self, ws_id: Optional[str] = None) -> dict:
        ws = self.mgr.get(ws_id) if ws_id else self.mgr.active()
        seen = self.visible(ws.id)
        now = self.mgr.clock()
        if ws.private:
            events, note = self.events(now.date())
        else:
            events, note = None, ""
        goals = self.goals.list(seen)
        items, gaps = planmod.gather(self._pairs(seen), goals, events, note, now)
        ranked = planmod.rank(items)
        if not ws.private:
            # A business workspace's plan is its own; it doesn't replace the owner's.
            return {
                "day": now.date().isoformat(),
                "made_at": now.astimezone().isoformat(timespec="seconds"),
                "updated_at": now.astimezone().isoformat(timespec="seconds"),
                "items": ranked,
                "gaps": gaps,
                "changes": [],
                "workspace": ws.id,
            }
        start = datetime.combine(now.date(), datetime.min.time()).timestamp()
        done = self.goals.done_since(start, seen)
        plan = self.plans.save(ranked, gaps, done)
        return {**plan, "workspace": ws.id}

    # -- briefings ----------------------------------------------------------------

    def briefing(self, kind: str = "morning", save: bool = True) -> dict:
        """The owner's briefing across every workspace."""
        if kind not in BRIEFING_KINDS:
            raise ValueError("Briefings are morning, evening or weekly.")
        now = self.mgr.clock()
        sections = getattr(self, f"_{kind}")(now)
        sections = [s for s in sections if s.get("text")]
        title = {
            "morning": "Your morning briefing",
            "evening": "Your evening briefing",
            "weekly": "Your weekly review",
        }[kind]
        b = {
            "kind": kind,
            "title": title,
            "day": now.date().isoformat(),
            "created_at": now.astimezone().isoformat(timespec="seconds"),
            "sections": sections,
            "spoken": _spoken(kind, now, sections),
        }
        # Health stays in the encrypted health store: saved copies say where.
        kept = [
            {**s, "text": PRIVATE_NOTE} if s.get("private") else s for s in sections
        ]
        b["stored_spoken"] = _spoken(kind, now, kept)
        if save:
            JsonFile(self.home / "briefings" / f"{b['day']}-{kind}.json", {}).write(
                {**b, "sections": kept, "spoken": b["stored_spoken"]}
            )
            self._prune_briefings(now)
        return b

    def health_shareable(self) -> bool:
        """May health sections go to the model answering right now?"""
        from openjarvis.modules.workspaces import PERSONAL

        try:
            return not self.mgr.runtime(PERSONAL).health_gate()
        except Exception:  # noqa: BLE001
            return False

    def briefings(self, limit: int = 30) -> list[dict]:
        folder = self.home / "briefings"
        if not folder.is_dir():
            return []
        out = []
        for p in sorted(folder.glob("*.json"), reverse=True)[:limit]:
            b = JsonFile(p, {}).read()
            if b:
                out.append(b)
        return out

    def _prune_briefings(self, now: datetime) -> None:
        folder = self.home / "briefings"
        cutoff = (now - timedelta(days=KEEP_BRIEFINGS)).date().isoformat()
        for p in folder.glob("*.json"):
            if p.stem[:10] < cutoff:
                p.unlink(missing_ok=True)

    def _departments(self, ws, rt, kind: str) -> list[dict]:
        out = []
        prefix = "" if ws.private else f"{ws.name} · "
        if rt.store_active():
            shop = rt.store.settings().get("shop_name") or ws.name
            try:
                if kind == "morning":
                    text = rt.store.briefing()
                elif kind == "evening":
                    t = rt.store.sales("today")
                    ship = rt.store.to_ship()
                    text = (
                        f"Today: {t['orders']} order{'s' if t['orders'] != 1 else ''} "
                        f"for {rt.store.money(t['revenue'])}. "
                        + (
                            f"{len(ship)} still to ship."
                            if ship
                            else "Everything has shipped."
                        )
                    )
                else:
                    w = rt.store.sales("week")
                    best = ", ".join(b["title"] for b in w["best_sellers"][:3])
                    text = (
                        f"{w['period']}: {w['orders']} orders, "
                        f"{rt.store.money(w['revenue'])} in sales"
                        + (
                            f", {rt.store.money(w['gross_profit'])} gross profit on "
                            "items with a cost set"
                            if w["gross_profit"] is not None
                            else ""
                        )
                        + "."
                        + (f" Best sellers: {best}." if best else "")
                    )
            except Exception as exc:  # noqa: BLE001
                logger.info("Briefing: store unavailable: %s", exc)
                text = "I couldn't reach the store just now."
            out.append(
                {"title": f"{prefix}Store", "text": text, "source": f"Shopify ({shop})"}
            )
        if rt.markets_active():
            try:
                text = rt.markets.briefing()
            except Exception as exc:  # noqa: BLE001
                logger.info("Briefing: markets unavailable: %s", exc)
                text = "Market prices couldn't be checked just now."
            if text:
                text += " Research only, not advice."
            out.append(
                {
                    "title": f"{prefix}Markets",
                    "text": text,
                    "source": "CoinGecko / Finnhub",
                }
            )
        if rt.health_active():
            try:
                text = rt.health.briefing(kind)
            except Exception as exc:  # noqa: BLE001
                logger.info("Briefing: health unavailable: %s", exc)
                text = "Glucose couldn't be read just now."
            if text:
                out.append(
                    {
                        "title": "Health",
                        "text": text,
                        "source": rt.health.status()["source_name"]
                        or "Your health log",
                        # Kept out of saved files and cloud models (ADR 0015).
                        "private": True,
                    }
                )
        return out

    def _calendar_section(self, day, label: str) -> Optional[dict]:
        events, note = self.events(day)
        if events is None:
            return (
                {"title": label, "text": note, "source": "Google Calendar"}
                if note
                else None
            )
        if not events:
            text = "Nothing on your calendar."
        else:
            bits = [
                e["title"] if e["all_day"] else f"{clock_time(e['start'])} {e['title']}"
                for e in events[:6]
            ]
            text = "; ".join(bits) + ("; and more." if len(events) > 6 else ".")
        return {"title": label, "text": text, "source": "Google Calendar"}

    def _morning(self, now: datetime) -> list[dict]:
        from openjarvis.modules.workspaces import PERSONAL

        sections: list[dict] = []
        cal = self._calendar_section(now.date(), "Today's schedule")
        if cal:
            sections.append(cal)
        plan = self.today_plan(PERSONAL)
        if plan["items"]:
            top = "; ".join(f"{i['rank']}. {i['title']}" for i in plan["items"][:3])
            sections.append(
                {
                    "title": "Top of today's plan",
                    "text": top + ".",
                    "source": "Today's plan",
                }
            )
        for ws, rt in self._pairs({w.id for w in self.mgr.list()}):
            sections += self._departments(ws, rt, "morning")
        sections.append(self._goals_section(now))
        sections.append(self._approvals_section())
        return sections

    def _evening(self, now: datetime) -> list[dict]:
        start = datetime.combine(now.date(), datetime.min.time()).timestamp()
        all_ws = {w.id for w in self.mgr.list()}
        done = self.goals.done_since(start, all_ws)
        sections = [
            {
                "title": "Done today",
                "text": (
                    "You finished " + "; ".join(g["title"] for g in done[:6]) + "."
                    if done
                    else "No goals marked done today."
                ),
                "source": "Your goals",
            }
        ]
        for ws, rt in self._pairs(all_ws):
            sections += self._departments(ws, rt, "evening")
        sections.append(self._approvals_section())
        tomorrow = now.date() + timedelta(days=1)
        due = [
            g
            for g in self.goals.list(all_ws)
            if g["horizon"] == "tomorrow" or g["due"] == tomorrow.isoformat()
        ]
        if due:
            sections.append(
                {
                    "title": "Tomorrow",
                    "text": "Set for tomorrow: "
                    + "; ".join(g["title"] for g in due[:6])
                    + ".",
                    "source": "Your goals",
                }
            )
        cal = self._calendar_section(tomorrow, "Tomorrow's schedule")
        if cal:
            sections.append(cal)
        return sections

    def _weekly(self, now: datetime) -> list[dict]:
        all_ws = {w.id for w in self.mgr.list()}
        week_ago = (now - timedelta(days=7)).timestamp()
        done = self.goals.done_since(week_ago, all_ws)
        sections = [
            {
                "title": "Goals finished this week",
                "text": (
                    f"{len(done)}: " + "; ".join(g["title"] for g in done[:8]) + "."
                    if done
                    else "None marked done this week."
                ),
                "source": "Your goals",
            }
        ]
        open_goals = self.goals.list(all_ws)
        counts: dict[str, int] = {}
        for g in open_goals:
            counts[g["horizon"]] = counts.get(g["horizon"], 0) + 1
        if counts:
            text = ", ".join(
                f"{n} {HORIZON_LABEL[h].lower()}" for h, n in counts.items()
            )
            overdue = [g for g in open_goals if g["overdue"]]
            if overdue:
                text += f". {len(overdue)} overdue: " + "; ".join(
                    g["title"] for g in overdue[:4]
                )
            sections.append(
                {"title": "Open goals", "text": text + ".", "source": "Your goals"}
            )
        for ws, rt in self._pairs(all_ws):
            sections += self._departments(ws, rt, "weekly")
        taken = dismissed = opened = 0
        for w in self.mgr.list():
            for r in self.recommendations(w.id).list(None):
                if r["created_at"] >= week_ago:
                    opened += 1
                if (r.get("decided_at") or 0) >= week_ago:
                    taken += r["status"] == "taken"
                    dismissed += r["status"] == "dismissed"
        if opened or taken or dismissed:
            sections.append(
                {
                    "title": "Recommendations",
                    "text": f"{opened} made this week; you took {taken} and "
                    f"dismissed {dismissed}.",
                    "source": "Recommendations",
                }
            )
        if self.spend is not None:
            try:
                text = self.spend(now)
            except Exception:  # noqa: BLE001
                text = ""
            if text:
                sections.append(
                    {"title": "AI costs", "text": text, "source": "Cost ledger"}
                )
        sections.append(self._approvals_section())
        return sections

    def _goals_section(self, now: datetime) -> dict:
        goals = self.goals.list({w.id for w in self.mgr.list()})
        today = [
            g for g in goals if g["due_today"] or g["horizon"] in ("immediate", "today")
        ]
        overdue = [g for g in goals if g["overdue"]]
        bits = []
        if overdue:
            bits.append(f"{len(overdue)} overdue")
        if today:
            bits.append(f"{len(today)} for today")
        if not bits:
            return {"title": "Goals", "text": "", "source": "Your goals"}
        return {
            "title": "Goals",
            "text": "Goals: " + " and ".join(bits) + ".",
            "source": "Your goals",
        }

    def _approvals_section(self) -> dict:
        n = self.mgr.pending_count()
        return {
            "title": "Approvals",
            "text": (
                f"{n} {'thing is' if n == 1 else 'things are'} waiting for approval."
                if n
                else ""
            ),
            "source": "Approvals inbox",
        }

    # -- what is due to pop up ------------------------------------------------------

    def has_anything(self) -> bool:
        return bool(
            any(rt.any_active() for rt in self.mgr.runtimes())
            or self.goals.list(None)
            or self.calendar().connected()
        )

    def due(self) -> list[dict]:
        """Evening and weekly briefings, once each, at or after their time."""
        s = self.settings()
        if not s["evening"] or not self.has_anything():
            return []
        now = self.mgr.clock()
        hour, minute = (int(x) for x in s["evening"].split(":"))
        if (now.hour, now.minute) < (hour, minute):
            return []
        today = now.date().isoformat()
        weekly = WEEKDAYS[now.weekday()] == s["weekly_day"]
        out = []
        with self.settings_file.lock:
            data = self.settings_file.read()
            given = data.get("given") or {}
            todo = [k for k in ("evening", "weekly") if given.get(k) != today]
            if not weekly and "weekly" in todo:
                todo.remove("weekly")
            if not todo:
                return []
            for k in todo:
                given[k] = today
            data["given"] = given
            self.settings_file.write(data)
        for k in todo:
            b = self.briefing(k)
            out.append(
                {
                    "id": f"briefing:{k}:{today}",
                    "title": b["title"],
                    "body": b["spoken"],
                    "stored_body": b["stored_spoken"],
                    "link": "/executive",
                    "kind": "briefing",
                    "category": "briefing",
                }
            )
        return out

    # -- what the model is told -----------------------------------------------------

    def prompt_note(self, ws) -> str:
        notes = [
            "You are also the owner's chief of staff. When asked what to do today "
            "(or what's next), call executive_today_plan and give its ranked items "
            "with their reasons; if the plan changed since earlier, say what "
            "changed and why. For a briefing call executive_briefing. Keep goals "
            "with the goals_ tools when the owner sets or finishes one.",
            "When you recommend something important, save it with "
            "executive_recommend: action, reasoning, evidence with sources, benefit, "
            "risks, cost, time, urgency, confidence, alternatives, what needs "
            "approval, next steps. Label what is a checked fact and what is your "
            "assumption; never invent figures.",
            "Only save a memory with memory_remember when the owner asks you to "
            "remember something; never store passwords, keys or card numbers.",
        ]
        mem = self.memory(ws.id).prompt_note(ws.name)
        if mem:
            notes.append(mem)
        goals = self.goals.list(self.visible(ws.id))[:6]
        if goals:
            notes.append(
                "Open goals: "
                + "; ".join(f"{g['title']} ({g['label'].lower()})" for g in goals)
                + "."
            )
        return " ".join(notes)


PRIVATE_NOTE = "Your health figures are on the Health page."


def _spoken(kind: str, now: datetime, sections: list[dict]) -> str:
    if kind == "morning":
        part = (
            "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
        )
        lead = f"Good {part}."
    elif kind == "evening":
        lead = "Here's how today went."
    else:
        lead = "Here's your week."
    body = " ".join(_sentence(s) for s in sections)
    return f"{lead} {body}".strip() if body else f"{lead} Nothing to report."


def _sentence(s: dict) -> str:
    text = s["text"].strip()
    if s["title"] in ("Today's schedule", "Tomorrow's schedule") and not re.match(
        r"(Nothing|Your calendar)", text
    ):
        text = f"{'Today' if s['title'].startswith('Today') else 'Tomorrow'}: {text}"
    if s["title"] == "Top of today's plan":
        text = f"First up: {text}"
    return text if text.endswith((".", "!", "?")) else text + "."
