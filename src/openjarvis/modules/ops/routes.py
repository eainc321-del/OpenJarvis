"""HTTP routes for Operations (under ``/v1/personal/ops``), for the active workspace."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.ops.client import OpsError
from openjarvis.modules.ops.service import OpsService
from openjarvis.modules.runtime import ModuleRuntime, get_manager

router = APIRouter(tags=["personal"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def rt_dep(request: Request) -> ModuleRuntime:
    return get_manager(request.app).runtime()


def _resync(request: Request) -> None:
    get_manager(request.app).sync_agent(getattr(request.app.state, "agent", None))


def ops(rt: ModuleRuntime = Depends(rt_dep)) -> OpsService:
    if rt.ops is None:
        raise HTTPException(409, "Operations is for business workspaces.")
    if not rt.on("ops"):
        raise HTTPException(409, "Switch the Operations module on first (Modules).")
    return rt.ops


def _call(fn):
    try:
        return fn()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OpsError as exc:
        # 401 from the business system: the owner's key, not ALFRED's login.
        code = 422 if exc.status in (0, 401, 403, 404) else 502
        raise HTTPException(code, str(exc)) from exc


def _status(rt: ModuleRuntime) -> dict:
    if rt.ops is None:
        return {"enabled": False, "available": False, "connected": False}
    return {**rt.ops.status(), "enabled": rt.on("ops"), "available": True}


@router.get("/ops/status")
def status(rt: ModuleRuntime = Depends(rt_dep)) -> dict[str, Any]:
    return _status(rt)


class ConnectBody(_Body):
    base_url: str = Field(max_length=300)
    token: str = Field(max_length=400)
    name: str = Field(default="", max_length=60)


@router.post("/ops/connect")
def connect(
    body: ConnectBody,
    request: Request,
    rt: ModuleRuntime = Depends(rt_dep),
    o: OpsService = Depends(ops),
) -> dict:
    _call(lambda: o.connect(body.base_url, body.token, body.name))
    _resync(request)
    return _status(rt)


@router.post("/ops/disconnect")
def disconnect(
    request: Request,
    rt: ModuleRuntime = Depends(rt_dep),
    o: OpsService = Depends(ops),
) -> dict:
    o.disconnect()
    _resync(request)
    return _status(rt)


class SettingsBody(_Body):
    name: Optional[str] = Field(default=None, max_length=60)
    owed_days: Optional[int] = Field(default=None, ge=1, le=120)
    inquiry_hours: Optional[float] = Field(default=None, ge=0.25, le=72)
    confirm_after: Optional[str] = Field(default=None, max_length=5)
    big_owed: Optional[int] = Field(default=None, ge=0, le=10_000_000)


@router.put("/ops/settings")
def settings(
    body: SettingsBody,
    rt: ModuleRuntime = Depends(rt_dep),
    o: OpsService = Depends(ops),
) -> dict:
    _call(lambda: o.set_settings(**body.model_dump()))
    return _status(rt)


@router.get("/ops/overview")
def overview(fresh: bool = False, o: OpsService = Depends(ops)) -> dict:
    return _call(lambda: o.overview(force=fresh))


@router.get("/ops/orders")
def orders(status: str = "", since: str = "", o: OpsService = Depends(ops)) -> dict:
    return _call(lambda: o.get("orders", status=status[:30], since=since[:10]))


@router.get("/ops/dispatch")
def dispatch(date: str = "", o: OpsService = Depends(ops)) -> dict:
    return _call(lambda: o.get("dispatch", date=date[:10]))
