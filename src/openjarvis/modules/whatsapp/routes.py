"""HTTP routes for WhatsApp (under ``/v1/personal/whatsapp``), active workspace."""

from __future__ import annotations

import base64
import binascii
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.runtime import ModuleRuntime, get_manager
from openjarvis.modules.whatsapp.parse import MAX_BYTES
from openjarvis.modules.whatsapp.service import WhatsAppService

router = APIRouter(tags=["personal"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def rt_dep(request: Request) -> ModuleRuntime:
    return get_manager(request.app).runtime()


def wa(rt: ModuleRuntime = Depends(rt_dep)) -> WhatsAppService:
    if not rt.on("whatsapp"):
        raise HTTPException(409, "Switch the WhatsApp module on first (Modules).")
    return rt.whatsapp


def _call(fn):
    try:
        return fn()
    except ValueError as exc:  # WhatsAppError, ExportError
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:  # the AI model failed
        raise HTTPException(502, str(exc)) from exc


@router.get("/whatsapp/status")
def status(rt: ModuleRuntime = Depends(rt_dep)) -> dict[str, Any]:
    return {**rt.whatsapp.status(), "enabled": rt.on("whatsapp")}


class SettingsBody(_Body):
    my_names: Optional[list[str]] = Field(default=None, max_length=10)
    date_order: Optional[str] = Field(default=None, max_length=3)


@router.put("/whatsapp/settings")
def settings(body: SettingsBody, w: WhatsAppService = Depends(wa)) -> dict:
    return _call(lambda: w.set_settings(body.my_names, body.date_order))


class ImportBody(_Body):
    filename: str = Field(default="", max_length=200)
    data_base64: str = Field(max_length=MAX_BYTES * 4 + 8)  # zips up to 3x
    title: str = Field(default="", max_length=120)
    kind: str = Field(default="", max_length=20)


@router.post("/whatsapp/import")
def import_chat(body: ImportBody, w: WhatsAppService = Depends(wa)) -> dict:
    try:
        data = base64.b64decode(body.data_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "The file didn't upload properly.") from exc
    return _call(lambda: w.import_export(data, body.filename, body.title, body.kind))


@router.get("/whatsapp/chats")
def chats(w: WhatsAppService = Depends(wa)) -> dict:
    return {"chats": w.chats()}


class ChatBody(_Body):
    title: Optional[str] = Field(default=None, max_length=120)
    kind: Optional[str] = Field(default=None, max_length=20)
    product: Optional[str] = Field(default=None, max_length=120)
    me: Optional[str] = Field(default=None, max_length=120)


@router.patch("/whatsapp/chats/{cid}")
def update_chat(cid: str, body: ChatBody, w: WhatsAppService = Depends(wa)) -> dict:
    return _call(lambda: w.update_chat(cid, **body.model_dump(exclude_none=True)))


@router.delete("/whatsapp/chats/{cid}")
def delete_chat(cid: str, w: WhatsAppService = Depends(wa)) -> dict:
    if not w.delete_chat(cid):
        raise HTTPException(404, "No such chat.")
    return {"deleted": True}


@router.get("/whatsapp/chats/{cid}/messages")
def messages(
    cid: str,
    q: str = "",
    around: int = 0,
    limit: int = 200,
    w: WhatsAppService = Depends(wa),
) -> dict:
    limit = max(1, min(limit, 500))
    return _call(lambda: w.messages(cid, q[:100], around, limit))


@router.get("/whatsapp/chats/{cid}/items")
def items(cid: str, w: WhatsAppService = Depends(wa)) -> dict:
    return _call(lambda: w.items(cid))


@router.post("/whatsapp/chats/{cid}/read")
def read(cid: str, w: WhatsAppService = Depends(wa)) -> dict:
    return _call(lambda: w.read(cid))


class DraftBody(_Body):
    note: str = Field(default="", max_length=600)


@router.post("/whatsapp/chats/{cid}/draft")
def draft(cid: str, body: DraftBody, w: WhatsAppService = Depends(wa)) -> dict:
    return _call(lambda: w.draft(cid, body.note))


@router.get("/whatsapp/open")
def open_items(w: WhatsAppService = Depends(wa)) -> dict:
    return {"items": w.open_items()}


@router.get("/whatsapp/people")
def people(w: WhatsAppService = Depends(wa)) -> dict:
    return {"people": w.people()}


@router.get("/whatsapp/timeline")
def timeline(person: str, w: WhatsAppService = Depends(wa)) -> dict:
    return _call(lambda: w.timeline(person[:120]))


@router.get("/whatsapp/quotes")
def quotes(w: WhatsAppService = Depends(wa)) -> dict:
    return w.quotes()


class EraseBody(_Body):
    confirm: str = Field(max_length=10)


@router.post("/whatsapp/erase")
def erase(body: EraseBody, rt: ModuleRuntime = Depends(rt_dep)) -> dict:
    if body.confirm != "ERASE":
        raise HTTPException(422, "Type ERASE to confirm.")
    rt.whatsapp.erase()
    return status(rt)
