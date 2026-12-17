"""SQLite store for users, workspaces, memberships and workspace settings.

Local mode keeps this in ``platform.db`` beside the other OpenJarvis
databases. Hosted mode will put the same tables in Postgres with row-level
security (ADR 0003); callers only use this class's methods, so the backend can
change without touching the API routes.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from openjarvis.accounts.models import (
    MANAGER_ROLES,
    ROLES,
    WORKSPACE_ACCENTS,
    WORKSPACE_KINDS,
    AssistantSettings,
    Membership,
    User,
    Workspace,
    default_settings_for,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    is_admin INTEGER NOT NULL DEFAULT 0,
    avatar_color TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    accent TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    archived INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (workspace_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_memberships_user ON memberships(user_id);
CREATE TABLE IF NOT EXISTS workspace_settings (
    workspace_id TEXT PRIMARY KEY REFERENCES workspaces(id) ON DELETE CASCADE,
    settings_json TEXT NOT NULL,
    updated_at REAL NOT NULL,
    updated_by TEXT NOT NULL DEFAULT ''
);
"""


class PlatformError(Exception):
    """A request the platform refuses. ``status`` maps to an HTTP code."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _clean_name(value: str, field: str, limit: int = 80) -> str:
    cleaned = " ".join((value or "").split())
    if not cleaned:
        raise PlatformError(f"{field} is required.")
    if len(cleaned) > limit:
        raise PlatformError(f"{field} must be at most {limit} characters.")
    return cleaned


class PlatformStore:
    """Thread-safe access to the platform tables."""

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        if db_path is None:
            from openjarvis.core.paths import get_config_dir

            db_path = get_config_dir() / "platform.db"
        self._path = Path(db_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self._path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- helpers -----------------------------------------------------------

    def _tx(self) -> "_Tx":
        return _Tx(self)

    @staticmethod
    def _user(row: sqlite3.Row) -> User:
        return User(
            id=row["id"],
            display_name=row["display_name"],
            email=row["email"],
            is_admin=bool(row["is_admin"]),
            avatar_color=row["avatar_color"],
            created_at=row["created_at"],
        )

    @staticmethod
    def _workspace(row: sqlite3.Row) -> Workspace:
        return Workspace(
            id=row["id"],
            name=row["name"],
            kind=row["kind"],
            accent=row["accent"],
            description=row["description"],
            created_at=row["created_at"],
            archived=bool(row["archived"]),
        )

    # -- status ------------------------------------------------------------

    def is_initialized(self) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()
        return row["n"] > 0

    def bootstrap(
        self,
        *,
        owner_name: str,
        owner_email: str = "",
        workspace_name: str,
        workspace_kind: str = "general",
    ) -> tuple[User, Workspace]:
        """Create the first (admin) user and their first workspace."""
        with self._tx():
            if self.is_initialized():
                raise PlatformError("This installation is already set up.", 409)
            owner = self._insert_user(owner_name, owner_email, is_admin=True)
            workspace = self._insert_workspace(
                workspace_name, workspace_kind, "", owner.id
            )
        return owner, workspace

    # -- users -------------------------------------------------------------

    def _insert_user(self, name: str, email: str, *, is_admin: bool) -> User:
        count = self._conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
        user = User(
            id=_new_id("usr"),
            display_name=_clean_name(name, "Name", 60),
            email=(email or "").strip()[:200],
            is_admin=is_admin,
            avatar_color=WORKSPACE_ACCENTS[count % len(WORKSPACE_ACCENTS)],
            created_at=time.time(),
        )
        self._conn.execute(
            "INSERT INTO users (id, display_name, email, is_admin, avatar_color,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                user.id,
                user.display_name,
                user.email,
                int(user.is_admin),
                user.avatar_color,
                user.created_at,
            ),
        )
        return user

    def create_user(
        self, acting: User, *, name: str, email: str = "", is_admin: bool = False
    ) -> User:
        if not acting.is_admin:
            raise PlatformError("Only an administrator can add people.", 403)
        with self._tx():
            return self._insert_user(name, email, is_admin=is_admin)

    def get_user(self, user_id: str) -> Optional[User]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
        return self._user(row) if row else None

    def list_users(self) -> list[User]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM users ORDER BY created_at"
            ).fetchall()
        return [self._user(r) for r in rows]

    def update_user(
        self,
        acting: User,
        user_id: str,
        *,
        name: Optional[str] = None,
        email: Optional[str] = None,
        is_admin: Optional[bool] = None,
    ) -> User:
        if acting.id != user_id and not acting.is_admin:
            raise PlatformError("You can only edit your own profile.", 403)
        if is_admin is not None and not acting.is_admin:
            raise PlatformError("Only an administrator can change admin rights.", 403)
        with self._tx():
            user = self.get_user(user_id)
            if user is None:
                raise PlatformError("Person not found.", 404)
            if is_admin is False and user.is_admin:
                admins = self._conn.execute(
                    "SELECT COUNT(*) AS n FROM users WHERE is_admin = 1"
                ).fetchone()["n"]
                if admins <= 1:
                    raise PlatformError("At least one administrator must remain.", 409)
            if name is not None:
                user.display_name = _clean_name(name, "Name", 60)
            if email is not None:
                user.email = email.strip()[:200]
            if is_admin is not None:
                user.is_admin = is_admin
            self._conn.execute(
                "UPDATE users SET display_name = ?, email = ?, is_admin = ?"
                " WHERE id = ?",
                (user.display_name, user.email, int(user.is_admin), user.id),
            )
        return user

    # -- workspaces --------------------------------------------------------

    def _insert_workspace(
        self, name: str, kind: str, description: str, owner_id: str
    ) -> Workspace:
        if kind not in WORKSPACE_KINDS:
            raise PlatformError(f"Unknown workspace type: {kind}.")
        count = self._conn.execute("SELECT COUNT(*) AS n FROM workspaces").fetchone()[
            "n"
        ]
        workspace = Workspace(
            id=_new_id("ws"),
            name=_clean_name(name, "Workspace name"),
            kind=kind,
            accent=WORKSPACE_ACCENTS[count % len(WORKSPACE_ACCENTS)],
            description=(description or "").strip()[:500],
            created_at=time.time(),
        )
        self._conn.execute(
            "INSERT INTO workspaces (id, name, kind, accent, description,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                workspace.id,
                workspace.name,
                workspace.kind,
                workspace.accent,
                workspace.description,
                workspace.created_at,
            ),
        )
        self._conn.execute(
            "INSERT INTO memberships (workspace_id, user_id, role, created_at)"
            " VALUES (?, ?, 'owner', ?)",
            (workspace.id, owner_id, workspace.created_at),
        )
        self._write_settings(workspace.id, default_settings_for(kind), owner_id)
        return workspace

    def create_workspace(
        self,
        acting: User,
        *,
        name: str,
        kind: str = "general",
        description: str = "",
        owner_id: Optional[str] = None,
    ) -> Workspace:
        if not acting.is_admin:
            raise PlatformError("Only an administrator can create workspaces.", 403)
        owner_id = owner_id or acting.id
        with self._tx():
            if self.get_user(owner_id) is None:
                raise PlatformError("Owner not found.", 404)
            workspace = self._insert_workspace(name, kind, description, owner_id)
            if owner_id != acting.id:
                # The administrator who set it up keeps admin access.
                self._conn.execute(
                    "INSERT INTO memberships (workspace_id, user_id, role,"
                    " created_at) VALUES (?, ?, 'admin', ?)",
                    (workspace.id, acting.id, time.time()),
                )
        return workspace

    def get_workspace(self, workspace_id: str) -> Optional[Workspace]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM workspaces WHERE id = ?", (workspace_id,)
            ).fetchone()
        return self._workspace(row) if row else None

    def list_workspaces_for(
        self, user: User, *, include_archived: bool = False
    ) -> list[tuple[Workspace, str]]:
        """Return ``(workspace, role)`` for every workspace *user* belongs to."""
        sql = (
            "SELECT w.*, m.role FROM workspaces w JOIN memberships m"
            " ON m.workspace_id = w.id WHERE m.user_id = ?"
        )
        if not include_archived:
            sql += " AND w.archived = 0"
        sql += " ORDER BY w.created_at"
        with self._lock:
            rows = self._conn.execute(sql, (user.id,)).fetchall()
        return [(self._workspace(r), r["role"]) for r in rows]

    def role_in(self, user: User, workspace_id: str) -> Optional[str]:
        return self.role_of(user.id, workspace_id)

    def role_of(self, user_id: str, workspace_id: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT role FROM memberships WHERE workspace_id = ? AND user_id = ?",
                (workspace_id, user_id),
            ).fetchone()
        return row["role"] if row else None

    def require_role(
        self, user: User, workspace_id: str, allowed: frozenset[str] | None = None
    ) -> tuple[Workspace, str]:
        """Return the workspace and *user*'s role, or raise.

        Non-members get 404 rather than 403, so workspace IDs from other
        businesses are not even confirmed to exist.
        """
        workspace = self.get_workspace(workspace_id)
        role = self.role_in(user, workspace_id) if workspace else None
        if workspace is None or role is None:
            raise PlatformError("Workspace not found.", 404)
        if allowed is not None and role not in allowed:
            raise PlatformError("Your role does not allow this change.", 403)
        return workspace, role

    def update_workspace(
        self,
        acting: User,
        workspace_id: str,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        accent: Optional[str] = None,
        archived: Optional[bool] = None,
    ) -> Workspace:
        allowed = frozenset({"owner"}) if archived is not None else MANAGER_ROLES
        with self._tx():
            workspace, _ = self.require_role(acting, workspace_id, allowed)
            if name is not None:
                workspace.name = _clean_name(name, "Workspace name")
            if description is not None:
                workspace.description = description.strip()[:500]
            if accent is not None:
                if accent not in WORKSPACE_ACCENTS:
                    raise PlatformError("Unknown accent colour.")
                workspace.accent = accent
            if archived is not None:
                workspace.archived = archived
            self._conn.execute(
                "UPDATE workspaces SET name = ?, description = ?, accent = ?,"
                " archived = ? WHERE id = ?",
                (
                    workspace.name,
                    workspace.description,
                    workspace.accent,
                    int(workspace.archived),
                    workspace.id,
                ),
            )
        return workspace

    # -- members -----------------------------------------------------------

    def list_members(
        self, acting: User, workspace_id: str
    ) -> list[tuple[User, Membership]]:
        self.require_role(acting, workspace_id)
        with self._lock:
            rows = self._conn.execute(
                "SELECT u.*, m.workspace_id, m.role, m.created_at AS joined"
                " FROM memberships m JOIN users u ON u.id = m.user_id"
                " WHERE m.workspace_id = ? ORDER BY m.created_at",
                (workspace_id,),
            ).fetchall()
        return [
            (
                self._user(r),
                Membership(r["workspace_id"], r["id"], r["role"], r["joined"]),
            )
            for r in rows
        ]

    def _owner_count(self, workspace_id: str) -> int:
        return self._conn.execute(
            "SELECT COUNT(*) AS n FROM memberships"
            " WHERE workspace_id = ? AND role = 'owner'",
            (workspace_id,),
        ).fetchone()["n"]

    def set_member(
        self, acting: User, workspace_id: str, user_id: str, role: str
    ) -> Membership:
        """Add a member or change their role."""
        if role not in ROLES:
            raise PlatformError(f"Unknown role: {role}.")
        with self._tx():
            _, acting_role = self.require_role(acting, workspace_id, MANAGER_ROLES)
            if role == "owner" and acting_role != "owner":
                raise PlatformError("Only an owner can make someone an owner.", 403)
            if self.get_user(user_id) is None:
                raise PlatformError("Person not found.", 404)
            current = self.role_of(user_id, workspace_id)
            if current == "owner" and acting_role != "owner":
                raise PlatformError("Only an owner can change an owner's role.", 403)
            if (
                current == "owner"
                and role != "owner"
                and self._owner_count(workspace_id) <= 1
            ):
                raise PlatformError("A workspace must keep at least one owner.", 409)
            now = time.time()
            self._conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role, created_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT(workspace_id, user_id)"
                " DO UPDATE SET role = excluded.role",
                (workspace_id, user_id, role, now),
            )
        return Membership(workspace_id, user_id, role, now)

    def remove_member(self, acting: User, workspace_id: str, user_id: str) -> None:
        with self._tx():
            _, acting_role = self.require_role(acting, workspace_id, MANAGER_ROLES)
            current = self.role_of(user_id, workspace_id)
            if current is None:
                raise PlatformError("That person is not a member.", 404)
            if current == "owner":
                if acting_role != "owner":
                    raise PlatformError("Only an owner can remove an owner.", 403)
                if self._owner_count(workspace_id) <= 1:
                    raise PlatformError(
                        "A workspace must keep at least one owner.", 409
                    )
            self._conn.execute(
                "DELETE FROM memberships WHERE workspace_id = ? AND user_id = ?",
                (workspace_id, user_id),
            )

    # -- settings ----------------------------------------------------------

    def _write_settings(
        self, workspace_id: str, settings: AssistantSettings, user_id: str
    ) -> None:
        self._conn.execute(
            "INSERT INTO workspace_settings (workspace_id, settings_json,"
            " updated_at, updated_by) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(workspace_id) DO UPDATE SET"
            " settings_json = excluded.settings_json,"
            " updated_at = excluded.updated_at, updated_by = excluded.updated_by",
            (workspace_id, settings.model_dump_json(), time.time(), user_id),
        )

    def get_settings(self, acting: User, workspace_id: str) -> AssistantSettings:
        workspace, _ = self.require_role(acting, workspace_id)
        with self._lock:
            row = self._conn.execute(
                "SELECT settings_json FROM workspace_settings WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
        if row is None:
            return default_settings_for(workspace.kind)
        return AssistantSettings.model_validate(json.loads(row["settings_json"]))

    def put_settings(
        self, acting: User, workspace_id: str, settings: AssistantSettings
    ) -> AssistantSettings:
        with self._tx():
            self.require_role(acting, workspace_id, MANAGER_ROLES)
            self._write_settings(workspace_id, settings, acting.id)
        return settings


class _Tx:
    """Hold the store lock and commit (or roll back) one unit of work."""

    def __init__(self, store: PlatformStore) -> None:
        self._store = store

    def __enter__(self) -> "_Tx":
        self._store._lock.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                self._store._conn.commit()
            else:
                self._store._conn.rollback()
        finally:
            self._store._lock.release()
