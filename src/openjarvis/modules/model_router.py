"""Which Claude model answers, what it costs, and the budget (ADR 0014).

Every model call made by the server goes through ``ModelRouter``:

- **Routing** (Claude models only): quick replies and sorting go to the
  Haiku-class model; ordinary chat, tools and briefings to the Sonnet-class
  model; deep research and strategy to the Opus-class model. The owner picks
  the three models on the Costs page, or turns routing off.
- **Ledger**: each call's model, task, tokens and cost is written to
  ``<home>/usage/YYYY-MM.jsonl``. Prices come from upstream's price table.
  Streamed Claude replies don't report tokens, so those are estimated from
  the text length and marked "estimated".
- **Budgets**: a daily and a monthly limit in dollars. At 80% a notification
  warns; at 100% calls go to the local model the owner chose, or, if none is
  chosen, stop with a message until the owner allows more (for the rest of
  today) or raises the limit. Local models cost nothing and are never
  blocked.

The router patches ``generate`` / ``stream`` / ``stream_full`` on the
server's engine object itself, so the engine keeps its type (the server
checks ``isinstance`` on it) and swapping engines inside it (adding a cloud
key) keeps the routing.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Optional

from openjarvis.modules.executive.jsonfile import JsonFile

logger = logging.getLogger(__name__)

TASKS = ("quick", "chat", "deep")
DEFAULTS = {
    "enabled": True,
    "quick": "claude-haiku-5-5",
    "chat": "claude-sonnet-5-5",
    "deep": "claude-opus-5-5",
    "fallback": "",  # a local model to use once the budget is spent
    "daily_usd": 3.0,
    "monthly_usd": 40.0,
    "warn_pct": 80,
}
MAX_LIMIT = 10_000.0

_DEEP = re.compile(
    r"\b(deep(ly)? (research|dive|analysis)|research (report|thoroughly)|"
    r"strateg(y|ic|ies)|business plan|in[- ]depth|thorough(ly)? (analy|compar|review)|"
    r"long[- ]term plan|competitor analysis|market analysis|due diligence|"
    r"quarterly plan|yearly plan|annual plan)\b",
    re.IGNORECASE,
)


def is_claude(model: str) -> bool:
    return str(model or "").startswith("claude-")


def _cost(model: str, prompt: int, completion: int) -> float:
    from openjarvis.engine.cloud import estimate_cost

    try:
        return float(estimate_cost(model, prompt, completion))
    except Exception:  # noqa: BLE001
        return 0.0


def _user_texts(messages, n: int = 2) -> list[str]:
    """The owner's last ``n`` messages, newest first."""
    out: list[str] = []
    for m in reversed(list(messages or [])):
        role = getattr(m, "role", None) or (
            m.get("role") if isinstance(m, dict) else ""
        )
        if getattr(role, "value", role) != "user":
            continue
        content = getattr(m, "content", None)
        if content is None and isinstance(m, dict):
            content = m.get("content")
        out.append(content if isinstance(content, str) else str(content or ""))
        if len(out) >= n:
            break
    return out


def _text(messages) -> tuple[str, int]:
    """(last user message, characters in the whole prompt)."""
    last, total = "", 0
    for m in messages or []:
        content = getattr(m, "content", None)
        if content is None and isinstance(m, dict):
            content = m.get("content")
        content = content if isinstance(content, str) else str(content or "")
        total += len(content)
        role = getattr(m, "role", None) or (
            m.get("role") if isinstance(m, dict) else ""
        )
        role = getattr(role, "value", role)
        if role == "user":
            last = content
    return last, total


# Which workforce agent the current model call is for (``workforce.py``).
AGENT: contextvars.ContextVar[str] = contextvars.ContextVar(
    "alfred_agent", default="alfred"
)


class BudgetReached(RuntimeError):
    pass


class Refused(RuntimeError):
    """A fixed answer given instead of calling any model (e.g. dose questions)."""


class ModelRouter:
    def __init__(
        self,
        home: Path,
        clock: Callable[[], datetime] = datetime.now,
        notify: Optional[Callable[[dict], None]] = None,
    ) -> None:
        self.home = Path(home)
        self.clock = clock
        self.notify = notify
        self.settings_file = JsonFile(self.home / "router.json", {})
        self.folder = self.home / "usage"
        self._lock = threading.RLock()
        self.workspace: Callable[[], str] = lambda: ""
        # Safety: a fixed answer for questions no model should answer.
        self.guard: Callable[[str], Optional[str]] = lambda text: None
        # Health questions go to a local model when the owner chose that.
        self.health_model: Callable[[list[str]], Optional[str]] = lambda t: None
        self.last_task = ""  # what the latest call was routed as

    # -- settings -----------------------------------------------------------------

    def settings(self) -> dict:
        s = {**DEFAULTS, **{k: v for k, v in self.settings_file.read().items()}}
        for k in ("daily_usd", "monthly_usd"):
            try:
                s[k] = max(0.0, min(MAX_LIMIT, float(s[k])))
            except (TypeError, ValueError):
                s[k] = DEFAULTS[k]
        s["warn_pct"] = int(s.get("warn_pct") or 80)
        return s

    def set_settings(self, **changes: Any) -> dict:
        with self.settings_file.lock:
            s = self.settings_file.read()
            for k, v in changes.items():
                if v is None or k not in DEFAULTS:
                    continue
                if k in ("daily_usd", "monthly_usd"):
                    v = float(v)
                    if not 0 <= v <= MAX_LIMIT:
                        raise ValueError("Use a limit between $0 and $10,000.")
                elif k == "warn_pct":
                    v = int(v)
                    if not 10 <= v <= 99:
                        raise ValueError("Warn between 10% and 99%.")
                elif k == "enabled":
                    v = bool(v)
                else:
                    v = str(v).strip()
                    if k in TASKS and not is_claude(v):
                        raise ValueError("Routing picks between Claude models.")
                    if k == "fallback" and is_claude(v):
                        raise ValueError("The fallback must be a local model.")
                s[k] = v
            self.settings_file.write(s)
        return self.settings()

    def allow_today(self) -> dict:
        """Let cloud calls continue for the rest of today despite the limit."""
        with self.settings_file.lock:
            s = self.settings_file.read()
            s["allowed_on"] = self.clock().date().isoformat()
            self.settings_file.write(s)
        return self.status()

    def _allowed_today(self) -> bool:
        return (
            self.settings_file.read().get("allowed_on")
            == self.clock().date().isoformat()
        )

    # -- ledger -----------------------------------------------------------------------

    def _month_file(self, when: datetime) -> Path:
        return self.folder / f"{when:%Y-%m}.jsonl"

    def entries(self, when: Optional[datetime] = None) -> list[dict]:
        path = self._month_file(when or self.clock())
        out = []
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue
        except OSError:
            pass
        return out

    def record(
        self,
        model: str,
        requested: str,
        task: str,
        prompt: int,
        completion: int,
        estimated: bool,
        note: str = "",
    ) -> Optional[dict]:
        if task in ("local", "health"):
            return None  # local models cost nothing; not kept
        now = self.clock()
        entry = {
            "ts": now.timestamp(),
            "day": now.date().isoformat(),
            "model": model,
            "requested": requested,
            "task": task,
            "prompt_tokens": int(prompt),
            "completion_tokens": int(completion),
            "cost": round(_cost(model, prompt, completion), 6),
            "estimated": bool(estimated),
            "workspace": self.workspace(),
            "agent": AGENT.get(),
            "note": note,
        }
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            with open(self._month_file(now), "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        self._check_warnings()
        return entry

    def spent(self) -> tuple[float, float]:
        """(today, this month) in dollars."""
        today = self.clock().date().isoformat()
        rows = self.entries()
        month = sum(r.get("cost", 0.0) for r in rows)
        day = sum(r.get("cost", 0.0) for r in rows if r.get("day") == today)
        return round(day, 4), round(month, 4)

    def spent_by_agent(self, workspace: str = "") -> dict[str, float]:
        """This month's spend per workforce agent (in one workspace, if given)."""
        out: dict[str, float] = {}
        for r in self.entries():
            if workspace and r.get("workspace") != workspace:
                continue
            a = r.get("agent") or "alfred"
            out[a] = out.get(a, 0.0) + r.get("cost", 0.0)
        return {k: round(v, 4) for k, v in out.items()}

    # -- budget ----------------------------------------------------------------------

    def over(self) -> str:
        """'' when cloud calls may go ahead; otherwise which limit was reached."""
        s = self.settings()
        day, month = self.spent()
        if self._allowed_today():
            return ""
        if s["daily_usd"] and day >= s["daily_usd"]:
            return "daily"
        if s["monthly_usd"] and month >= s["monthly_usd"]:
            return "monthly"
        return ""

    def status(self) -> dict:
        s = self.settings()
        day, month = self.spent()

        def pct(v: float, limit: float) -> float:
            return round(100 * v / limit, 1) if limit else 0.0

        return {
            "today": {
                "spent": day,
                "limit": s["daily_usd"],
                "pct": pct(day, s["daily_usd"]),
            },
            "month": {
                "spent": month,
                "limit": s["monthly_usd"],
                "pct": pct(month, s["monthly_usd"]),
            },
            "over": self.over(),
            "allowed_today": self._allowed_today(),
        }

    def _check_warnings(self) -> None:
        if self.notify is None:
            return
        s = self.settings()
        st = self.status()
        day = self.clock().date().isoformat()
        month = f"{self.clock():%Y-%m}"
        for key, label, stamp in (
            ("today", "today's", day),
            ("month", "this month's", month),
        ):
            p = st[key]["pct"]
            if not st[key]["limit"]:
                continue
            level = 100 if p >= 100 else s["warn_pct"] if p >= s["warn_pct"] else 0
            if not level:
                continue
            if level == 100:
                fb = s["fallback"]
                body = f"Spent ${st[key]['spent']:.2f} of ${st[key]['limit']:.2f}. " + (
                    f"Alfred is using your local model ({fb}) until it resets."
                    if fb
                    else "Cloud replies are paused. Allow more on the Costs page."
                )
                title = f"You've reached {label} AI budget"
            else:
                body = f"Spent ${st[key]['spent']:.2f} of ${st[key]['limit']:.2f}."
                title = f"{level}% of {label} AI budget used"
            self.notify(
                {
                    "id": f"budget:{key}:{stamp}:{level}",
                    "title": title,
                    "body": body,
                    "link": "/costs",
                    "category": "budget",
                }
            )

    # -- routing -----------------------------------------------------------------------

    def choose(self, messages, model: str, kwargs: dict) -> tuple[str, str]:
        """(model to use, task). Raises BudgetReached when nothing may answer."""
        texts = _user_texts(messages)
        refusal = self.guard(texts[0] if texts else "")
        if refusal:
            self.last_task = "refused"
            raise Refused(refusal)
        local = self.health_model(texts) if is_claude(model) else None
        if local:
            self.last_task = "health"
            return local, "health"
        model, task = self._choose(messages, model, kwargs)
        self.last_task = task
        return model, task

    def _choose(self, messages, model: str, kwargs: dict) -> tuple[str, str]:
        s = self.settings()
        task = "chat"
        if is_claude(model):
            last, _ = _text(messages)
            if _DEEP.search(last):
                task = "deep"
            else:
                try:
                    from openjarvis.learning.routing.complexity import score_complexity

                    tier = score_complexity(last).tier
                except Exception:  # noqa: BLE001
                    tier = "moderate"
                if tier in ("complex", "very_complex"):
                    task = "deep"
                elif (
                    tier == "trivial"
                    and len(last.split()) <= 4
                    and not kwargs.get("tools")
                ):
                    task = "quick"  # "thanks", "hi", "ok": no tools, a line back
            if s["enabled"]:
                model = s[task] or model
            limit = self.over()
            if limit:
                if s["fallback"]:
                    return s["fallback"], "fallback"
                raise BudgetReached(limit)
        else:
            task = "local"
        return model, task

    def blocked_text(self, limit: str) -> str:
        s = self.settings()
        amount = s["daily_usd"] if limit == "daily" else s["monthly_usd"]
        span = "today's" if limit == "daily" else "this month's"
        return (
            f"I've reached {span} AI budget (${amount:.2f}), so I've paused cloud "
            "replies. On the Costs page you can allow more for today, raise the "
            "limit, or pick a local model for me to use instead."
        )

    # -- installing on an engine ---------------------------------------------

    def install(self, engine: Any) -> None:
        """Route every call made through ``engine`` (idempotent)."""
        from openjarvis.engine._stubs import InferenceEngine

        if not isinstance(engine, InferenceEngine):
            return
        if getattr(engine, "_jos_router", None) is self:
            return
        originals = {
            name: getattr(engine, name)
            for name in ("generate", "stream", "stream_full")
            if callable(getattr(engine, name, None))
        }
        router = self

        def generate(messages, *, model: str = "", **kwargs: Any):
            try:
                use, task = router.choose(messages, model, kwargs)
            except (BudgetReached, Refused) as exc:
                text = (
                    str(exc)
                    if isinstance(exc, Refused)
                    else router.blocked_text(str(exc))
                )
                return {
                    "content": text,
                    "usage": {
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "total_tokens": 0,
                    },
                    "model": model,
                    "finish_reason": "stop",
                }
            result = originals["generate"](messages, model=use, **kwargs)
            try:
                usage = (result or {}).get("usage") or {}
                p, c = usage.get("prompt_tokens"), usage.get("completion_tokens")
                estimated = not (p or c)
                if estimated:
                    _, chars = _text(messages)
                    p, c = chars // 4, len(str(result.get("content") or "")) // 4
                router.record(use, model, task, p or 0, c or 0, estimated)
            except Exception:  # noqa: BLE001 - never break a reply over the ledger
                logger.debug("Could not record usage", exc_info=True)
            return result

        def _streamer(name: str, chunk_text: Callable[[Any], str]):
            async def run(messages, *, model: str = "", **kwargs: Any) -> AsyncIterator:
                try:
                    use, task = router.choose(messages, model, kwargs)
                except (BudgetReached, Refused) as exc:
                    text = (
                        str(exc)
                        if isinstance(exc, Refused)
                        else router.blocked_text(str(exc))
                    )
                    if name == "stream":
                        yield text
                    else:
                        from openjarvis.engine._stubs import StreamChunk

                        yield StreamChunk(content=text, finish_reason="stop")
                    return
                out_chars = 0
                usage: dict = {}
                async for chunk in originals[name](messages, model=use, **kwargs):
                    out_chars += len(chunk_text(chunk) or "")
                    u = getattr(chunk, "usage", None)
                    if isinstance(u, dict) and u:
                        usage = u
                    yield chunk
                try:
                    p, c = usage.get("prompt_tokens"), usage.get("completion_tokens")
                    estimated = not (p or c)
                    if estimated:
                        _, chars = _text(messages)
                        p, c = chars // 4, out_chars // 4
                    router.record(use, model, task, p or 0, c or 0, estimated)
                except Exception:  # noqa: BLE001
                    logger.debug("Could not record usage", exc_info=True)

            return run

        engine.generate = generate
        if "stream" in originals:
            engine.stream = _streamer(
                "stream", lambda ch: ch if isinstance(ch, str) else ""
            )
        if "stream_full" in originals:
            engine.stream_full = _streamer(
                "stream_full", lambda ch: getattr(ch, "content", "") or ""
            )
        engine._jos_router = self

    # -- the cost report -----------------------------------------------------

    def report(self) -> dict:
        rows = self.entries()
        by_model: dict[str, dict] = {}
        by_task: dict[str, dict] = {}
        by_day: dict[str, float] = {}
        estimated = 0.0
        for r in rows:
            for book, key in (
                (by_model, r.get("model", "?")),
                (by_task, r.get("task", "?")),
            ):
                b = book.setdefault(key, {"calls": 0, "cost": 0.0, "tokens": 0})
                b["calls"] += 1
                b["cost"] += r.get("cost", 0.0)
                b["tokens"] += r.get("prompt_tokens", 0) + r.get("completion_tokens", 0)
            by_day[r.get("day", "?")] = by_day.get(r.get("day", "?"), 0.0) + r.get(
                "cost", 0.0
            )
            if r.get("estimated"):
                estimated += r.get("cost", 0.0)
        total = sum(by_day.values())
        for book in (by_model, by_task):
            for b in book.values():
                b["cost"] = round(b["cost"], 4)
        return {
            "settings": self.settings(),
            "status": self.status(),
            "by_model": by_model,
            "by_task": by_task,
            "by_day": [
                {"day": d, "cost": round(c, 4)} for d, c in sorted(by_day.items())
            ],
            "estimated_share": round(estimated / total, 3) if total else 0.0,
            "recent": list(reversed(rows[-50:])),
            "month": f"{self.clock():%Y-%m}",
            "prices_from": "upstream price table (engine/cloud.py); check your "
            "Anthropic console for the exact bill",
        }

    def week_text(self, now: datetime) -> str:
        """One line for the weekly review."""
        start = now.timestamp() - 7 * 86400
        rows = [r for r in self.entries(now) if r.get("ts", 0) >= start]
        if now.day < 7:  # the week spans last month too
            prev = now.replace(day=1).timestamp() - 86400
            rows += [
                r
                for r in self.entries(datetime.fromtimestamp(prev))
                if r.get("ts", 0) >= start
            ]
        if not rows:
            return ""
        cost = sum(r.get("cost", 0.0) for r in rows)
        _, month = self.spent()
        return (
            f"${cost:.2f} on AI this week over {len(rows)} calls; ${month:.2f} so far "
            f"this month of your ${self.settings()['monthly_usd']:.2f} limit."
        )
