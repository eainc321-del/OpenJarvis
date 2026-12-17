"""HTTP routes for the owner's profile and assistant settings."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.routes import router as modules_router
from openjarvis.personal.models import AssistantSettings
from openjarvis.personal.store import PersonalStore
from openjarvis.personal.voice import (
    elevenlabs_key_status,
    forget_voice_backends,
    set_elevenlabs_key,
    system_prompt,
)
from openjarvis.personal.wake_routes import router as wake_router

router = APIRouter(prefix="/v1/personal", tags=["personal"])
router.include_router(wake_router)
router.include_router(modules_router)


class ProfileBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str = Field(min_length=1, max_length=60)


def get_store(request: Request) -> PersonalStore:
    store = getattr(request.app.state, "personal_store", None)
    if store is None:
        store = PersonalStore()
        request.app.state.personal_store = store
    return store


@router.get("/status")
def status(store: PersonalStore = Depends(get_store)) -> dict[str, Any]:
    profile = store.get_profile()
    return {
        "initialized": profile is not None,
        "profile": profile.model_dump() if profile else None,
    }


@router.put("/profile")
def put_profile(
    body: ProfileBody, store: PersonalStore = Depends(get_store)
) -> dict[str, Any]:
    if not body.display_name.strip():
        raise HTTPException(422, "Name can't be blank.")
    return store.set_profile(body.display_name).model_dump()


# Voice and personality take effect now; the AI provider settings are saved
# for a later phase.
_APPLIED = ["personality", "voice", "privacy.local_only_speech"]


@router.get("/settings")
def get_settings(store: PersonalStore = Depends(get_store)) -> dict[str, Any]:
    return {"settings": store.get_settings().model_dump(), "applied": _APPLIED}


@router.put("/settings")
def put_settings(
    body: AssistantSettings,
    request: Request,
    store: PersonalStore = Depends(get_store),
) -> dict[str, Any]:
    saved = store.put_settings(body)
    forget_voice_backends(request.app)
    return {"settings": saved.model_dump(), "applied": _APPLIED}


@router.get("/system-prompt")
def get_system_prompt(
    request: Request,
    voice: bool = False,
    store: PersonalStore = Depends(get_store),
) -> dict[str, str]:
    """The personality, as instructions for the model."""
    prompt = system_prompt(store.get_settings(), voice=voice)
    try:
        from openjarvis.modules.runtime import get_runtime

        note = get_runtime(request.app).prompt_note()
    except Exception:  # noqa: BLE001 - modules are optional
        note = ""
    return {"prompt": prompt + ("\n" + note if note else "")}


class KeyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Empty removes the saved key.
    api_key: str = Field(default="", max_length=200)


@router.get("/voice/elevenlabs")
def elevenlabs_status(request: Request) -> dict[str, bool]:
    return elevenlabs_key_status(request.app)


@router.put("/voice/elevenlabs")
def put_elevenlabs_key(body: KeyBody, request: Request) -> dict[str, bool]:
    key = body.api_key.strip()
    if key and any(not 33 <= ord(c) <= 126 for c in key):
        raise HTTPException(422, "That doesn't look like an API key.")
    set_elevenlabs_key(request.app, key)
    return elevenlabs_key_status(request.app)
