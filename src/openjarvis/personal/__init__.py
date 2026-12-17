"""jarvis-os: the owner's private profile and assistant settings.

Each person runs their own private copy of OpenJarvis on their own
computer, so there are no shared accounts, roles or workspaces: one
install, one owner. See ``jarvis/adr/0008-one-private-install-per-person.md``.
"""

from openjarvis.personal.models import AssistantSettings, Profile
from openjarvis.personal.store import PersonalStore

__all__ = ["AssistantSettings", "PersonalStore", "Profile"]
