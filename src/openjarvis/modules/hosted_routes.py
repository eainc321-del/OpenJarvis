"""Sign-in, members and audit routes for a hosted ALFRED (ADR 0021).

``/auth/config`` exists everywhere so the app can tell a hosted install
from the owner's PC; the rest is only mounted in hosted mode.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.modules.hosted import (
    COOKIE,
    RANK,
    SESSION_DAYS,
    Hosted,
    HostedError,
    Viewer,
    _cookie,
)

public_router = APIRouter(tags=["auth"])
router = APIRouter(prefix="/auth", tags=["auth"])


@public_router.get("/auth/config")
def auth_config(request: Request) -> dict[str, Any]:
    hosted = getattr(request.app.state, "hosted", None)
    if hosted is None:
        return {"hosted": False}
    return {"hosted": True, "provider": hosted.cfg.provider}


def _hosted(request: Request) -> Hosted:
    hosted = getattr(request.app.state, "hosted", None)
    if hosted is None:
        raise HTTPException(status_code=404, detail="Not found.")
    return hosted


def _viewer(request: Request) -> Viewer:
    viewer = _hosted(request).viewer(_cookie(request.scope))
    if viewer is None:
        raise HTTPException(status_code=401, detail="Sign in first.")
    return viewer


def _same_origin(request: Request) -> None:
    origin = request.headers.get("origin", "")
    if origin and origin.rstrip("/") != _hosted(request).cfg.public_url:
        raise HTTPException(status_code=403, detail="Requests must come from ALFRED.")


@router.get("/login")
def login(request: Request, next: str = "/") -> RedirectResponse:  # noqa: A002
    try:
        url = _hosted(request).begin(next)
    except HostedError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return RedirectResponse(url, status_code=302)


@router.get("/callback")
def callback(request: Request, state: str = "", code: str = "", error: str = "") -> Any:
    hosted = _hosted(request)

    def refused(text: str) -> RedirectResponse:
        # Back to the sign-in screen, which shows why (never a raw error page).
        return RedirectResponse("/?" + urlencode({"signin_error": text}), 302)

    if error or not code:
        return refused("Sign-in was cancelled.")
    try:
        sid, nxt = hosted.finish(state, code)
    except (PermissionError, HostedError) as exc:
        return refused(str(exc))
    resp = RedirectResponse(nxt, status_code=302)
    resp.set_cookie(
        COOKIE,
        sid,
        max_age=SESSION_DAYS * 86400,
        httponly=True,
        secure=hosted.cfg.secure_cookie,
        samesite="lax",
        path="/",
    )
    return resp


@router.post("/logout")
def logout(request: Request) -> JSONResponse:
    _same_origin(request)
    hosted = _hosted(request)
    sid = _cookie(request.scope)
    email = hosted.sessions.email(sid)
    if sid:
        hosted.sessions.end(sid)
    if email:
        hosted.audit.add(email=email, event="signed out", status=200)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path="/")
    return resp


@router.get("/me")
def me(request: Request) -> dict[str, Any]:
    return _hosted(request).me(_viewer(request))


# -- members -----------------------------------------------------------------


def _admin_of(viewer: Viewer, ws_id: str) -> None:
    if ws_id not in viewer.roles:
        raise HTTPException(status_code=404, detail="No such workspace.")
    if RANK.get(viewer.role(ws_id), -1) < RANK["admin"]:
        raise HTTPException(status_code=403, detail="That needs the admin role.")


@router.get("/members/{ws_id}")
def members(ws_id: str, request: Request) -> dict[str, Any]:
    viewer = _viewer(request)
    if ws_id not in viewer.roles:
        raise HTTPException(status_code=404, detail="No such workspace.")
    hosted = _hosted(request)
    return {
        "workspace": ws_id,
        "members": hosted.members.listing(ws_id),
        "can_manage": RANK.get(viewer.role(ws_id), -1) >= RANK["admin"],
        "can_add_admins": viewer.role(ws_id) == "owner",
    }


class MemberBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    role: str = Field(min_length=1, max_length=10)


@router.put("/members/{ws_id}")
def set_member(ws_id: str, body: MemberBody, request: Request) -> dict[str, Any]:
    _same_origin(request)
    viewer = _viewer(request)
    _admin_of(viewer, ws_id)
    hosted = _hosted(request)
    try:
        hosted.members.set(viewer, ws_id, body.email, body.role)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such workspace.") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except HostedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    hosted.audit.add(
        email=viewer.email,
        workspace=ws_id,
        event=f"set {body.email.strip().lower()} as {body.role}",
        status=200,
    )
    return members(ws_id, request)


class RemoveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)


@router.post("/members/{ws_id}/remove")
def remove_member(ws_id: str, body: RemoveBody, request: Request) -> dict[str, Any]:
    _same_origin(request)
    viewer = _viewer(request)
    _admin_of(viewer, ws_id)
    hosted = _hosted(request)
    email = body.email.strip().lower()
    try:
        hosted.members.remove(viewer, ws_id, email)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Not a member.") from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except HostedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not hosted.members.roles_for(email):
        hosted.sessions.end_all(email)  # signed out everywhere at once
    hosted.audit.add(
        email=viewer.email, workspace=ws_id, event=f"removed {email}", status=200
    )
    return members(ws_id, request)


@router.get("/audit")
def audit(request: Request, limit: int = 200) -> dict[str, Any]:
    viewer = _viewer(request)
    hosted = _hosted(request)
    if viewer.is_owner:
        scope = None  # every entry, sign-ins included
    else:
        scope = {
            ws for ws, role in viewer.roles.items() if role in ("auditor", "admin")
        }
        if not scope:
            raise HTTPException(
                status_code=403, detail="That needs the auditor or admin role."
            )
    return {"entries": hosted.audit.entries(scope, limit=max(1, min(limit, 1000)))}
