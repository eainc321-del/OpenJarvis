# ADR 0020: Background checks, phone notifications and an optional cloud worker

- Status: Accepted
- Date: 2026-12-19
- Phase: G (ALFRED master plan)
- Revisits: ADR 0006 (background job queue)

## Context

Until Phase G, ALFRED only checked shops, email, markets and glucose when
the app window asked (once a minute while open). Phase G asks for checks
that run on their own schedule, a daily limit per check, an integration
health monitor, new triggers (order spike, new supplier quote, watchlist
news, glucose patterns), alerts on the phone, and an optional server that
keeps chosen checks running while the PC is off.

The owner's rules: nothing paid without approval, no keys in logs, health
stays local unless chosen, and only the integrations the owner picks may
move.

## Decisions

### 1. An in-process scheduler, not Redis and arq
ADR 0006 planned Redis + arq. One person's checks are a handful of small
read-only calls a minute, so a thread inside the server (`monitor.py`,
every 20 seconds) runs them. Each check has its own interval and daily
limit, a run log (when, how long, found, error) and can be run by hand.
No extra service to install on a Windows PC. ADR 0006 is revisited in
Phase H, when several people share one server.

### 2. Integration health from the calls already made
The "Service health" check makes no calls of its own. It reads the result
of the real calls (the same lights as the Integrations page) and raises an
alert after two failures in a row, and another when the service is back.
Rate limits don't raise alerts.

### 3. Phone notifications through ntfy
ntfy is free, open source and self-hostable; ntfy.sh is the default.
ALFRED makes a random topic (`alfred-` plus 18 random bytes) kept with the
keys, not in settings. By default a message says only what kind of alert
it is ("Store alert. Open ALFRED for details."). Full detail is a choice.
Health and private alerts are always short. By default messages go only
when the owner is away (the window hasn't been in view for 3 minutes).
At most five per round; the rest are summed up.

### 4. The cloud worker is the same code, headless
`python -m openjarvis.modules.worker serve` runs the same services and
monitor with no chat, no approvals and no AI keys. It can't send email,
change a shop or approve anything. Docker files (`deploy/worker/`) put
Caddy in front for HTTPS.

### 5. Pairing and encryption
The worker makes a random pairing code on first start. The code is never
written to a log; the owner shows it with the worker's `code` command.
HKDF-SHA256 turns it into a bearer token and a Fernet key; every request
and answer body is sealed, so a proxy in front of the worker can't read
settings or keys. On the worker, keys are kept in a file encrypted with
`ALFRED_WORKER_KEY`, which only the owner holds.

### 6. Only what the owner ticks moves
Per workspace, the owner ticks modules the worker can run: shops, email,
business system, markets, glucose. Only those modules' settings and their
own keys move. AI keys and the local encryption keys never do. Glucose
needs a separate yes. Unlinking tells the worker to delete everything but
its pairing code.

### 7. One alert, one ping
While the worker is reachable (heard from within 15 minutes), the PC
doesn't push alerts for modules the worker covers. When the PC comes back,
it brings in the worker's alerts without popping them up again. If the
worker goes quiet, the PC takes over. Integrations shows "Checked 24/7"
or "Checked while ALFRED runs on this PC" for each service.

## Consequences

- Phone alerts are free (ntfy.sh). Anyone who knows the topic can read the
  messages, so messages are short by default.
- The worker costs money (about $5 to $25 a month for a small server) and
  is **not deployed**: renting one needs the owner's approval and account.
- Docker Hub rate-limited the build in development, so the image was
  checked by running the same command outside Docker, not by a full image
  build.
- Briefings, reminders and approvals stay on the PC.
