# ADR 0014: Executive layer, memory and model routing

- Status: Accepted
- Date: 2026-12-17
- Phase: B (ALFRED master plan)

## Context

Phase B makes ALFRED a chief of staff over the departments that exist (store,
markets, calendar): goals, a daily plan, briefings, recommendations in a fixed
format, a memory the owner controls, and spending under control with model
routing and budgets.

## Decisions

### 1. Plans and briefings come from fixed rules, not the model
`modules/executive/plan.py` gathers candidate items (calendar events, goals,
late orders, approvals, returns, orders to ship, low stock, price alerts) and
ranks them with a fixed score table. Each item carries its reason, its source
("Shopify (Alfred Demo Store), checked 21:31", "Google Calendar", "Your goals")
and a basis: **checked fact** or **assumption** (for example "a weekly goal
suggested for today"). The model only reads the plan out, via the
`executive_today_plan` tool. Reasons: the same inputs always give the same
plan, it costs nothing, and the model can't make up figures.

The day's plan is saved (`<home>/executive/plans/<date>.json`). When it's
worked out again, the difference is recorded with a reason ("You marked it
done", "It's no longer true when checked again") and shown on the page and
in the spoken answer, instead of silently replacing the morning's plan.

Briefings (morning, evening, weekly) are built from each department's
section, with the source of each, and kept for 90 days. Morning uses the
existing briefing time; evening defaults to 18:00; the weekly review comes on
a chosen day at the evening time. Each one pops up once.

### 2. Scope follows the workspaces of ADR 0013
Personal sees every workspace's goals and departments plus the calendar. A
business workspace sees only its own goals, plan and memory. Briefings cover
everything, so they are given in Personal. Deleting a workspace deletes its
goals, memory and recommendations.

### 3. ALFRED's own memory, not upstream's automatic one
Upstream's memory service extracts facts from every exchange with an extra
model call (cost), keeps one store for everything (not per workspace) and has
no per-item edit or delete. ALFRED keeps its own `memory.json` per workspace:

- saved **only when the owner asks**: `memory_remember` checks the owner's
  own latest words ("remember", "note that"…), so text Alfred reads can't
  plant memories; goal and forget tools are checked the same way;
- **refuses secrets**: upstream's `SecretScanner`, the PII scanner's card,
  SSN and IBAN patterns, plus Shopify `shp*_` tokens, long key-like strings
  and "password is …";
- search, edit, pin, real deletion, "delete all"; source and timestamps shown;
- the decisions log is memory items of kind *decision* plus every approval
  answered in the workspace;
- up to 40 items (3,000 characters) go into the system prompt.

### 4. Recommendations have one shape
`executive_recommend` requires action, reasoning and evidence (each with its
source); benefit, risks, cost, time, urgency, confidence, alternatives, what
needs approval and next steps are fields too, and assumptions are kept apart
from evidence. The owner marks one taken or dismissed. Marking one taken does
nothing by itself: actions still go through the Approvals inbox.

### 5. Model router and budgets wrap the engine object in place
`modules/model_router.py` patches `generate`, `stream` and `stream_full` on
the server's engine object itself (and the agent's, if different), so the
engine keeps its type (the server checks `isinstance` on it) and adding a
cloud key later keeps the routing.

- Only Claude models are routed: short greetings to the Haiku-class model,
  ordinary chat and tools to Sonnet-class, research and strategy (keywords or
  upstream's complexity score) to Opus-class. The owner picks the three, or
  turns routing off.
- Every cloud call is written to `<home>/usage/YYYY-MM.jsonl` with model,
  task, tokens and cost from upstream's price table. Streamed Claude replies
  don't report tokens, so they're estimated from text length and marked.
- Daily ($3) and monthly ($40) limits by default. At 80% a notification
  warns; at 100% calls go to the local model the owner chose, or, without one,
  stop with a plain message until the owner allows more for today or raises
  the limit. Local calls cost nothing and aren't recorded.

### 6. Google Calendar with ALFRED's own read-only sign-in
Upstream's Google sign-in asks for calendar **write**, Gmail modify and Drive.
ALFRED asks only for `calendar.readonly`, using the owner's own free OAuth
client ("Desktop app", loopback redirect). If Google grants more than asked,
ALFRED revokes the token and refuses. The refresh token, client ID and secret
are kept with the Personal workspace's keys (Credential Manager). Events are
cached for 5 minutes and feed the plan and briefings; the Integrations light
follows real reads.

### 7. Contextual card
The Command page's right column shows the department being discussed: from
the last tool Alfred used, else words in the last request; by default the top
of today's plan.

## Consequences

- Executive tools are always given to Alfred (with a real tool-running agent),
  so chat goes through the agent; plain streaming is used only when no agent
  is configured.
- No new paid service. Calendar needs a free Google Cloud project at home.
- Health questions routing to a local model is left for phase C, when the
  Health module exists.
- Upstream's memory service stays off.
