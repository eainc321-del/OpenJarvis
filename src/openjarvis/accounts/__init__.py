"""Jarvis OS accounts layer: user accounts, business workspaces and roles.

Phase 1 scope (see ``jarvis/adr/0007-phase-1-shell-accounts-and-workspaces.md``):

* Users, workspaces, memberships with roles, and per-workspace assistant
  settings, stored in ``platform.db`` under the OpenJarvis home directory.
* Every workspace-scoped request is *authorized*: the acting user must be a
  member, and changes require the right role.
* *Authentication* is not here yet. The acting user is named by the
  ``X-Jarvis-User`` header (profile switching on a trusted device behind the
  existing API key). Sign-in and database-level isolation arrive in Phase 2.
"""

from openjarvis.accounts.models import (
    ROLES,
    WORKSPACE_KINDS,
    AssistantSettings,
    Membership,
    User,
    Workspace,
)
from openjarvis.accounts.store import PlatformError, PlatformStore

__all__ = [
    "ROLES",
    "WORKSPACE_KINDS",
    "AssistantSettings",
    "Membership",
    "PlatformError",
    "PlatformStore",
    "User",
    "Workspace",
]
