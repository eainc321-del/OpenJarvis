# ADR 0008: One private install per person

- **Status:** Accepted
- **Date:** 2026-12-17
- **Supersedes:** [ADR 0007](0007-phase-1-shell-accounts-and-workspaces.md) (the accounts and workspaces part)

## Context

ADR 0007 put several people and several business workspaces on one shared server.

After reviewing it, the owner chose a different model. They will install OpenJarvis on each family member's own computer themselves. Each person's data must be private, and nothing should be shared between them.

Business workspaces are deferred to a later phase.

## Decision

1. **One install, one owner.**
   - There are no accounts, profiles, roles or shared workspaces.
   - The `src/openjarvis/accounts/` package and its `/v1/platform` API are removed.
2. **A small `src/openjarvis/personal/` package** holds the owner's name and assistant settings.
   - It is served under `/v1/personal`.
   - It stores everything in one file, `personal.json`, in the OpenJarvis home folder. The file is written atomically with owner-only permissions (0600).
3. **First run asks only for a name.**
4. **Assistant settings are global for the install:** personality, voice, AI provider and privacy.
   - The assistant's name is used in the interface right away.
   - The other choices are saved and applied in later phases, as in ADR 0007.
5. **Chat history uses the upstream storage key again.** Nothing is scoped per profile or workspace.
6. **Unchanged from ADR 0007:**
   - the shell, intelligence core, palette and fonts;
   - the Canvas 2D core;
   - the analytics lock suppressing the sharing dialog.

## Consequences

- **Privacy comes from separate computers,** not from access control in one server. The server must stay bound to `127.0.0.1` (its default), unless a later phase adds sign-in.
- **Cloud and sync work is no longer needed for Phase 2:** hosted Postgres, the identity provider and isolation tests (ADR 0003, ADR 0004). Those ADRs stay Proposed, for a future hosted mode.
- **Business workspaces can be added later** inside a single install, as a way for one person to separate their own businesses.
