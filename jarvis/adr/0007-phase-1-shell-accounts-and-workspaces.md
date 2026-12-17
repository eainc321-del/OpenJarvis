# ADR 0007: Phase 1 shell, accounts and workspaces

- **Status:** Superseded by [ADR 0008](0008-one-private-install-per-person.md) for accounts and workspaces; the shell and core decisions still stand
- **Date:** 2026-12-17

## Context

The owner asked Phase 1 to cover:
- a hybrid cloud and local architecture;
- separate accounts for the owner and two family members, each with isolated business workspaces;
- the visual interface, the animated intelligence core, navigation and the workspace system.

The owner also asked that:
- voice, personality and AI provider decisions wait for later phases;
- those choices be configurable in settings, not hard-coded;
- no external services be connected before the design is reviewed.

The master plan put accounts and workspaces in Phase 2, after the shell. This brings the first part forward.

## Decision

1. **Deployment: hybrid.**
   - Each person can run OpenJarvis locally.
   - A hosted instance will hold shared workspaces once Phase 2 adds real sign-in and Postgres (see ADR 0003).
   - Phase 1 runs entirely on the local server.

2. **Accounts and workspaces live in a new package, `src/openjarvis/accounts/`.**
   - It is served under `/v1/platform`, with its own `platform.db` in the OpenJarvis home folder.
   - The package is not named `platform/`, because that name shadows Python's standard `platform` module.
   - Roles per workspace: owner, admin, operator, viewer, auditor.
   - Only administrators create people and workspaces.
   - Each workspace keeps at least one owner, and the system keeps at least one administrator.
   - Someone who is not a member gets 404 for a workspace, so its existence isn't revealed.

3. **Profiles, not sign-in, for now.**
   - The acting person is named by the `X-Jarvis-User` header and chosen on a profile picker.
   - This separates data on a trusted device. It is **not** authentication: anyone at the device can pick any profile.
   - Real sign-in follows ADR 0004 in Phase 2, and replaces the header.

4. **Assistant settings are stored per workspace, but not applied yet.**
   - The settings cover personality, voice, AI provider and privacy.
   - They are validated strictly and returned with `applied: false`.
   - The UI labels them as saved for a later phase.
   - Finance and peptide workspaces default to local-only data with cloud AI off.

5. **Chats are separated by workspace in the browser.**
   - The conversation history key is scoped by person and workspace.
   - Server-side conversation storage comes in Phase 2.

6. **The intelligence core is drawn with Canvas 2D, not react-three-fiber.**
   - It is a rotating sphere of points with orbital rings, in six states: idle, listening, thinking, speaking, approval and error.
   - It adds no dependency.
   - It pauses when the tab is hidden, and draws a still frame when the user prefers reduced motion.
   - A WebGL version can replace it later behind the same component.

7. **The new shell lives in `frontend/src/os/`** and replaces the upstream `Layout`.
   - Upstream pages are reused inside it.
   - Its palette overrides both upstream token sets from one file (`os/theme.css`) via `:root.dark`, so upstream CSS is untouched.
   - Dark mode is the default.

8. **Upstream analytics stay off.** A server started with `OPENJARVIS_DISABLE_ANALYTICS=1` now also suppresses the first-run sharing and giveaway dialog (ADR 0002).

## Consequences

- Isolation is enforced by the API for workspace data, settings and membership.
- Upstream stores are not workspace-aware yet: agents, memory, approvals, traces and connectors. They remain shared on one server until the Phase 2 storage work.
- The upstream chat side panel still shows its savings leaderboard and cloud cost comparison. It will be restyled or replaced when chat is reworked.
- Below the `md` breakpoint, the rail is hidden and there is no mobile navigation yet.
