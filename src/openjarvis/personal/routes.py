"""HTTP routes for the owner's profile and assistant settings."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.personal.models import AssistantSettings
from openjarvis.personal.store import PersonalStore

router = APIRouter(prefix="/v1/personal", tags=["personal"])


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


@router.get("/settings")
def get_settings(store: PersonalStore = Depends(get_store)) -> dict[str, Any]:
    return {"settings": store.get_settings().model_dump(), "applied": False}


@router.put("/settings")
def put_settings(
    body: AssistantSettings, store: PersonalStore = Depends(get_store)
) -> dict[str, Any]:
    return {"settings": store.put_settings(body).model_dump(), "applied": False}
