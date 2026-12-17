# ADR 0002: External analytics locked off for business deployments

- **Status:** Accepted (Phase 0, implemented)
- **Date:** 2026-12-17

## Context

Upstream OpenJarvis can send opt-in usage analytics to the OpenJarvis team's PostHog project. This covers the backend, the web/desktop app and the installer, plus an optional savings leaderboard in Supabase.

Every path is already off until a user consents. In a multi-user business deployment, however, any one user could opt the whole installation in, and new users are shown a consent dialog. Business tenants (including regulated finance and peptide workspaces) must not have that option.

## Decision

- Add one deployment-wide kill switch, `OPENJARVIS_DISABLE_ANALYTICS=1`. The cross-tool convention `DO_NOT_TRACK=1` is also honoured; accepted true values are `1`, `true`, `yes` and `on`. When set:
  - The backend never starts the analytics client, whatever the config says.
  - `GET /v1/analytics/identity` reports `locked: true` and `choice_recorded: true`, so clients skip the consent dialog.
  - `POST /v1/analytics/preference` refuses opt-in with `403`. Opting out still works.
  - `jarvis init` records analytics as off without prompting.
  - The installer skips its prompt and sends no install beacons.
- Add a matching frontend build flag, `VITE_OPENJARVIS_DISABLE_ANALYTICS=1`, which hides the consent dialog and never initialises PostHog.
- All hosted and business deployments set both. Local telemetry (energy, latency and cost metrics stored on the machine) is unaffected and stays on.

## Consequences

- No usage data leaves a business deployment through OpenJarvis analytics.
- The savings leaderboard is already disabled unless the frontend is built with a Supabase key; our builds will not set one.
- Upstream behaviour is unchanged when neither variable is set, so the change is suitable to offer upstream.
