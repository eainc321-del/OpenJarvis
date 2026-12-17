"""HTTP routes for Health (under ``/v1/personal/health``). Personal workspace only."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.health.service import HealthError, HealthService
from openjarvis.modules.health.sources import SourceError
from openjarvis.modules.runtime import ModuleRuntime, get_manager
from openjarvis.modules.workspaces import PERSONAL

router = APIRouter(tags=["personal"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def personal(request: Request) -> ModuleRuntime:
    mgr = get_manager(request.app)
    if mgr.active().id != PERSONAL:
        raise HTTPException(
            status_code=409,
            detail="Health is private: open it in your Personal workspace.",
        )
    return mgr.runtime(PERSONAL)


def health(rt: ModuleRuntime = Depends(personal)) -> HealthService:
    if rt.health is None or not rt.on("health"):
        raise HTTPException(
            status_code=409, detail="Switch the Health module on first (Modules)."
        )
    return rt.health


def _call(fn):
    try:
        return fn()
    except (HealthError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SourceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _local_models(request: Request) -> list[str]:
    from openjarvis.modules.executive.routes import _local_models as models

    return models(request)


def _status(request: Request, rt: ModuleRuntime) -> dict:
    h = rt.health
    s = h.status()
    mgr = get_manager(request.app)
    s["enabled"] = rt.on("health")
    model = s["settings"]["local_model"] or mgr.router.settings()["fallback"]
    s["health_model"] = model
    s["local_models"] = _local_models(request)
    return s


# -- connecting -------------------------------------------------------------------


@router.get("/health/status")
def status(request: Request, rt: ModuleRuntime = Depends(personal)) -> dict[str, Any]:
    if rt.health is None:
        raise HTTPException(status_code=404, detail="No health module here.")
    return _status(request, rt)


class LibreBody(_Body):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)
    region: str = Field(default="", max_length=8)


@router.post("/health/connect/librelinkup")
def connect_libre(
    body: LibreBody, request: Request, h: HealthService = Depends(health)
) -> dict:
    _call(lambda: h.connect_libre(body.email, body.password, body.region))
    return _status(request, get_manager(request.app).runtime(PERSONAL))


class NightscoutBody(_Body):
    url: str = Field(max_length=300)
    token: str = Field(default="", max_length=200)


@router.post("/health/connect/nightscout")
def connect_nightscout(
    body: NightscoutBody, request: Request, h: HealthService = Depends(health)
) -> dict:
    _call(lambda: h.connect_nightscout(body.url, body.token))
    return _status(request, get_manager(request.app).runtime(PERSONAL))


@router.post("/health/disconnect")
def disconnect(request: Request, h: HealthService = Depends(health)) -> dict:
    h.disconnect()
    return _status(request, get_manager(request.app).runtime(PERSONAL))


class EraseBody(_Body):
    confirm: str


@router.post("/health/erase")
def erase(
    body: EraseBody, request: Request, h: HealthService = Depends(health)
) -> dict:
    if body.confirm != "ERASE":
        raise HTTPException(status_code=422, detail="Type ERASE to confirm.")
    h.erase()
    return _status(request, get_manager(request.app).runtime(PERSONAL))


class ImportBody(_Body):
    text: str = Field(max_length=40_000_000)
    order: str = Field(default="", pattern="^(|ymd|mdy|dmy)$")


@router.post("/health/import")
def import_csv(body: ImportBody, h: HealthService = Depends(health)) -> dict:
    return _call(lambda: h.import_csv(body.text, body.order))


class SettingsBody(_Body):
    range_low: Optional[float] = None
    range_high: Optional[float] = None
    alert_low: Optional[float] = None
    alert_high: Optional[float] = None
    alert_fall: Optional[bool] = None
    alert_stale: Optional[int] = None
    ai: Optional[str] = None
    local_model: Optional[str] = Field(default=None, max_length=80)
    tir_goal: Optional[int] = None
    sessions_goal: Optional[int] = None
    weight_goal: Optional[float] = None
    region: Optional[str] = Field(default=None, max_length=8)


@router.put("/health/settings")
def settings(
    body: SettingsBody, request: Request, h: HealthService = Depends(health)
) -> dict:
    _call(lambda: h.set_settings(**body.model_dump()))
    return _status(request, get_manager(request.app).runtime(PERSONAL))


# -- readings and figures ------------------------------------------------------------


@router.get("/health/now")
def now(h: HealthService = Depends(health)) -> dict:
    h.sync()
    return h.current()


@router.post("/health/sync")
def sync(h: HealthService = Depends(health)) -> dict:
    out = h.sync(force=True)
    return {**out, "now": h.current()}


@router.get("/health/summary")
def summary(period: str = "14d", h: HealthService = Depends(health)) -> dict:
    return _call(lambda: h.summary(period))


@router.get("/health/graph")
def graph(view: str = "day", day: str = "", h: HealthService = Depends(health)) -> dict:
    return _call(lambda: h.graph(view, day))


@router.get("/health/patterns")
def patterns(days: int = 14, h: HealthService = Depends(health)) -> dict:
    return _call(lambda: h.patterns(days))


@router.get("/health/training")
def training(days: int = 7, h: HealthService = Depends(health)) -> dict:
    return _call(lambda: h.training(days))


@router.get("/health/report/{kind}")
def report(kind: str, h: HealthService = Depends(health)) -> dict:
    return _call(lambda: h.report(kind))


@router.get("/health/briefing")
def briefing(h: HealthService = Depends(health)) -> dict:
    h.sync()
    return {"text": h.briefing("morning") or h.say_now()}


# -- the log ---------------------------------------------------------------------------


@router.get("/health/logs")
def logs(days: int = 7, kind: str = "", h: HealthService = Depends(health)) -> dict:
    return {"logs": _call(lambda: h.logs(days, kind))}


class LogBody(_Body):
    kind: str
    when: Optional[str] = Field(default=None, max_length=40)
    text: Optional[str] = Field(default=None, max_length=400)
    carbs: Optional[float] = None
    units: Optional[float] = None
    insulin: Optional[str] = Field(default=None, max_length=10)
    activity: Optional[str] = Field(default=None, max_length=40)
    minutes: Optional[int] = None
    intensity: Optional[str] = Field(default=None, max_length=10)
    hours: Optional[float] = None
    quality: Optional[int] = None
    kg: Optional[float] = None


@router.post("/health/logs")
def add_log(body: LogBody, h: HealthService = Depends(health)) -> dict:
    data = body.model_dump()
    kind, when = data.pop("kind"), data.pop("when")
    return _call(lambda: h.add_log(kind, when, **data))


@router.delete("/health/logs/{log_id}")
def delete_log(log_id: str, h: HealthService = Depends(health)) -> dict:
    if not h.delete_log(log_id):
        raise HTTPException(status_code=404, detail="No such entry.")
    return {"deleted": True}
