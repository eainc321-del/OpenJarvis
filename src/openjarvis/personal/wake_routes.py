"""Coordination between the "Hey Alfred" listener and the open app window.

The listener (``python -m openjarvis.wake``) runs outside the browser. When it
hears the wake word it calls ``POST /wake/trigger``; every open window gets a
``wake`` event on ``GET /wake/events`` and starts a voice conversation. While a
conversation runs, the window reports ``busy`` so the listener stands aside.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from openjarvis.personal.voice import personal_settings

router = APIRouter(prefix="/wake", tags=["personal"])

KEEPALIVE = 15.0
BUSY_TTL = 120.0  # a window that stops reporting is assumed done


class WakeHub:
    def __init__(self) -> None:
        self.windows: set[asyncio.Queue[str]] = set()
        self.busy_until = 0.0
        self.listener_seen = 0.0

    def publish(self, event: str) -> int:
        for q in list(self.windows):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass
        return len(self.windows)


def hub(request: Request) -> WakeHub:
    h = getattr(request.app.state, "wake_hub", None)
    if h is None:
        h = WakeHub()
        request.app.state.wake_hub = h
    return h


@router.get("/state")
def state(request: Request) -> dict[str, Any]:
    s = personal_settings(request.app)
    h = hub(request)
    return {
        "enabled": s.voice.wake_word and s.voice.enabled,
        "sensitivity": s.voice.wake_sensitivity,
        "busy": time.monotonic() < h.busy_until,
        "assistant_name": s.personality.assistant_name,
        "windows": len(h.windows),
        "listener_running": time.monotonic() - h.listener_seen < 15.0
        if h.listener_seen
        else False,
    }


@router.post("/heartbeat")
def heartbeat(request: Request) -> dict[str, bool]:
    hub(request).listener_seen = time.monotonic()
    return {"ok": True}


@router.post("/trigger")
def trigger(request: Request) -> dict[str, int]:
    """The wake word was heard: wake every open window."""
    return {"delivered": hub(request).publish("wake")}


class BusyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    busy: bool


@router.put("/busy")
def busy(body: BusyBody, request: Request) -> dict[str, bool]:
    hub(request).busy_until = time.monotonic() + BUSY_TTL if body.busy else 0.0
    return {"busy": body.busy}


@router.get("/events")
async def events(request: Request) -> StreamingResponse:
    h = hub(request)
    q: asyncio.Queue[str] = asyncio.Queue(maxsize=8)
    h.windows.add(q)

    async def stream() -> AsyncIterator[str]:
        try:
            yield ": connected\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(q.get(), timeout=KEEPALIVE)
                    yield f"event: {event}\ndata: {json.dumps({'at': time.time()})}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            h.windows.discard(q)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
