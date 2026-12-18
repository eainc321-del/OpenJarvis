# ADR 0017: Operations: reading a business's own system

- Status: Accepted
- Date: 2026-12-18
- Phase: D (ALFRED master plan), added at the owner's request

## Context

Some businesses run on their own software (a custom web app with orders,
dispatch, stock and invoices) rather than Shopify. ALFRED should be the
intelligence layer above that system, not a second copy of it, and must not
be able to change it. Each such system is different, and this repository is
public, so nothing specific to one business may be in it.

## Decisions

### 1. A small generic contract, implemented by the business's developer
`jarvis/OPS_API.md` defines a read-only JSON API (version 1): `summary`,
`orders`, `dispatch`, `stock`, `pipeline`, `inquiries`, `alerts`,
`money/owed` and `changes`. The business's developer adds these endpoints to
their system; ALFRED adds nothing to it. Amounts are integer cents with a
currency, times are ISO 8601, field names are camelCase.

### 2. Read-only by construction
- ALFRED's client (`modules/ops/client.py`) can only send `GET`.
- The key is a **read-only** API key with scopes (`ops:read`, `money:read`,
  `cost:read`, `pii:read`) chosen by the business. Customer names, phone
  numbers and addresses are left out unless `pii:read` is granted; cost and
  margin figures unless `cost:read` is.
- No tools, routes or approvals write to the business system.

### 3. Safe connection
- HTTPS only; no user name, query or fragment in the address; the host must
  resolve to public addresses (no local network); redirects are not followed.
- The key is checked with a real `summary` call before it is saved, kept in
  the workspace's key store, and never put in an error message or log.
- A refused key (401) stops all calls until the owner reconnects; a 429 or an
  outage backs off for 30 minutes. Missing endpoints (404) or scopes (403)
  are shown as "not available yet", never as zero.

### 4. What ALFRED does with it
A snapshot every 15 minutes gives the Operations page, the briefing
section, the integration light (`ops_api`) and alerts: oversold stock, money
owed past N days (and big amounts), inquiries unanswered past N hours,
deliveries past due, runs not confirmed by a set time, and the system's own
high and medium alerts. Thresholds are settings. Alfred can answer questions
with read-only `ops_*` tools that read live.

### 5. Only real data
With no connection the page says so; there is no sample data in the app.
The tests use a fake API (`tests/personal/fake_ops_api.py`) with made-up
yards and orders.

## Consequences

- Needs the business's developer to build the endpoints (about 1–2 days of
  work against `OPS_API.md`) and issue the key.
- ALFRED shows what the system knows, as of its last check; it never edits
  orders, stock, invoices or dispatch.
- Other sources a business uses (payments, mail) connect through their own
  modules, not this API.
