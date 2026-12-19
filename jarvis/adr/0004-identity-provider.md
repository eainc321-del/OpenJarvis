# ADR 0004: Identity provider

- **Status:** Decided by ADR 0021: standard OpenID Connect, Google by default, any provider by changing the issuer.
- **Date:** 2026-12-17

## Context

OpenJarvis has no user accounts. The API is protected by one shared bearer key. Multi-user workspaces need sign-in, sessions, roles (owner, admin, operator, viewer, auditor) and strong authentication for owners and admins.

## Options

| Option | Pros | Cons |
|---|---|---|
| Managed: Clerk / WorkOS / Supabase Auth | Fast to integrate; passkeys and MFA included; hosted user management | Monthly cost at scale; external dependency; user records held by a vendor |
| Self-hosted: Keycloak / Authentik | Full control; no per-user fees; can run beside the app | We operate, patch and back it up; more setup |
| Build our own | No dependency | Security-critical code we would have to get right; not recommended |

## Proposed decision

- **Start with a managed provider** for speed and built-in passkeys/MFA.
- Keep the integration behind a small `platform/auth` interface (OIDC tokens validated on the gateway), so moving to Keycloak later changes configuration, not application code.
- Require passkeys or TOTP for workspace owners and admins.
- Machine-to-machine access keeps bearer API keys, but each key is scoped to one workspace and has an expiry.
- The desktop app signs in with the OAuth device flow when connected to a hosted deployment. It keeps the current no-sign-in behaviour in local mode.

## Open question for the owner

Which provider: Clerk, WorkOS, Supabase Auth, or self-hosted Keycloak/Authentik?
