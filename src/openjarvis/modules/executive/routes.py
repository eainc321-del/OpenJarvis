"""HTTP routes for the executive layer (under ``/v1/personal``)."""

from __future__ import annotations

import html
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.executive.calendar import CALLBACK_PATH, SCOPE, CalendarError
from openjarvis.modules.executive.memory import MemoryRefused
from openjarvis.modules.runtime import get_manager
from openjarvis.modules.workspaces import WorkspaceManager

router = APIRouter(tags=["personal"])


def manager(request: Request) -> WorkspaceManager:
    return get_manager(request.app)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _bad(exc: Exception, code: int = 422) -> HTTPException:
    return HTTPException(status_code=code, detail=str(exc).strip("'\""))


# -- today's plan and briefings -------------------------------------------------


@router.get("/executive/plan")
def today_plan(mgr: WorkspaceManager = Depends(manager)) -> dict[str, Any]:
    from openjarvis.modules.executive.plan import spoken

    plan = mgr.executive.today_plan()
    return {**plan, "spoken": spoken(plan)}


@router.get("/executive/briefings")
def briefings(mgr: WorkspaceManager = Depends(manager)) -> dict[str, Any]:
    return {"briefings": mgr.executive.briefings()}


@router.post("/executive/briefings/{kind}")
def make_briefing(kind: str, mgr: WorkspaceManager = Depends(manager)) -> dict:
    if not mgr.active().private:
        raise HTTPException(
            status_code=409,
            detail="Briefings cover every workspace; open them in Personal.",
        )
    try:
        return mgr.executive.briefing(kind)
    except ValueError as exc:
        raise _bad(exc, 404) from exc


class ScheduleBody(_Body):
    morning: Optional[str] = Field(default=None, max_length=5)
    evening: Optional[str] = Field(default=None, max_length=5)
    weekly_day: Optional[str] = Field(default=None, max_length=10)


@router.get("/executive/settings")
def exec_settings(mgr: WorkspaceManager = Depends(manager)) -> dict[str, str]:
    return mgr.executive.settings()


@router.put("/executive/settings")
def set_exec_settings(
    body: ScheduleBody, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, str]:
    try:
        if body.morning is not None:
            mgr.set_briefing_time(body.morning)
        return mgr.executive.set_settings(body.evening, body.weekly_day)
    except ValueError as exc:
        raise _bad(exc) from exc


# -- goals ----------------------------------------------------------------------


class GoalBody(_Body):
    title: str = Field(min_length=1, max_length=200)
    horizon: str = "week"
    due: str = Field(default="", max_length=10)
    notes: str = Field(default="", max_length=1000)


class GoalChange(_Body):
    title: Optional[str] = Field(default=None, max_length=200)
    horizon: Optional[str] = None
    due: Optional[str] = Field(default=None, max_length=10)
    notes: Optional[str] = Field(default=None, max_length=1000)
    status: Optional[str] = None


def _goal_in_view(mgr: WorkspaceManager, goal_id: str) -> dict:
    try:
        g = mgr.executive.goals.get(goal_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such goal.") from exc
    if g["workspace"] not in mgr.executive.visible():
        raise HTTPException(status_code=404, detail="No such goal.")
    return g


@router.get("/executive/goals")
def goals(
    status: str = "open", mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    names = {w.id: w.name for w in mgr.list()}
    items = mgr.executive.goals.list(
        mgr.executive.visible(), None if status == "all" else status
    )
    for g in items:
        g["workspace_name"] = names.get(g["workspace"], "")
    return {"goals": items}


@router.post("/executive/goals")
def add_goal(body: GoalBody, mgr: WorkspaceManager = Depends(manager)) -> dict:
    try:
        return mgr.executive.goals.add(
            body.title, body.horizon, mgr.active().id, body.notes, body.due
        )
    except ValueError as exc:
        raise _bad(exc) from exc


@router.patch("/executive/goals/{goal_id}")
def change_goal(
    goal_id: str, body: GoalChange, mgr: WorkspaceManager = Depends(manager)
) -> dict:
    _goal_in_view(mgr, goal_id)
    try:
        return mgr.executive.goals.update(goal_id, **body.model_dump())
    except ValueError as exc:
        raise _bad(exc) from exc


@router.delete("/executive/goals/{goal_id}")
def delete_goal(goal_id: str, mgr: WorkspaceManager = Depends(manager)) -> dict:
    _goal_in_view(mgr, goal_id)
    mgr.executive.goals.delete(goal_id)
    return {"deleted": goal_id}


# -- recommendations ----------------------------------------------------------------


class RecDecision(_Body):
    status: str


@router.get("/executive/recommendations")
def recommendations(
    status: str = "open", mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    book = mgr.executive.recommendations(mgr.active().id)
    return {"recommendations": book.list(None if status == "all" else status)}


@router.put("/executive/recommendations/{rec_id}")
def decide_recommendation(
    rec_id: str, body: RecDecision, mgr: WorkspaceManager = Depends(manager)
) -> dict:
    try:
        return mgr.executive.recommendations(mgr.active().id).decide(
            rec_id, body.status
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such recommendation.") from exc
    except ValueError as exc:
        raise _bad(exc) from exc


@router.delete("/executive/recommendations/{rec_id}")
def delete_recommendation(
    rec_id: str, mgr: WorkspaceManager = Depends(manager)
) -> dict:
    try:
        mgr.executive.recommendations(mgr.active().id).delete(rec_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such recommendation.") from exc
    return {"deleted": rec_id}


# -- memory (the active workspace's) --------------------------------------------------


class MemoryBody(_Body):
    text: str = Field(min_length=1, max_length=1000)
    kind: str = "fact"
    pinned: bool = False


class MemoryChange(_Body):
    text: Optional[str] = Field(default=None, max_length=1000)
    kind: Optional[str] = None
    pinned: Optional[bool] = None


@router.get("/memory")
def memory(
    q: str = "", kind: str = "", mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    book = mgr.executive.memory(mgr.active().id)
    items = book.search(q, limit=200) if q.strip() else book.list(kind or None)
    if q.strip() and kind:
        items = [m for m in items if m["kind"] == kind]
    return {"items": items, "workspace": mgr.active().id}


@router.post("/memory")
def remember(body: MemoryBody, mgr: WorkspaceManager = Depends(manager)) -> dict:
    try:
        return mgr.executive.memory(mgr.active().id).add(
            body.text, body.kind, source="manual", pinned=body.pinned
        )
    except MemoryRefused as exc:
        raise _bad(exc, 400) from exc
    except ValueError as exc:
        raise _bad(exc) from exc


@router.patch("/memory/{item_id}")
def change_memory(
    item_id: str, body: MemoryChange, mgr: WorkspaceManager = Depends(manager)
) -> dict:
    try:
        return mgr.executive.memory(mgr.active().id).update(
            item_id, **body.model_dump()
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such memory.") from exc
    except MemoryRefused as exc:
        raise _bad(exc, 400) from exc
    except ValueError as exc:
        raise _bad(exc) from exc


@router.delete("/memory/{item_id}")
def forget(item_id: str, mgr: WorkspaceManager = Depends(manager)) -> dict:
    try:
        mgr.executive.memory(mgr.active().id).delete(item_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such memory.") from exc
    return {"deleted": item_id}


@router.delete("/memory")
def forget_all(mgr: WorkspaceManager = Depends(manager)) -> dict:
    return {"deleted": mgr.executive.memory(mgr.active().id).clear()}


@router.get("/executive/decisions")
def decisions(mgr: WorkspaceManager = Depends(manager)) -> dict[str, Any]:
    """Decisions log: decisions the owner asked to remember, and approvals answered."""
    ws = mgr.active()
    out: list[dict] = []
    for m in mgr.executive.memory(ws.id).list("decision"):
        out.append(
            {
                "at": m["created_at"],
                "kind": "remembered",
                "title": m["text"],
                "detail": "",
                "source": "Memory",
            }
        )
    for a in mgr.runtime(ws.id).approvals.list(None):
        if a["status"] in ("pending", "postponed"):
            continue
        out.append(
            {
                "at": a.get("decided_at") or a["created_at"],
                "kind": a["status"],
                "title": a["title"],
                "detail": a.get("result") or a.get("details") or "",
                "source": "Approvals",
            }
        )
    out.sort(key=lambda d: -d["at"])
    return {"decisions": out[:200]}


# -- Google Calendar (read-only) -------------------------------------------------------


def _redirect(request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    # Google lets desktop clients use the PC's own address; keep it loopback.
    base = base.replace("://localhost", "://127.0.0.1")
    return base + CALLBACK_PATH


class CalendarConnect(_Body):
    client_id: str = Field(default="", max_length=200)
    client_secret: str = Field(default="", max_length=200)


@router.get("/executive/calendar")
def calendar_status(
    request: Request, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    cal = mgr.executive.calendar()
    out: dict[str, Any] = {
        "connected": cal.connected(),
        "has_client": cal.has_client(),
        "scope": SCOPE,
        "redirect_uri": _redirect(request),
        "personal_only": True,
        "events": [],
        "error": "",
    }
    if cal.connected() and mgr.active().private:
        events, note = mgr.executive.events(mgr.clock().date())
        out["events"] = events or []
        out["error"] = note
    return out


@router.post("/executive/calendar/connect")
def calendar_connect(
    body: CalendarConnect, request: Request, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, str]:
    if not mgr.active().private:
        raise HTTPException(status_code=409, detail="Connect it from Personal.")
    try:
        url = mgr.executive.calendar().start(
            body.client_id, body.client_secret, _redirect(request)
        )
    except CalendarError as exc:
        raise _bad(exc) from exc
    return {"url": url}


@router.get("/executive/calendar/callback", response_class=HTMLResponse)
def calendar_callback(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    mgr: WorkspaceManager = Depends(manager),
) -> HTMLResponse:
    if error:
        msg, ok = f"Google said: {error}. Nothing was connected.", False
    else:
        try:
            mgr.executive.calendar().finish(code, state, _redirect(request))
            msg, ok = (
                "Your calendar is connected (read-only). You can close this tab.",
                True,
            )
        except CalendarError as exc:
            msg, ok = str(exc), False
    color = "#76BCA4" if ok else "#E8A080"
    page = (
        "<!doctype html><meta charset=utf-8><title>ALFRED</title>"
        "<body style='background:#090D12;color:#DCE9EF;font-family:sans-serif;"
        "display:grid;place-items:center;height:100vh;margin:0'>"
        f"<p style='color:{color};font-size:18px'>{html.escape(msg)}</p>"
    )
    return HTMLResponse(page, status_code=200 if ok else 400)


@router.post("/executive/calendar/disconnect")
def calendar_disconnect(mgr: WorkspaceManager = Depends(manager)) -> dict[str, bool]:
    if not mgr.active().private:
        raise HTTPException(status_code=409, detail="Manage it from Personal.")
    mgr.executive.calendar().disconnect()
    return {"connected": False}


# -- AI costs and budgets ------------------------------------------------------


class CostSettings(_Body):
    enabled: Optional[bool] = None
    quick: Optional[str] = Field(default=None, max_length=80)
    chat: Optional[str] = Field(default=None, max_length=80)
    deep: Optional[str] = Field(default=None, max_length=80)
    fallback: Optional[str] = Field(default=None, max_length=120)
    daily_usd: Optional[float] = None
    monthly_usd: Optional[float] = None
    warn_pct: Optional[int] = None


def _local_models(request: Request) -> list[str]:
    """Models the PC can run itself (for the over-budget fallback)."""
    engine = getattr(request.app.state, "engine", None)
    try:
        models = list(engine.list_models()) if engine is not None else []
    except Exception:  # noqa: BLE001
        models = []
    return sorted({str(m) for m in models if not str(m).startswith(_CLOUD_PREFIXES)})


_CLOUD_PREFIXES = (
    "claude-",
    "gpt-",
    "o1",
    "o3",
    "o4",
    "gemini-",
    "grok",
    "openrouter/",
    "MiniMax",
)


@router.get("/costs")
def costs(request: Request, mgr: WorkspaceManager = Depends(manager)) -> dict:
    return {**mgr.router.report(), "local_models": _local_models(request)}


@router.put("/costs/settings")
def set_costs(
    body: CostSettings, request: Request, mgr: WorkspaceManager = Depends(manager)
) -> dict:
    try:
        mgr.router.set_settings(**body.model_dump())
    except (TypeError, ValueError) as exc:
        raise _bad(exc) from exc
    return {**mgr.router.report(), "local_models": _local_models(request)}


@router.post("/costs/allow-today")
def allow_today(mgr: WorkspaceManager = Depends(manager)) -> dict:
    return mgr.router.allow_today()
