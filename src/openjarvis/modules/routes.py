"""HTTP routes for modules, the store and the approvals inbox.

Mounted inside the personal router, so everything lives under
``/v1/personal/...`` with the owner's other private settings.
"""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.approvals import ApprovalError
from openjarvis.modules.markets.sources import MarketDataError
from openjarvis.modules.registry import module_info
from openjarvis.modules.runtime import ModuleRuntime, get_runtime
from openjarvis.modules.store.shopify import SCOPES, ShopifyError

router = APIRouter(tags=["personal"])


def runtime(request: Request) -> ModuleRuntime:
    return get_runtime(request.app)


def _resync(request: Request, rt: ModuleRuntime) -> None:
    rt.sync_agent(getattr(request.app.state, "agent", None))


def _shop_call(fn):
    """Run a shop query; turn Shopify trouble into a readable 502."""
    try:
        return fn()
    except ShopifyError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - network and the like
        raise HTTPException(
            status_code=502, detail=f"Could not reach Shopify: {exc}"
        ) from exc


# -- modules -------------------------------------------------------------------


@router.get("/modules")
def list_modules(rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    items = rt.modules.listing()
    for m in items:
        if m["id"] == "store":
            m["connected"] = rt.store.connected()
    return {"modules": items}


class ToggleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.put("/modules/{module_id}")
def toggle_module(
    module_id: str,
    body: ToggleBody,
    request: Request,
    rt: ModuleRuntime = Depends(runtime),
) -> dict[str, Any]:
    info = module_info(module_id)
    if info is None:
        raise HTTPException(status_code=404, detail="No such module.")
    if body.enabled and not info.available:
        raise HTTPException(status_code=409, detail=f"{info.name} is coming soon.")
    rt.modules.update(module_id, enabled=body.enabled)
    _resync(request, rt)
    return list_modules(rt)


# -- store: connection ---------------------------------------------------------


@router.get("/store/status")
def store_status(rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    s = rt.store.settings()
    creds = rt.store.credentials()
    return {
        "enabled": rt.modules.enabled("store"),
        "connected": creds.complete,
        "method": "token" if creds.access_token else ("app" if creds.client_id else ""),
        "shop": s["shop"],
        "shop_name": s["shop_name"],
        "currency": s["currency"],
        "timezone": s["timezone"],
        "low_stock_threshold": s["low_stock_threshold"],
        "scopes": SCOPES,
    }


class ConnectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shop: str = Field(min_length=1, max_length=200)
    client_id: str = Field(default="", max_length=200)
    client_secret: str = Field(default="", max_length=300)
    access_token: str = Field(default="", max_length=300)


@router.post("/store/connect")
def store_connect(
    body: ConnectBody, request: Request, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    _shop_call(
        lambda: rt.store.connect(
            body.shop,
            access_token=body.access_token,
            client_id=body.client_id,
            client_secret=body.client_secret,
        )
    )
    _resync(request, rt)
    return store_status(rt)


@router.post("/store/disconnect")
def store_disconnect(
    request: Request, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    rt.store.disconnect()
    _resync(request, rt)
    return store_status(rt)


class StoreSettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    low_stock_threshold: int = Field(ge=0, le=10000)


@router.put("/store/settings")
def store_settings(
    body: StoreSettingsBody, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    rt.modules.update("store", low_stock_threshold=body.low_stock_threshold)
    rt.store.forget()
    return store_status(rt)


# -- store: figures ------------------------------------------------------------


def _need_store(rt: ModuleRuntime) -> None:
    if not rt.store.connected():
        raise HTTPException(status_code=409, detail="The store is not connected.")


@router.get("/store/overview")
def store_overview(
    period: str = "week", rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    _need_store(rt)
    if period not in ("today", "yesterday", "week", "month"):
        raise HTTPException(status_code=422, detail="Unknown period.")

    def build() -> dict[str, Any]:
        data = rt.store.overview()
        if period not in ("today", "week"):
            data["selected"] = rt.store.sales(period)
        else:
            data["selected"] = data[period]
        return data

    return _shop_call(build)


@router.get("/store/products")
def store_products(
    search: str = "", rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    _need_store(rt)
    items = _shop_call(
        lambda: rt.store.find_products(search) if search else rt.store.products()
    )
    return {"products": items}


@router.post("/store/refresh")
def store_refresh(rt: ModuleRuntime = Depends(runtime)) -> dict[str, bool]:
    rt.store.forget()
    return {"ok": True}


# -- approvals -----------------------------------------------------------------


@router.get("/approvals")
def list_approvals(
    status: Optional[str] = None, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    return {
        "items": rt.approvals.list(status),
        "pending": rt.approvals.pending_count(),
    }


@router.post("/approvals/{item_id}/approve")
def approve(item_id: str, rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    try:
        return rt.approvals.approve(item_id)
    except ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/approvals/{item_id}/reject")
def reject(item_id: str, rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    try:
        return rt.approvals.reject(item_id)
    except ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# -- markets ---------------------------------------------------------------------


def _market_call(fn):
    """Run a market-data call; turn source trouble into a readable 502."""
    try:
        return fn()
    except MarketDataError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/markets/status")
def markets_status(rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    m = rt.markets
    return {
        "enabled": rt.markets_active(),
        "has_stock_key": m.has_stock_key(),
        "move_alert": m.move_alert(),
    }


class MarketKeyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(default="", max_length=200)


@router.put("/markets/key")
def markets_key(
    body: MarketKeyBody, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    _market_call(lambda: rt.markets.set_stock_key(body.key))
    return markets_status(rt)


@router.get("/markets/watchlist")
def markets_watchlist(rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    return {
        "items": _market_call(rt.markets.quotes),
        "rules": rt.markets.rules(),
    }


class WatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(min_length=1, max_length=60)
    kind: str = Field(default="", max_length=10)


@router.post("/markets/watchlist")
def markets_add(body: WatchBody, rt: ModuleRuntime = Depends(runtime)) -> dict:
    entry = _market_call(lambda: rt.markets.add(body.symbol, body.kind))
    return {"added": entry, **markets_watchlist(rt)}


@router.delete("/markets/watchlist/{symbol}")
def markets_remove(symbol: str, rt: ModuleRuntime = Depends(runtime)) -> dict:
    if rt.markets.remove(symbol) is None:
        raise HTTPException(status_code=404, detail="Not on the watchlist.")
    return markets_watchlist(rt)


@router.get("/markets/research/{symbol}")
def markets_research(symbol: str, rt: ModuleRuntime = Depends(runtime)) -> dict:
    return _market_call(lambda: rt.markets.research(symbol))


class RuleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(min_length=1, max_length=60)
    direction: str
    price: float = Field(gt=0)


@router.post("/markets/rules")
def markets_add_rule(body: RuleBody, rt: ModuleRuntime = Depends(runtime)) -> dict:
    _market_call(
        lambda: rt.markets.add_rule(body.symbol, body.direction.lower(), body.price)
    )
    return {"rules": rt.markets.rules()}


@router.delete("/markets/rules/{rule_id}")
def markets_remove_rule(rule_id: str, rt: ModuleRuntime = Depends(runtime)) -> dict:
    if not rt.markets.remove_rule(rule_id):
        raise HTTPException(status_code=404, detail="No such alert.")
    return {"rules": rt.markets.rules()}


class MarketSettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    move_alert: float = Field(ge=0, le=50)


@router.put("/markets/settings")
def markets_settings(
    body: MarketSettingsBody, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    rt.markets.set_move_alert(body.move_alert)
    return markets_status(rt)


# -- briefing and alerts ---------------------------------------------------------


@router.get("/briefing")
def briefing(rt: ModuleRuntime = Depends(runtime)) -> dict[str, str]:
    """A few sentences for after the greeting. Empty when nothing is on."""
    return {"text": rt.briefing()}


class BriefingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # "HH:MM" on this computer's clock; empty turns the daily pop-up off.
    time: str = Field(default="", max_length=5)


@router.get("/briefing/schedule")
def briefing_schedule(rt: ModuleRuntime = Depends(runtime)) -> dict[str, str]:
    return {"time": rt.briefing_time()}


@router.put("/briefing/schedule")
def set_briefing_schedule(
    body: BriefingBody, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, str]:
    try:
        return {"time": rt.set_briefing_time(body.time)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/alerts")
def alerts(
    only_new: bool = False, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    return {"alerts": rt.alerts(only_new=only_new)}
