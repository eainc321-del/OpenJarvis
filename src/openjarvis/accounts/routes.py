"""REST API for accounts, workspaces, members and workspace settings.

All routes live under ``/v1/platform`` and so sit behind the server's existing
API-key middleware. The acting user is named by the ``X-Jarvis-User`` header
(Phase 1 profile switching; see the package docstring).
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from openjarvis.accounts.models import (
    ROLES,
    WORKSPACE_ACCENTS,
    WORKSPACE_KINDS,
    AssistantSettings,
    Membership,
    User,
    Workspace,
)
from openjarvis.accounts.store import PlatformError, PlatformStore

router = APIRouter(prefix="/v1/platform", tags=["platform"])

USER_HEADER = "X-Jarvis-User"


# -- request bodies ------------------------------------------------------------


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BootstrapBody(_Body):
    owner_name: str = Field(min_length=1, max_length=60)
    owner_email: str = Field(default="", max_length=200)
    workspace_name: str = Field(min_length=1, max_length=80)
    workspace_kind: str = "general"


class NewUserBody(_Body):
    display_name: str = Field(min_length=1, max_length=60)
    email: str = Field(default="", max_length=200)
    is_admin: bool = False


class UpdateUserBody(_Body):
    display_name: Optional[str] = Field(default=None, max_length=60)
    email: Optional[str] = Field(default=None, max_length=200)
    is_admin: Optional[bool] = None


class NewWorkspaceBody(_Body):
    name: str = Field(min_length=1, max_length=80)
    kind: str = "general"
    description: str = Field(default="", max_length=500)
    owner_id: Optional[str] = None


class UpdateWorkspaceBody(_Body):
    name: Optional[str] = Field(default=None, max_length=80)
    description: Optional[str] = Field(default=None, max_length=500)
    accent: Optional[str] = None
    archived: Optional[bool] = None


class MemberBody(_Body):
    user_id: str
    role: Literal["owner", "admin", "operator", "viewer", "auditor"]


class RoleBody(_Body):
    role: Literal["owner", "admin", "operator", "viewer", "auditor"]


# -- helpers -------------------------------------------------------------------


def get_store(request: Request) -> PlatformStore:
    store = getattr(request.app.state, "platform_store", None)
    if store is None:
        store = PlatformStore()
        request.app.state.platform_store = store
    return store


def acting_user(
    request: Request,
    x_jarvis_user: Optional[str] = Header(default=None, alias=USER_HEADER),
) -> User:
    store = get_store(request)
    if not x_jarvis_user:
        raise HTTPException(401, f"Choose a profile (missing {USER_HEADER} header).")
    user = store.get_user(x_jarvis_user)
    if user is None:
        raise HTTPException(401, "Unknown profile.")
    return user


def _fail(exc: PlatformError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


def _user_out(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "display_name": user.display_name,
        "email": user.email,
        "is_admin": user.is_admin,
        "avatar_color": user.avatar_color,
        "created_at": user.created_at,
    }


def _workspace_out(workspace: Workspace, role: Optional[str] = None) -> dict[str, Any]:
    out = {
        "id": workspace.id,
        "name": workspace.name,
        "kind": workspace.kind,
        "kind_label": WORKSPACE_KINDS.get(workspace.kind, workspace.kind),
        "accent": workspace.accent,
        "description": workspace.description,
        "archived": workspace.archived,
        "created_at": workspace.created_at,
    }
    if role is not None:
        out["role"] = role
    return out


def _member_out(user: User, membership: Membership) -> dict[str, Any]:
    return {
        **_user_out(user),
        "role": membership.role,
        "joined_at": membership.created_at,
    }


# -- routes --------------------------------------------------------------------


@router.get("/status")
def status(store: PlatformStore = Depends(get_store)) -> dict[str, Any]:
    """Whether first-run setup has happened, plus option lists for the UI."""
    return {
        "initialized": store.is_initialized(),
        "auth_mode": "profile",  # Phase 2 adds "signed_in"
        "roles": list(ROLES),
        "workspace_kinds": [{"id": k, "label": v} for k, v in WORKSPACE_KINDS.items()],
        "accents": list(WORKSPACE_ACCENTS),
    }


@router.post("/bootstrap", status_code=201)
def bootstrap(
    body: BootstrapBody, store: PlatformStore = Depends(get_store)
) -> dict[str, Any]:
    try:
        owner, workspace = store.bootstrap(
            owner_name=body.owner_name,
            owner_email=body.owner_email,
            workspace_name=body.workspace_name,
            workspace_kind=body.workspace_kind,
        )
    except PlatformError as exc:
        raise _fail(exc) from exc
    return {"user": _user_out(owner), "workspace": _workspace_out(workspace, "owner")}


@router.get("/profiles")
def list_profiles(store: PlatformStore = Depends(get_store)) -> dict[str, Any]:
    """People who can be chosen on this device's profile picker.

    Only names and colours: no email or role information leaks before a
    profile is chosen.
    """
    return {
        "profiles": [
            {"id": u.id, "display_name": u.display_name, "avatar_color": u.avatar_color}
            for u in store.list_users()
        ]
    }


@router.get("/me")
def me(
    user: User = Depends(acting_user), store: PlatformStore = Depends(get_store)
) -> dict[str, Any]:
    return {
        "user": _user_out(user),
        "workspaces": [
            _workspace_out(w, role) for w, role in store.list_workspaces_for(user)
        ],
    }


@router.get("/users")
def list_users(
    user: User = Depends(acting_user), store: PlatformStore = Depends(get_store)
) -> dict[str, Any]:
    if not user.is_admin:
        raise HTTPException(403, "Only an administrator can list everyone.")
    return {"users": [_user_out(u) for u in store.list_users()]}


@router.post("/users", status_code=201)
def create_user(
    body: NewUserBody,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        created = store.create_user(
            user, name=body.display_name, email=body.email, is_admin=body.is_admin
        )
    except PlatformError as exc:
        raise _fail(exc) from exc
    return _user_out(created)


@router.patch("/users/{user_id}")
def update_user(
    user_id: str,
    body: UpdateUserBody,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        updated = store.update_user(
            user,
            user_id,
            name=body.display_name,
            email=body.email,
            is_admin=body.is_admin,
        )
    except PlatformError as exc:
        raise _fail(exc) from exc
    return _user_out(updated)


@router.get("/workspaces")
def list_workspaces(
    include_archived: bool = False,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    pairs = store.list_workspaces_for(user, include_archived=include_archived)
    return {"workspaces": [_workspace_out(w, role) for w, role in pairs]}


@router.post("/workspaces", status_code=201)
def create_workspace(
    body: NewWorkspaceBody,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        workspace = store.create_workspace(
            user,
            name=body.name,
            kind=body.kind,
            description=body.description,
            owner_id=body.owner_id,
        )
    except PlatformError as exc:
        raise _fail(exc) from exc
    return _workspace_out(workspace, store.role_in(user, workspace.id))


@router.get("/workspaces/{workspace_id}")
def get_workspace(
    workspace_id: str,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        workspace, role = store.require_role(user, workspace_id)
    except PlatformError as exc:
        raise _fail(exc) from exc
    return _workspace_out(workspace, role)


@router.patch("/workspaces/{workspace_id}")
def update_workspace(
    workspace_id: str,
    body: UpdateWorkspaceBody,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        workspace = store.update_workspace(
            user,
            workspace_id,
            name=body.name,
            description=body.description,
            accent=body.accent,
            archived=body.archived,
        )
    except PlatformError as exc:
        raise _fail(exc) from exc
    return _workspace_out(workspace, store.role_in(user, workspace_id))


@router.get("/workspaces/{workspace_id}/members")
def list_members(
    workspace_id: str,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        members = store.list_members(user, workspace_id)
    except PlatformError as exc:
        raise _fail(exc) from exc
    return {"members": [_member_out(u, m) for u, m in members]}


@router.post("/workspaces/{workspace_id}/members", status_code=201)
def add_member(
    workspace_id: str,
    body: MemberBody,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        membership = store.set_member(user, workspace_id, body.user_id, body.role)
    except PlatformError as exc:
        raise _fail(exc) from exc
    return {"user_id": membership.user_id, "role": membership.role}


@router.patch("/workspaces/{workspace_id}/members/{member_id}")
def change_role(
    workspace_id: str,
    member_id: str,
    body: RoleBody,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        if store.role_of(member_id, workspace_id) is None:
            raise PlatformError("That person is not a member.", 404)
        membership = store.set_member(user, workspace_id, member_id, body.role)
    except PlatformError as exc:
        raise _fail(exc) from exc
    return {"user_id": membership.user_id, "role": membership.role}


@router.delete("/workspaces/{workspace_id}/members/{member_id}", status_code=204)
def remove_member(
    workspace_id: str,
    member_id: str,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> None:
    try:
        store.remove_member(user, workspace_id, member_id)
    except PlatformError as exc:
        raise _fail(exc) from exc


@router.get("/workspaces/{workspace_id}/settings")
def get_settings(
    workspace_id: str,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        settings = store.get_settings(user, workspace_id)
        _, role = store.require_role(user, workspace_id)
    except PlatformError as exc:
        raise _fail(exc) from exc
    return {
        "settings": settings.model_dump(),
        "can_edit": role in ("owner", "admin"),
        # Nothing in the runtime reads these yet; the UI says so.
        "applied": False,
    }


@router.put("/workspaces/{workspace_id}/settings")
def put_settings(
    workspace_id: str,
    body: AssistantSettings,
    user: User = Depends(acting_user),
    store: PlatformStore = Depends(get_store),
) -> dict[str, Any]:
    try:
        saved = store.put_settings(user, workspace_id, body)
    except PlatformError as exc:
        raise _fail(exc) from exc
    return {"settings": saved.model_dump(), "can_edit": True, "applied": False}


__all__ = ["USER_HEADER", "router"]
