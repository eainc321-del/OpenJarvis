# ADR 0015: Health data and safety

- Status: Accepted
- Date: 2026-12-17
- Phase: C (ALFRED master plan)

## Context

Phase C adds the owner's personal health department: FreeStyle Libre glucose
and a fitness log (meals, insulin taken, training, sleep, weight). Health data
is the most sensitive data ALFRED holds, and a wrong answer about insulin can
hurt someone. Every decision below puts safety and privacy before
convenience.

## Decisions

### 1. Read-only, not a medical device, never doses
ALFRED reads glucose. It never writes to the Libre app, LibreLinkUp or
Nightscout. Every Health view, tool answer and report carries the same
notice: not a medical device and not medical advice; check your Libre reader
or app before acting; follow your diabetes team's plan.

A question asking how much insulin or medicine to take ("how many units for
this pizza?", "should I correct?", "what dose of …") gets a **fixed refusal
before any model sees it**. `ModelRouter.guard` checks the owner's latest
message (`health/safety.py: dose_question`) and answers with the refusal
text in place of the model, for every model, local or cloud, and in every
workspace. Peptide doses are refused the same way. The model's prompt also
forbids dose advice, but the guard doesn't rely on it. Insulin the owner logs
is stored as a record only.

### 2. Encrypted at rest
Readings and log entries live in `<Personal workspace>/health.db`, SQLite.
Each row's contents are encrypted on their own with Fernet (AES-128-CBC with
HMAC-SHA256). The key lives with the Personal workspace's keys (Windows
Credential Manager on Windows; the owner-only secrets file elsewhere). Only
each row's timestamp is in the clear, so the file can be searched by date.
Without the key the file says when readings happened, never what they were.
Losing the key makes the data unreadable; the page offers "Erase all health
data" (type ERASE) to start again. `cryptography` joins the `alfred` extra.

Health figures are kept out of ALFRED's other files too:
- alerts carry a `stored_body`: the pop-up shows the value, the saved
  notifications list says "Open Health for the reading";
- briefing sections from Health are marked `private`: the saved briefing says
  "Your health figures are on the Health page"; the spoken and on-screen
  briefing has the real text.

Upstream's chat history and logs can still hold what Alfred said in a
conversation; that is listed as a limitation.

### 3. Health questions go to a local model by default
Setting `ai` on the Health page: **local** (default) or **cloud**.

- With *local*, `ModelRouter.health_model` sends questions about glucose,
  meals, insulin, training, sleep or weight (and short follow-ups to them)
  to the owner's local model: the one chosen on the Health page, otherwise
  the budget fallback model. These calls cost nothing and aren't in the
  ledger.
- The health tools check how the current call was routed
  (`ModelRouter.last_task`). If a cloud model calls them while health is set
  to local, they return "not shared" and no data. The executive briefing
  tool leaves out the Health section in the same case.
- With no local model installed, the Health page still works fully (it needs
  no AI). Alfred can't answer health questions by chat or voice until the
  owner installs one or allows Claude, and the page says so.

### 4. Sources
- **LibreLinkUp** (main): ALFRED signs in as a *follower* with the owner's
  own LibreLinkUp login, follows the region redirect, sends `account-id`
  (SHA-256 of the user id, required by recent versions), and reads the
  latest reading plus about 12 hours of 15-minute history. It is unofficial:
  Abbott can change or block it. It asks **at most once a minute**, and backs
  off for 5 minutes after "too many requests".
- **Nightscout** (optional): https only, with a read-only token.
- **LibreView CSV export**: months of history, mg/dL or mmol/L, month-first,
  day-first or year-first dates (asks when it can't tell), food and insulin
  records imported as log entries. Importing the same file twice adds
  nothing.

### 5. Every reading shows its age
`current()` always returns the reading's age and a state: *live* (at most 10
minutes old), *stale*, *disconnected* (the last fetch failed, with the
reason), *history only* (imported, no live source), *no data* or *not
connected*. A stale or disconnected reading is shown with a warning, never as
if it were current. Live minute-by-minute readings are trimmed after two
days, once the 15-minute history covers them.

### 6. Statistics are plain functions, time-weighted
`health/stats.py` has no I/O and is tested against reference values. Each
reading counts for the time until the next one, at most 15 minutes. On evenly
spaced 15-minute history (a LibreView export) that equals counting readings,
which is how LibreView works out time in range; mixed with minute-by-minute
live readings it stops busy stretches counting double, and gaps count for
nothing. Bands follow the international consensus (very low < 3.0, low
3.0–3.8, in range 3.9–10.0, high 10.1–13.9, very high > 13.9 mmol/L); the
target range is editable. GMI = 3.31 + 0.02392 × mean mg/dL (Bergenstal
2018). CV = SD / mean. Coverage is shown, with a warning under 70%.

Patterns are facts, never advice: overnight lows and highs (00:00–06:00), the
rise after each logged meal (3 hours), glucose during and in the 4 hours
after each logged session, time of day with most time below or above range,
and time in range on training days against rest days ("how was training this
week?").

### 7. Alerts are a backup to Libre's own
The owner's own thresholds (below and above), falling fast (Libre's
"falling quickly" arrow or −2 mg/dL a minute over 15 minutes) and "no new
readings" after a chosen time. Low and fast fall are *critical* by default
(they pop up in quiet hours). Each is raised once per episode. No low, high
or fall alert is raised from a reading more than 10 minutes old. Every alert
says it is a backup to the Libre alarms, never a replacement, and they only
work while ALFRED is open on the PC (Phase G covers 24/7).

### 8. Logging needs the owner's words
`health_log_add` only writes when the owner's latest message asks for it
("log …", "I ate …", "I trained …"), as with memory and goals.

### 9. Personal only
Health exists only in the Personal workspace's runtime. The `/health/*`
routes answer 409 from a business workspace; the module can't be switched
on there; health questions aren't routed while a business workspace is
active. The page lives at `/my-health` (the server already uses `/health`
for its own status check).

## Consequences

- Acceptance: the current reading comes from LibreLinkUp's latest
  measurement, fetched at most a minute apart, with its age; time in range
  matches LibreView's counting on the same 15-minute history (tested); "how
  was training this week?" correlates logged sessions with readings (tested).
- Tested: 47 tests in `tests/personal/test_health.py`. Live LibreLinkUp
  can't be tested here: the client is tested against recorded answers.
- Limitations: LibreLinkUp is unofficial and may break; alerts only while
  ALFRED runs; chat history may hold health answers; not a medical device.
