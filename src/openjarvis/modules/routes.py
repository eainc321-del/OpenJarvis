"""HTTP routes for modules, the store and the approvals inbox.

Mounted inside the personal router, so everything lives under
``/v1/personal/...`` with the owner's other private settings.
"""

from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.approvals import ApprovalError
from openjarvis.modules.markets.sources import MarketDataError
from openjarvis.modules.registry import module_info
from openjarvis.modules.runtime import ModuleRuntime, get_manager, get_runtime
from openjarvis.modules.store import insights
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.store.shopify import SCOPES, ShopifyError, normalise_shop
from openjarvis.modules.workspaces import WorkspaceManager

MAX_STORES = 5

router = APIRouter(tags=["personal"])


def runtime(request: Request) -> ModuleRuntime:
    return get_runtime(request.app)


def manager(request: Request) -> WorkspaceManager:
    return get_manager(request.app)


def _resync(request: Request, rt: ModuleRuntime) -> None:
    get_manager(request.app).sync_agent(getattr(request.app.state, "agent", None))


def _shop_call(fn):
    """Run a shop query; turn Shopify trouble into a readable 502."""
    try:
        return fn()
    except HTTPException:
        raise
    except ShopifyError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - network and the like
        raise HTTPException(
            status_code=502, detail=f"Could not reach Shopify: {exc}"
        ) from exc


# -- modules -----------------------------------------------------------------


@router.get("/modules")
def list_modules(rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    """The modules that fit the active workspace."""
    items = rt.modules.listing(rt.kind)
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
    if not info.fits(rt.kind):
        where = (
            "Personal workspace" if info.scope == "personal" else "business workspace"
        )
        raise HTTPException(
            status_code=409, detail=f"{info.name} belongs in a {where}."
        )
    rt.modules.update(module_id, enabled=body.enabled)
    _resync(request, rt)
    return list_modules(rt)


# -- store: connection -------------------------------------------------------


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


# -- store: figures ----------------------------------------------------------


def _need_store(rt: ModuleRuntime, store: str = "") -> StoreService:
    try:
        svc = rt.store_by_key(store)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such store.") from None
    if not svc.connected():
        raise HTTPException(status_code=409, detail="The store is not connected.")
    return svc


@router.get("/store/overview")
def store_overview(
    period: str = "week", store: str = "", rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    svc = _need_store(rt, store)
    if period not in ("today", "yesterday", "week", "month"):
        raise HTTPException(status_code=422, detail="Unknown period.")

    def build() -> dict[str, Any]:
        data = svc.overview()
        if period not in ("today", "week"):
            data["selected"] = svc.sales(period)
        else:
            data["selected"] = data[period]
        return data

    return _shop_call(build)


@router.get("/store/products")
def store_products(
    search: str = "", store: str = "", rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    svc = _need_store(rt, store)
    items = _shop_call(lambda: svc.find_products(search) if search else svc.products())
    return {"products": items}


@router.post("/store/refresh")
def store_refresh(rt: ModuleRuntime = Depends(runtime)) -> dict[str, bool]:
    for svc in rt.stores():
        svc.forget()
    return {"ok": True}


# -- more stores, profit, opportunities (Phase D) -----------------------------


def _store_row(svc: StoreService) -> dict[str, Any]:
    s = svc.settings()
    return {
        "key": s["key"],
        "shop": s["shop"],
        "shop_name": s["shop_name"],
        "currency": s["currency"],
        "connected": svc.connected(),
    }


@router.get("/store/stores")
def store_list(rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    return {"stores": [_store_row(s) for s in rt.stores()], "max": MAX_STORES}


@router.post("/store/stores")
def store_add(
    body: ConnectBody, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    if not rt.on("store"):
        raise HTTPException(409, "Switch the Store module on first (Modules).")
    if not rt.store.connected():
        raise HTTPException(409, "Connect your first store on the Store page.")
    stores = rt.stores()
    if len(stores) >= MAX_STORES:
        raise HTTPException(422, f"Up to {MAX_STORES} stores per workspace.")
    shop = normalise_shop(body.shop)
    if any(s.settings()["shop"] == shop for s in stores if s.connected()):
        raise HTTPException(422, "That store is already connected here.")
    key = uuid.uuid4().hex[:6]
    svc = StoreService(rt.modules, rt.secrets, rt.store.client_factory, key=key)
    try:
        svc.connect(body.shop, body.access_token, body.client_id, body.client_secret)
    except ShopifyError as exc:
        _forget_store(rt, key)
        raise HTTPException(422, str(exc)) from exc
    return store_list(rt)


def _forget_store(rt: ModuleRuntime, key: str) -> None:
    stores = dict(rt.modules.get("store").get("stores") or {})
    stores.pop(key, None)
    rt.modules.update("store", stores=stores)


@router.delete("/store/stores/{key}")
def store_remove(key: str, rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    if not key:
        raise HTTPException(422, "Disconnect your first store on the Store page.")
    try:
        svc = rt.store_by_key(key)
    except KeyError:
        raise HTTPException(404, "No such store.") from None
    svc.disconnect()
    _forget_store(rt, key)
    entries = [e for e in insights.ad_entries(rt.modules) if e.get("store") != key]
    rt.modules.update("store", ad_spend=entries)
    return store_list(rt)


def _insight(fn):
    def run():
        try:
            return fn()
        except insights.InsightError as exc:
            raise HTTPException(422, str(exc)) from exc

    return _shop_call(run)


@router.get("/store/profit")
def store_profit(
    period: str = "week", store: str = "", rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    svc = _need_store(rt, store)
    return _insight(lambda: insights.profit(svc, rt.modules, period))


@router.get("/store/compare")
def store_compare(
    period: str = "week", rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    stores = rt.connected_stores()
    if not stores:
        raise HTTPException(409, "No store is connected.")
    return _insight(lambda: insights.compare(stores, rt.modules, period))


@router.get("/store/opportunities")
def store_opportunities(
    store: str = "", rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    svc = _need_store(rt, store)
    return _insight(lambda: insights.opportunities(svc))


@router.get("/store/payouts")
def store_payouts(store: str = "", rt: ModuleRuntime = Depends(runtime)) -> dict:
    svc = _need_store(rt, store)
    return insights.payouts(svc)


@router.get("/store/ad-spend")
def ad_spend_list(rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    names = {
        s.key: s.settings()["shop_name"] or s.settings()["shop"] for s in rt.stores()
    }
    items = sorted(
        insights.ad_entries(rt.modules), key=lambda e: e["start"], reverse=True
    )
    return {
        "entries": [
            {**e, "store_name": names.get(e.get("store", ""), "")} for e in items
        ],
        "platforms": list(insights.PLATFORMS),
    }


class AdSpendBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store: str = Field(default="", max_length=20)
    platform: str = Field(max_length=20)
    start: str = Field(max_length=10)
    end: str = Field(default="", max_length=10)
    amount: float = Field(ge=0, le=10_000_000)


@router.post("/store/ad-spend")
def ad_spend_add(body: AdSpendBody, rt: ModuleRuntime = Depends(runtime)) -> dict:
    try:
        rt.store_by_key(body.store)
    except KeyError:
        raise HTTPException(404, "No such store.") from None
    _insight(
        lambda: insights.add_ad_spend(
            rt.modules, body.store, body.platform, body.start, body.end, body.amount
        )
    )
    for svc in rt.stores():
        svc.forget()
    return ad_spend_list(rt)


@router.delete("/store/ad-spend/{entry_id}")
def ad_spend_delete(entry_id: str, rt: ModuleRuntime = Depends(runtime)) -> dict:
    if not insights.delete_ad_spend(rt.modules, entry_id):
        raise HTTPException(404, "No such entry.")
    return ad_spend_list(rt)


# -- approvals (every workspace's, in one place) -----------------------------


@router.get("/approvals")
def list_approvals(
    status: Optional[str] = None, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    return {"items": mgr.approvals(status), "pending": mgr.pending_count()}


def _decide(mgr: WorkspaceManager, item_id: str, fn):
    try:
        return fn(mgr.queue_for(item_id))
    except ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/approvals/{item_id}/approve")
def approve(item_id: str, mgr: WorkspaceManager = Depends(manager)) -> dict:
    return _decide(mgr, item_id, lambda q: q.approve(item_id))


@router.post("/approvals/{item_id}/reject")
def reject(item_id: str, mgr: WorkspaceManager = Depends(manager)) -> dict:
    return _decide(mgr, item_id, lambda q: q.reject(item_id))


class ModifyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, Any] = Field(max_length=10)


@router.post("/approvals/{item_id}/modify")
def modify(
    item_id: str, body: ModifyBody, mgr: WorkspaceManager = Depends(manager)
) -> dict:
    return _decide(mgr, item_id, lambda q: q.modify(item_id, body.changes))


class PostponeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Unix time (seconds) when it should come back to the inbox.
    until: float


@router.post("/approvals/{item_id}/postpone")
def postpone(
    item_id: str, body: PostponeBody, mgr: WorkspaceManager = Depends(manager)
) -> dict:
    return _decide(mgr, item_id, lambda q: q.postpone(item_id, body.until))


# -- workspaces --------------------------------------------------------------


@router.get("/workspaces")
def list_workspaces(mgr: WorkspaceManager = Depends(manager)) -> dict[str, Any]:
    return {
        "workspaces": [mgr.describe(w) for w in mgr.list()],
        "active": mgr.active().id,
    }


class NewWorkspaceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=40)
    template: str = Field(default="", max_length=20)


@router.get("/workspace-templates")
def workspace_templates() -> dict[str, Any]:
    from openjarvis.modules.templates import TEMPLATES

    return {"templates": [t.record() for t in TEMPLATES]}


@router.post("/workspaces")
def create_workspace(
    body: NewWorkspaceBody, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    try:
        ws = mgr.create(body.name, template=body.template)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"created": mgr.describe(ws), **list_workspaces(mgr)}


class RenameBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=40)


@router.put("/workspaces/{ws_id}")
def rename_workspace(
    ws_id: str, body: RenameBody, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    try:
        mgr.rename(ws_id, body.name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such workspace.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return list_workspaces(mgr)


@router.delete("/workspaces/{ws_id}")
def delete_workspace(
    ws_id: str, request: Request, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    try:
        mgr.delete(ws_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such workspace.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    mgr.sync_agent(getattr(request.app.state, "agent", None))
    return list_workspaces(mgr)


class ActiveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str


@router.put("/workspaces-active")
def set_active_workspace(
    body: ActiveBody, request: Request, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    try:
        mgr.set_active(body.id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such workspace.") from exc
    mgr.sync_agent(getattr(request.app.state, "agent", None))
    return list_workspaces(mgr)


# -- notifications -----------------------------------------------------------


@router.get("/notifications")
def list_notifications(
    limit: int = 100, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    n = mgr.notifications
    seen = mgr.visible_ids()
    if seen is not None:
        # Hosted: only the asker's workspaces (install-wide ones are the owner's).
        mine = [i for i in n.list(limit=300) if i.get("workspace") in seen][
            : max(1, min(limit, 300))
        ]
        return {
            "items": mine,
            "unread": sum(1 for i in mine if not i.get("read")),
            "quiet_now": n.in_quiet_hours(),
        }
    return {
        "items": n.list(limit=max(1, min(limit, 300))),
        "unread": n.unread(),
        "quiet_now": n.in_quiet_hours(),
    }


class ReadBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: Optional[list[str]] = None  # None: all


@router.post("/notifications/read")
def read_notifications(
    body: ReadBody, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    seen = mgr.visible_ids()
    if seen is not None:
        ids = [
            i["id"]
            for i in mgr.notifications.list(limit=300)
            if i.get("workspace") in seen and (body.ids is None or i["id"] in body.ids)
        ]
        mgr.notifications.mark_read(ids)
        return list_notifications(mgr=mgr)
    mgr.notifications.mark_read(body.ids)
    return {"unread": mgr.notifications.unread()}


@router.get("/notifications/settings")
def notification_settings(mgr: WorkspaceManager = Depends(manager)) -> dict:
    return mgr.notifications.settings()


class QuietBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    start: str = Field(max_length=5)
    end: str = Field(max_length=5)


class NotifySettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quiet: Optional[QuietBody] = None
    daily_cap: Optional[int] = None
    categories: Optional[dict[str, str]] = None


@router.put("/notifications/settings")
def update_notification_settings(
    body: NotifySettingsBody, mgr: WorkspaceManager = Depends(manager)
) -> dict:
    try:
        return mgr.notifications.update_settings(
            quiet=body.quiet.model_dump() if body.quiet else None,
            daily_cap=body.daily_cap,
            categories=body.categories,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# -- markets -----------------------------------------------------------------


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
        "has_history_key": m.has_history_key(),
        "move_alert": m.move_alert(),
        "news_alert": m.news_alert(),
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


@router.delete("/markets/watchlist/{symbol:path}")
def markets_remove(symbol: str, rt: ModuleRuntime = Depends(runtime)) -> dict:
    if rt.markets.remove(symbol) is None:
        raise HTTPException(status_code=404, detail="Not on the watchlist.")
    return markets_watchlist(rt)


@router.get("/markets/research/{symbol:path}")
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
    move_alert: Optional[float] = Field(default=None, ge=0, le=50)
    news_alert: Optional[str] = Field(default=None, max_length=12)


@router.put("/markets/settings")
def markets_settings(
    body: MarketSettingsBody, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    if body.move_alert is not None:
        rt.markets.set_move_alert(body.move_alert)
    if body.news_alert is not None:
        try:
            rt.markets.set_news_alert(body.news_alert)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return markets_status(rt)


@router.put("/markets/history-key")
def markets_history_key(
    body: MarketKeyBody, rt: ModuleRuntime = Depends(runtime)
) -> dict[str, Any]:
    _market_call(lambda: rt.markets.set_history_key(body.key))
    return markets_status(rt)


@router.get("/markets/research-settings")
def markets_research_settings(rt: ModuleRuntime = Depends(runtime)) -> dict:
    return rt.markets.research_settings()


class ResearchSettingsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sec_contact: Optional[str] = Field(default=None, max_length=120)
    screening: Optional[dict[str, Any]] = None


@router.put("/markets/research-settings")
def markets_set_research_settings(
    body: ResearchSettingsBody, rt: ModuleRuntime = Depends(runtime)
) -> dict:
    return _market_call(
        lambda: rt.markets.set_research_settings(**body.model_dump(exclude_none=True))
    )


def _markets_on(rt: ModuleRuntime) -> None:
    if not rt.markets_active():
        raise HTTPException(409, "Switch the Markets module on first (Modules).")


@router.get("/markets/technicals")
def markets_technicals(
    symbol: str, days: int = 400, rt: ModuleRuntime = Depends(runtime)
) -> dict:
    _markets_on(rt)
    return _market_call(lambda: rt.markets.technicals(symbol, days))


@router.get("/markets/fundamentals")
def markets_fundamentals(symbol: str, rt: ModuleRuntime = Depends(runtime)) -> dict:
    _markets_on(rt)
    return _market_call(lambda: rt.markets.fundamentals(symbol))


@router.get("/markets/screen")
def markets_screen(symbol: str, rt: ModuleRuntime = Depends(runtime)) -> dict:
    _markets_on(rt)
    return _market_call(lambda: rt.markets.screen(symbol))


@router.post("/markets/report")
def markets_report(
    symbol: str, fresh: bool = False, rt: ModuleRuntime = Depends(runtime)
) -> dict:
    _markets_on(rt)
    if fresh:
        rt.markets.forget()
    return _market_call(lambda: rt.markets.report(symbol))


@router.get("/markets/portfolio")
def markets_portfolio(rt: ModuleRuntime = Depends(runtime)) -> dict:
    _markets_on(rt)
    return _market_call(rt.markets.portfolio)


class HoldingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(min_length=1, max_length=60)
    quantity: float = Field(gt=0)
    cost: Optional[float] = Field(default=None, ge=0)
    kind: str = Field(default="", max_length=10)


@router.post("/markets/holdings")
def markets_add_holding(
    body: HoldingBody, rt: ModuleRuntime = Depends(runtime)
) -> dict:
    _markets_on(rt)
    _market_call(
        lambda: rt.markets.add_holding(body.symbol, body.quantity, body.cost, body.kind)
    )
    return markets_portfolio(rt)


class HoldingsImportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv: str = Field(min_length=1, max_length=200_000)


@router.post("/markets/holdings/import")
def markets_import_holdings(
    body: HoldingsImportBody, rt: ModuleRuntime = Depends(runtime)
) -> dict:
    _markets_on(rt)
    result = _market_call(lambda: rt.markets.import_holdings(body.csv))
    return {
        "problems": result["problems"],
        "added": len(result["added"]),
        **markets_portfolio(rt),
    }


@router.delete("/markets/holdings/{holding_id}")
def markets_remove_holding(
    holding_id: str, rt: ModuleRuntime = Depends(runtime)
) -> dict:
    _markets_on(rt)
    if not rt.markets.remove_holding(holding_id):
        raise HTTPException(status_code=404, detail="No such holding.")
    return markets_portfolio(rt)


# -- briefing and alerts (every workspace) -----------------------------------


@router.get("/briefing")
def briefing(mgr: WorkspaceManager = Depends(manager)) -> dict[str, str]:
    """A few sentences for after the greeting. Empty when nothing is on."""
    return {"text": mgr.briefing()}


class BriefingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # "HH:MM" on this computer's clock; empty turns the daily pop-up off.
    time: str = Field(default="", max_length=5)


@router.get("/briefing/schedule")
def briefing_schedule(mgr: WorkspaceManager = Depends(manager)) -> dict[str, str]:
    return {"time": mgr.briefing_time()}


@router.put("/briefing/schedule")
def set_briefing_schedule(
    body: BriefingBody, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, str]:
    try:
        return {"time": mgr.set_briefing_time(body.time)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/alerts")
def alerts(
    only_new: bool = False,
    visible: bool = True,
    mgr: WorkspaceManager = Depends(manager),
) -> dict[str, Any]:
    """With only_new: the pop-ups due now (after quiet hours and limits).

    While the background monitor runs, it does the checking and this only
    hands the open window what it found since the last ask.
    """
    if only_new and mgr.visible_ids() is not None:
        return {"alerts": []}  # hosted: pop-ups are for the owner's own PC
    if only_new and mgr.monitor.running():
        return {"alerts": mgr.monitor.drain(visible=visible)}
    return {"alerts": mgr.alerts(only_new=only_new)}


# -- background checks and phone notifications (Phase G) ----------------------


def _background(mgr: WorkspaceManager) -> dict[str, Any]:
    from openjarvis.modules.worker import link_status

    return {
        **mgr.monitor.status(),
        "push": mgr.push.settings(),
        "worker": link_status(mgr),
    }


@router.get("/background")
def background(mgr: WorkspaceManager = Depends(manager)) -> dict[str, Any]:
    return _background(mgr)


class JobBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: Optional[bool] = None
    every: Optional[int] = None
    cap: Optional[int] = None


@router.put("/background/jobs/{job_id}")
def update_job(
    job_id: str, body: JobBody, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    try:
        return mgr.monitor.update(job_id, body.enabled, body.every, body.cap)
    except KeyError:
        raise HTTPException(404, "No such check.") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/background/jobs/{job_id}/run")
def run_job(job_id: str, mgr: WorkspaceManager = Depends(manager)) -> dict[str, Any]:
    try:
        return mgr.monitor.run_now(job_id)
    except KeyError:
        raise HTTPException(404, "No such check.") from None


class PushBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: Optional[bool] = None
    server: Optional[str] = Field(default=None, max_length=200)
    detail: Optional[str] = Field(default=None, max_length=10)
    when: Optional[str] = Field(default=None, max_length=10)
    token: Optional[str] = Field(default=None, max_length=200)
    new_topic: bool = False


@router.put("/background/push")
def update_push(body: PushBody, mgr: WorkspaceManager = Depends(manager)) -> dict:
    try:
        return mgr.push.update(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class WorkerLinkBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=200)
    code: str = Field(max_length=200)


class WorkerChooseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chosen: dict[str, list[str]]
    health_ok: bool = False


def _worker_call(fn):
    from openjarvis.modules.worker import WorkerError

    try:
        return fn()
    except WorkerError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/background/worker")
def link_worker(body: WorkerLinkBody, mgr: WorkspaceManager = Depends(manager)):
    return _worker_call(lambda: mgr.worker.link(body.url, body.code))


@router.delete("/background/worker")
def unlink_worker(mgr: WorkspaceManager = Depends(manager)) -> dict:
    return _worker_call(mgr.worker.unlink)


@router.put("/background/worker/choose")
def choose_worker(body: WorkerChooseBody, mgr: WorkspaceManager = Depends(manager)):
    return _worker_call(lambda: mgr.worker.choose(body.chosen, body.health_ok))


@router.post("/background/worker/sync")
def sync_worker(mgr: WorkspaceManager = Depends(manager)) -> dict:
    return _worker_call(mgr.worker.sync)


@router.post("/background/worker/pull")
def pull_worker(mgr: WorkspaceManager = Depends(manager)) -> dict:
    return {"added": _worker_call(mgr.worker.pull)}


@router.post("/background/push/test")
def test_push(mgr: WorkspaceManager = Depends(manager)) -> dict:
    from openjarvis.modules.push import PushError

    try:
        return mgr.push.test()
    except PushError as exc:
        raise HTTPException(502, str(exc)) from exc


# -- workforce (Phase H) ------------------------------------------------------------


@router.get("/workforce")
def workforce(mgr: WorkspaceManager = Depends(manager)) -> dict[str, Any]:
    from openjarvis.modules.workforce import listing

    return listing(mgr)


class AgentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(default=None, max_length=80)
    note: Optional[str] = Field(default=None, max_length=1200)
    color: Optional[str] = Field(default=None, max_length=20)
    monthly_usd: Optional[float] = None
    delegation: Optional[bool] = None


@router.put("/workforce/{agent_id}")
def update_agent(
    agent_id: str, body: AgentBody, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    try:
        return mgr.runtime().workforce.update(agent_id, **body.model_dump())
    except KeyError:
        raise HTTPException(404, "No such agent.") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class TaskBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: str = Field(max_length=1500)


@router.post("/workforce/{agent_id}/task")
def agent_task(
    agent_id: str,
    body: TaskBody,
    request: Request,
    mgr: WorkspaceManager = Depends(manager),
) -> dict[str, Any]:
    """The owner hands one agent a task from the Workforce page."""
    from openjarvis.modules.delegate import DelegationError, delegate
    from openjarvis.modules.workforce import BY_ID

    if agent_id not in BY_ID:
        raise HTTPException(404, "No such agent.")
    mgr.install_router(request.app)
    try:
        return delegate(mgr, agent_id, body.task)
    except DelegationError as exc:
        raise HTTPException(422, str(exc)) from exc


# -- integrations ---------------------------------------------------------------


@router.get("/integrations")
def list_integrations(mgr: WorkspaceManager = Depends(manager)) -> dict[str, Any]:
    from openjarvis.modules import integrations

    ws = mgr.active()
    return {
        "workspace": {"id": ws.id, "name": ws.name, "kind": ws.kind},
        "monitoring": integrations.MONITORING,
        "items": integrations.listing(
            mgr.runtime(),
            mgr.personal_store,
            mgr.executive.calendar(),
            background={
                "push": mgr.push.settings(),
                "worker": mgr.worker.status(),
                "ws": ws.id,
            },
        ),
    }


def _probe_background(mgr: WorkspaceManager, which: str) -> None:
    """The Check button for phone notifications sends a test; for the worker,
    one status call. Nothing happens when either isn't set up."""
    if which == "ntfy" and mgr.push.settings()["enabled"]:
        mgr.push.test()
    elif which == "cloud_worker" and mgr.worker.configured():
        mgr.worker.check()


@router.post("/integrations/{cap_id}/check")
def check_integration(
    cap_id: str, mgr: WorkspaceManager = Depends(manager)
) -> dict[str, Any]:
    from openjarvis.modules import integrations

    try:
        return integrations.check(
            cap_id,
            mgr.runtime(),
            mgr.personal_store,
            mgr.executive.calendar(),
            background={
                "push": mgr.push.settings,
                "worker": mgr.worker.status,
                "ws": mgr.active().id,
                "probe": lambda which: _probe_background(mgr, which),
            },
        )
    except KeyError:
        raise HTTPException(404, "No such integration.") from None


from openjarvis.modules.executive.routes import router as executive_router  # noqa: E402

router.include_router(executive_router)

from openjarvis.modules.health.routes import router as health_router  # noqa: E402

router.include_router(health_router)

from openjarvis.modules.comms.routes import router as email_router  # noqa: E402

router.include_router(email_router)

from openjarvis.modules.ops.routes import router as ops_router  # noqa: E402

router.include_router(ops_router)

from openjarvis.modules.whatsapp.routes import router as whatsapp_router  # noqa: E402

router.include_router(whatsapp_router)

from openjarvis.modules.content.routes import router as content_router  # noqa: E402

router.include_router(content_router)
