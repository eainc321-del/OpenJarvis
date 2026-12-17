# ADR 0013: Workspaces in one install, notifications, integrations and safer keys

Status: Accepted (2026-12-17)

## Context

ALFRED Phase A (ALFRED_MASTER_PLAN.md, section 10). The owner runs a personal life and more than one business from one PC. ADR 0008 keeps one private install per person. Inside that install, business data must stay apart from private data (health, money), and each business from the others. The owner also asked for honest status lights, one place for every alert with quiet hours, richer approvals, and keys kept out of plain files.

## Decision

### Workspaces inside one install

- **Personal** always exists and can't be deleted. It's private and holds the personal modules (Markets, later Health).
- The owner adds **business workspaces** (up to 20), each named after a business.
- Each workspace has its own folder, `<home>/workspaces/<id>/`, containing:
  - `modules.json`: which modules are on, and their settings;
  - `approvals.json`: its inbox and history;
  - its own keys (see "Keys" below).
- `workspaces.json` records the list, the active workspace and the daily briefing time.
- **Module scope.**
  - Store and Research are business-only.
  - Markets and Blood sugar are Personal-only.
  - Social media can be in either.
  - Turning a module on in the wrong kind of workspace is refused, with the reason.
- **ALFRED works in one workspace at a time.** His tools and prompt come from the active workspace only, so a business conversation can't call a Personal tool. The prompt names the workspace.
- **What gathers from every workspace:**
  - briefings, with each business labelled by name;
  - alerts, whose ids are prefixed `ws:<id>:` and which carry `workspace_name`;
  - the approvals inbox, where each item shows its workspace.
  - Approving an item runs it with the handlers of the workspace it came from.
- **Upgrading an older install.**
  - The first start creates Personal.
  - If the old install had a Store set up, it becomes a business workspace named after the shop, with its keys and approvals, and is made active.
  - Markets settings and the Finnhub key move to Personal.
  - Old files are kept as `*.json.pre-workspaces`.
- **Switcher.** It sits at the top of the rail. Pages reload their data when the workspace changes. Settings → Workspaces creates, renames and deletes business workspaces. Deleting one removes its folder and its keys, and doesn't touch the shop.

### Approvals

- Each inbox registers its own handlers (`queue.register(kind, run, editable, describe)`). This replaces the global executor table.
- A proposal carries:
  - why ALFRED suggests it;
  - the expected result;
  - the risks;
  - the cost;
  - whether it can be undone, and how.
- **Change before approving.**
  - Only the fields a handler marks as editable can be changed: price; discount code and percentage; tracking number and carrier; stock quantity.
  - Each field is checked by type and range.
  - Every change is recorded as an edit note.
  - The proposal's wording is rebuilt from the new values, so the card never shows the old figure.
- **Put off for later:** in an hour, tomorrow at 9am, or next week (at most 30 days). A postponed item comes back to the inbox with a fresh week before it lapses.

### Notifications centre

`<home>/notifications.json` records every alert ALFRED raises, from every workspace.

| Priority | What happens |
|---|---|
| critical | Pops up even in quiet hours and over the daily limit |
| high, medium | Pops up |
| info | Listed only |
| daily, weekly | Kept for the briefings |
| off | Not recorded |

- The owner picks a priority for each category: approvals, daily briefing, late orders, returns, low stock, price alerts and big moves.
- **Quiet hours** hold non-critical pop-ups. They stay listed and pop up afterwards.
- **Daily pop-up limit:** 20 by default.
- The same alert pops up at most once a day.
- "N waiting for your approval" is marked read once nothing waits.
- **Where it shows:** a bell in the top bar with the unread count, and Inbox → Notifications.

### Integrations page

`modules/integrations.py` holds a catalogue of capability records taken from master plan section 6: what each service reads and changes, how you sign in, and its cost and limits.

**How the light is set.**
- Every CoinGecko, Finnhub and Shopify call reports its result to an in-memory health book.
- The light shows the last real result:

| Light | Meaning |
|---|---|
| connected | The last real call worked |
| configured | Set up, but not called yet since ALFRED started |
| limited | The service said "too many requests" |
| auth_required | The service refused the key |
| disconnected | The service couldn't be reached, or the module is off |
| error | Any other error |
| config_required | Needs a key or a connection first |
| planned | Not built yet; the phase is named |

**Rules.**
- Green only after a real call worked.
- Claude and ElevenLabs show only whether a key is set; checking them would cost money.
- "Check" makes one read-only call: shop info, a coin search, or one quote.
- The page says plainly that monitoring happens only while ALFRED runs on the PC.
- Keys never appear in the page or the API.

### Core states

The intelligence core now also shows:
- **researching:** look-up tools are running;
- **executing:** a tool that prepares or changes something is running;
- **done:** about 2.5 seconds after a reply;
- **offline:** the server can't be reached; previously this showed as error.

While idle with approvals pending, the core shows **approval**. Voice conversations still report their own states.

### Keys

- `personal/secrets.py` (`SecretBox`) stores keys in the operating system's credential store when there is one: Windows Credential Manager, or the macOS Keychain. It uses the `keyring` package from the new `alfred` extra, which the Windows installer adds.
  - Each key is read back after it's written, to check it stored.
  - Keys found in the old file move into the credential store.
  - The file then lists only their names.
- Without a credential store (Linux, or `OPENJARVIS_SECRETS=file`), keys stay in a file only the owner can read (0600), as before.
- Each workspace has its own service name, `ALFRED/<id>`, so workspaces' keys never mix.

### CI secret scan

`.github/workflows/secret-scan.yml` runs gitleaks (version and checksum pinned) on every push and pull request:
- over every commit;
- over the current files.

`.gitleaks.toml` allows only upstream test files and docs that hold deliberately fake keys. A planted Shopify token was caught in a local test.

## Consequences

- One install serves the owner's private life and several businesses with no data crossing between them.
- **Still one person per install** (ADR 0008).
- **Nothing runs while the PC is off.** Phase G covers that.
- The "syncing" light from the plan isn't used yet, because nothing syncs in the background.
- Each workspace's logs are its approvals history. A separate activity log per workspace comes with the executive layer (Phase B).
- A Linux install keeps keys in the 0600 file.
- **Upstream file changed:** `frontend/src/components/ApprovalBell.tsx` now hides itself when no agent tool call waits. See UPSTREAM_SYNC.md.
