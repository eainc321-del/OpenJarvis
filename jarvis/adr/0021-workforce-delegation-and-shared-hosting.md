# ADR 0021: Workforce, delegation, business templates and a shared hosted ALFRED

- Status: Accepted
- Date: 2026-12-19
- Phase: H (ALFRED master plan)
- Decides: ADR 0003 (tenancy and storage) and ADR 0004 (identity provider) for
  family scale; revisits ADR 0006 (background jobs) for a shared server

## Context

Phase H asks for a page showing each department agent (role, tools,
permissions, budget, history, logs, performance), renaming and personalising
them, ALFRED handing work to them, business workspaces for containers, online
finance, education and research peptides, and a hosted mode so the owner can
share business workspaces with family: sign-in, roles, audit and backups.

The owner's rules still hold: nothing paid without approval, no keys in logs,
health stays on the owner's PC, changes go through approvals.

## Decisions

### 1. Departments are views over the module tools
Each module is a department (`modules/workforce.py`): Store manager, Inbox
manager, Operations analyst, Market researcher, Health monitor, Chat analyst,
Content producer, with ALFRED as chief of staff. A department's tools are
exactly its module's tools (`ModuleRuntime.tool_groups()`), so permissions
can't drift from what the code allows. Each has written duties and three
permission lists (on its own, asks first, never). The owner can give it a
name, colour, note and monthly AI budget, and stop ALFRED handing it work.
Every tool call is logged per agent (tool, ok, error, time, chat or
delegated); performance is computed from that log, the approvals inbox and
the cost ledger over 30 days.

### 2. Delegation runs in the caller's thread, with only that department's tools
`workforce_delegate` (only offered when the workspace has a team) runs a
short loop (at most 6 steps) with the department's own tools and a system
prompt built from its role, permissions and the owner's note. Tool output
is checked by the injection scanner. Tools run directly in the same thread,
not on the tool executor's worker threads, so the cost ledger can tell which
agent spent what (a context variable). A department over its budget, switched
off, or not connected is refused with a reason. It starts from the server's
own model, as chat does; the router only switches between cloud models when
that is a cloud model. Changes still go through Approvals.

### 3. Templates are starting points, not new code
A template (`modules/templates.py`) switches on modules that fit and gives
each department a starting note. The finance template is for education only
(no advice). The research-peptides template adds the rules check and a named
reviewer for every post, and no dosing or human-use claims. Notes the owner
already wrote are kept.

### 4. Sharing is a second, hosted ALFRED; the PC stays private
The owner's PC install is unchanged: bound to 127.0.0.1, no sign-in. Hosted
mode (`ALFRED_HOSTED=1`, `modules/hosted.py`) is a separate install on a
server the owner rents, for business workspaces only. The Personal workspace
is never visible there, and health routes, the wake word and pop-ups don't
exist there, even for the owner. If any hosted setting is missing, the
server refuses to start rather than run without sign-in.

### 5. Sign-in: standard OpenID Connect, Google by default (ADR 0004)
Authorization code with PKCE and a nonce; the ID token's RS256 signature is
checked against the provider's published keys (refetched once when a key id
is unknown, at most once a minute), and its issuer, audience, expiry, nonce
and verified email. Any standard provider works by changing the issuer, so
a managed or self-hosted provider can replace Google with no code change.
Only invited emails get in. Sessions are random ids in an HttpOnly,
SameSite=Lax, Secure cookie, stored on the server only as a hash, for 7
days; signing out ends the session on the server, and removing someone
from their last workspace ends all their sessions. Changes from another
site's page are refused by an Origin check.

### 6. Roles per workspace, checked at one gate
Owner (from the server's settings), admin, operator, viewer, auditor
(ADR 0007). One ASGI gate decides every API request before any route runs:
a fixed table maps each route to the least role it needs (reads: viewer;
work such as approvals, tasks and chat: operator; settings, keys,
connections and people: admin; install-wide settings: owner; health:
nobody). Admins add operators, viewers and auditors; only the owner adds
admins. Each person picks their own active workspace; the list, approvals,
alerts and notifications they get are filtered to their workspaces, and a
workspace they aren't in answers 404.

### 7. Storage stays per-workspace folders (ADR 0003)
ADR 0003 proposed Postgres with row-level security. At family scale (a few
people, a handful of workspaces) ALFRED keeps its per-workspace folders and
enforces membership at the gate, proven by isolation tests (another
workspace's approvals, notifications and settings can't be listed or
changed). Postgres and RLS remain the path if the hosted ALFRED ever serves
many organisations.

### 8. One chat at a time on a shared server (ADR 0006)
The assistant's tools follow the active workspace. On a shared server a
chat holds a lock while it answers, with the tools pointed at the asker's
workspace, so two people never mix workspaces. Others wait a moment.

### 9. Audit and encrypted backups
Every change, every refused change, and sign-ins are written to an audit log
(who, when, workspace, method, route, status). Request bodies are never
logged. The owner reads all of it; admins and auditors read their
workspaces'. Backups are one Fernet-encrypted archive of the data folder
(the newest 14 kept); restore only unpacks plain files into an empty folder.

## Consequences

- A shared ALFRED costs money (a small server, about $5 to $25 a month) and
  needs the owner's own Google sign-in client. Nothing is deployed for them;
  the steps are in `deploy/hosted/README.md`.
- Chat history stays in each person's browser. Notification read marks are
  shared within a workspace.
- The workforce page and delegation work the same on the PC and the server.
