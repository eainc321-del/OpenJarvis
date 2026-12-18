# ALFRED: fork workspace

This folder holds the planning and decision records for turning this fork of
OpenJarvis into a multi-user, multi-workspace AI operating system.

| Document | Purpose |
|---|---|
| [`../ALFRED_MASTER_PLAN.md`](../ALFRED_MASTER_PLAN.md) | **Primary plan:** ALFRED vision, status, integrations, phased roadmap |
| [`../JARVIS_MASTER_PLAN.md`](../JARVIS_MASTER_PLAN.md) | Original architecture audit of OpenJarvis (reference) |
| [`UPSTREAM_SYNC.md`](UPSTREAM_SYNC.md) | How this fork stays mergeable with `open-jarvis/OpenJarvis` |
| [`HOME_SETUP.md`](HOME_SETUP.md) | Checklist for setting up the owner's own Alfred and Shopify store at home |
| [`PERSONAL_PLAN.md`](PERSONAL_PLAN.md) | The owner's personal modules: dropshipping, research, social, markets, glucose |
| [`BASELINE.md`](BASELINE.md) | Test and CI baseline recorded in Phase 0 |
| [`adr/`](adr/) | Architecture decision records (ADRs) |

## Decision records

| ADR | Title | Status |
|---|---|---|
| [0001](adr/0001-fork-and-upstream-strategy.md) | Fork layout and upstream strategy | Accepted |
| [0002](adr/0002-external-analytics-off-for-business-deployments.md) | External analytics locked off for business deployments | Accepted |
| [0003](adr/0003-tenancy-and-storage.md) | Tenancy model and storage | Proposed |
| [0004](adr/0004-identity-provider.md) | Identity provider | Proposed: needs owner decision |
| [0005](adr/0005-realtime-voice-transport.md) | Real-time voice transport | Proposed |
| [0006](adr/0006-background-job-queue.md) | Background job queue | Proposed |
| [0007](adr/0007-phase-1-shell-accounts-and-workspaces.md) | Phase 1 shell, accounts and workspaces | Superseded in part by 0008 |
| [0008](adr/0008-one-private-install-per-person.md) | One private install per person | Accepted |
| [0009](adr/0009-voice-conversation-v1.md) | Voice conversation, first version | Accepted |
| [0010](adr/0010-hey-alfred-wake-word.md) | "Hey Alfred" wake word on Windows | Accepted |
| [0011](adr/0011-modules-and-store.md) | Modules, approvals inbox, and the Store (Shopify) | Accepted |
| [0012](adr/0012-markets-module.md) | Markets module: stock and crypto research | Accepted |
| [0013](adr/0013-workspaces-notifications-integrations.md) | Workspaces in one install, notifications, integrations and safer keys | Accepted |
| [0014](adr/0014-executive-memory-routing.md) | Executive layer (plan, goals, briefings, recommendations), memory, model routing and budgets, read-only calendar | Accepted |
| [0015](adr/0015-health-data-and-safety.md) | Personal health: read-only glucose (LibreLinkUp, Nightscout, LibreView CSV), encrypted at rest, local model by default, no dose advice | Accepted |
| [0016](adr/0016-email-and-multi-store.md) | Email through an app password (read-only, encrypted, untrusted, draft check, automation levels) and several stores with net profit | Accepted |
| [0017](adr/0017-operations-api.md) | Operations: a read-only API into a business's own system (`OPS_API.md`) | Accepted |

**Status meanings:**
- *Proposed:* the recommended direction, not yet approved.
- *Accepted:* approved, and binding for new work.
- *Superseded:* replaced by a later ADR, which is linked.

ADRs are short and never edited after acceptance except to mark them superseded.
