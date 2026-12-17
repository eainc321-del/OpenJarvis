"""HTTP routes for Email (under ``/v1/personal/email``), for the active workspace."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.comms.classify import CATEGORIES
from openjarvis.modules.comms.mailbox import MailError
from openjarvis.modules.comms.service import LEVELS, CommsError, CommsService
from openjarvis.modules.comms.store import MailStoreError
from openjarvis.modules.runtime import ModuleRuntime, get_manager

router = APIRouter(tags=["personal"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def runtime(request: Request) -> ModuleRuntime:
    return get_manager(request.app).runtime()


def email(rt: ModuleRuntime = Depends(runtime)) -> CommsService:
    if not rt.on("email"):
        raise HTTPException(
            status_code=409, detail="Switch the Email module on first (Modules)."
        )
    return rt.comms


def _call(fn):
    try:
        return fn()
    except (CommsError, MailStoreError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except MailError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _status(rt: ModuleRuntime) -> dict:
    s = rt.comms.status()
    s["enabled"] = rt.on("email")
    s["settings"] = {
        k: v
        for k, v in rt.comms.settings().items()
        if k
        not in ("imap_host", "imap_port", "smtp_host", "smtp_port", "smtp_security")
    }
    s["levels"] = {str(k): v for k, v in LEVELS.items()}
    return s


@router.get("/email/status")
def status(rt: ModuleRuntime = Depends(runtime)) -> dict[str, Any]:
    return _status(rt)


class ConnectBody(_Body):
    provider: str = Field(max_length=20)
    address: str = Field(max_length=200)
    password: str = Field(max_length=200)
    imap_host: str = Field(default="", max_length=200)
    imap_port: int = Field(default=0, ge=0, le=65535)
    smtp_host: str = Field(default="", max_length=200)
    smtp_port: int = Field(default=0, ge=0, le=65535)
    smtp_security: str = Field(default="", max_length=10)


@router.post("/email/connect")
def connect(
    body: ConnectBody, request: Request, c: CommsService = Depends(email)
) -> dict:
    _call(lambda: c.connect(**body.model_dump()))
    try:
        c.sync(force=True)
    except MailError:
        pass  # shown in the status
    return _status(runtime(request))


@router.post("/email/disconnect")
def disconnect(request: Request, c: CommsService = Depends(email)) -> dict:
    c.disconnect()
    return _status(runtime(request))


class EraseBody(_Body):
    confirm: str = Field(max_length=10)


@router.post("/email/erase")
def erase(body: EraseBody, request: Request, c: CommsService = Depends(email)) -> dict:
    if body.confirm != "ERASE":
        raise HTTPException(422, "Type ERASE to confirm.")
    c.erase()
    return _status(runtime(request))


class SettingsBody(_Body):
    levels: Optional[dict[str, int]] = None
    due_hours: Optional[dict[str, float]] = None
    signature: Optional[str] = Field(default=None, max_length=600)
    brand_voice: Optional[str] = Field(default=None, max_length=600)
    policies: Optional[str] = Field(default=None, max_length=6000)
    suppliers: Optional[list[str]] = Field(default=None, max_length=200)
    aliases: Optional[list[str]] = Field(default=None, max_length=20)
    sync_days: Optional[int] = None
    auto_daily: Optional[int] = None


@router.put("/email/settings")
def settings(
    body: SettingsBody, request: Request, c: CommsService = Depends(email)
) -> dict:
    _call(lambda: c.set_settings(**body.model_dump()))
    return _status(runtime(request))


@router.post("/email/sync")
def sync(c: CommsService = Depends(email)) -> dict:
    return _call(lambda: c.sync(force=True))


@router.get("/email/inbox")
def inbox(
    category: str = "", status: str = "", c: CommsService = Depends(email)
) -> dict:
    if category and category not in CATEGORIES:
        raise HTTPException(422, "Unknown category.")
    try:
        c.sync()
    except (MailError, CommsError):
        pass  # the status shows the error
    return _call(lambda: c.inbox(category=category, status=status))


@router.get("/email/threads/{tid}")
def thread(tid: str, c: CommsService = Depends(email)) -> dict:
    return _call(lambda: c.thread(tid))


class CategoryBody(_Body):
    category: str = Field(max_length=20)
    remember: bool = True


@router.post("/email/threads/{tid}/category")
def set_category(
    tid: str, body: CategoryBody, c: CommsService = Depends(email)
) -> dict:
    return _call(lambda: c.set_category(tid, body.category, body.remember))


class DoneBody(_Body):
    done: bool = True


@router.post("/email/threads/{tid}/done")
def done(tid: str, body: DoneBody, c: CommsService = Depends(email)) -> dict:
    return _call(lambda: c.mark_done(tid, body.done))


@router.post("/email/threads/{tid}/summary")
def summary(tid: str, c: CommsService = Depends(email)) -> dict:
    return {"summary": _call(lambda: c.summarize(tid))}


@router.get("/email/threads/{tid}/orders")
def orders(tid: str, c: CommsService = Depends(email)) -> dict:
    return _call(lambda: c.match(tid))


class DraftBody(_Body):
    note: str = Field(default="", max_length=500)


@router.post("/email/threads/{tid}/draft")
def draft(tid: str, body: DraftBody, c: CommsService = Depends(email)) -> dict:
    return _call(lambda: c.draft(tid, body.note))


class SaveDraftBody(_Body):
    body: str = Field(max_length=6000)


@router.put("/email/threads/{tid}/draft")
def save_draft(tid: str, body: SaveDraftBody, c: CommsService = Depends(email)) -> dict:
    return _call(lambda: c.save_draft(tid, body.body))


class ProposeBody(_Body):
    body: Optional[str] = Field(default=None, max_length=6000)


@router.post("/email/threads/{tid}/propose")
def propose(tid: str, body: ProposeBody, c: CommsService = Depends(email)) -> dict:
    return _call(lambda: c.propose(tid, body.body))


@router.get("/email/quotes")
def quotes(c: CommsService = Depends(email)) -> dict:
    return _call(c.quotes)


class QuoteBody(_Body):
    unit_price: Optional[float] = Field(default=None, ge=0, le=1_000_000)
    moq: Optional[int] = Field(default=None, ge=0, le=100_000_000)
    lead_time: Optional[str] = Field(default=None, max_length=60)
    shipping: Optional[float] = Field(default=None, ge=0, le=1_000_000)
    product: Optional[str] = Field(default=None, max_length=120)
    supplier: Optional[str] = Field(default=None, max_length=120)
    hidden: Optional[bool] = None


@router.patch("/email/quotes/{qid}")
def update_quote(qid: str, body: QuoteBody, c: CommsService = Depends(email)) -> dict:
    return _call(lambda: c.update_quote(qid, **body.model_dump()))
