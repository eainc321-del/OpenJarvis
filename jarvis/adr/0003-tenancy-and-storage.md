# ADR 0003: Tenancy model and storage

- **Status:** Decided for family scale by ADR 0021 (per-workspace folders, membership enforced at one gate, isolation tests). Postgres with RLS stays the path for many organisations.
- **Date:** 2026-12-17
- **Depends on:** master plan decisions 1 (deployment) and 2 (who the users are)

## Context

Every OpenJarvis store is a global SQLite file under `~/.openjarvis`. That is about 12 databases: sessions, agents, approvals, scheduler, memory, knowledge, traces and others. No table has a user or workspace column. The server holds one global engine, agent set and memory. We need several businesses (workspaces), each with several users, fully isolated from each other.

## Options

| Option | Isolation | Effort | Notes |
|---|---|---|---|
| A. One OpenJarvis process + data folder per workspace | Strong (separate files and processes) | Low | Path logic already supports `OPENJARVIS_HOME`. Poor fit for cross-workspace features and many users; many processes. |
| B. Shared Postgres + pgvector, `workspace_id` on every row, row-level security (RLS) | Strong if RLS is enforced and tested | Medium–high | One service, standard tooling, cross-workspace features possible with explicit links. |
| C. Database-per-workspace in Postgres | Very strong | High operational cost | Overkill at our scale. |

## Proposed decision

- **Hosted mode: option B.** Postgres 16+ with pgvector. Every tenant-owned table gets `workspace_id NOT NULL` with RLS policies keyed on a per-transaction setting (`SET LOCAL app.workspace_id`). The application connects as a role that cannot bypass RLS. Object storage paths are prefixed by organization and workspace.
- **Local mode: option A** stays available for single-user desktop use, with no sign-in.
- A storage interface in `src/openjarvis/platform/storage/` hides which mode is in use, so agents and tools are written once.
- An isolation test suite in CI proves that no API route, WebSocket event, search, memory lookup or agent tool returns another workspace's data.

## Consequences

- The existing SQLite stores are wrapped rather than rewritten. Postgres implementations are added store by store (sessions first, traces last).
- Any query that runs without a workspace context fails closed (sees no rows).
- Adds Postgres (and later Redis) to hosted deployments.
