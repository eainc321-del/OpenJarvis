# ADR 0011: Modules, the approvals inbox, and the Store (Shopify)

Status: Accepted (2026-12-17)

## Context

The owner's personal edition (PERSONAL_PLAN.md) adds business and personal skills to Alfred. Family installs (ADR 0008) must stay basic. The first skill is the owner's Shopify dropshipping store. Alfred must be able to answer store questions by voice, but must never change the shop without the owner's say-so.

## Decision

**Modules** (`src/openjarvis/modules/`). A catalog of modules (`registry.py`), each off by default, with its settings in `modules.json` in the config folder. Store is available now; product research, social media, stocks and crypto, and blood sugar are listed as "coming soon" and cannot be switched on. One `ModuleRuntime` per server (`runtime.py`) owns the module settings, the approvals inbox and the store service.

**Alfred's tools follow the switches.** When Store is on and connected, the runtime adds the store tools to the server's agent (both `agent._tools` and the agent executor's table) at startup and whenever the module is switched or connected; switching off removes them. Other tools are left alone. The personality prompt gains a short note about the store only while it is on, so the model uses the tools instead of guessing and says when something waits for approval. Tool use is designed for Claude; the local model still works for plain chat.

**Approvals inbox** (`approvals.py`, `approvals.json`). Tools never change the shop. A `store_propose_*` tool records a proposal (title, plain-language details, parameters); the owner approves or rejects it on the Approvals page. Only an approved item runs, through the executor its module registered for its kind. Results and failures are recorded; identical pending proposals are merged; unanswered ones expire after 7 days; 200 finished items are kept. We did not reuse upstream's SQLite approval store: it has no executors, and its bell UI is tied to upstream agents.

**Store connector** (`store/shopify.py`). Shopify Admin GraphQL API, version 2026-10, over httpx. Two ways to connect:
- the current route: an app created in the Shopify Dev Dashboard and installed on the owner's store, using the client credentials grant (client ID and secret exchanged for a 24-hour token, renewed automatically);
- an older admin custom-app token (`shpat_…`), which keeps working.

Shopify no longer lets merchants create new admin custom apps, so the guide leads with the Dev Dashboard. Access requested: read orders, products and inventory; write products (prices), discounts, and merchant-managed fulfillment orders (marking shipped). Keys live in the private secrets file (`personal-secrets.json`, owner-only permissions) and are never sent back to the browser. Details are checked with Shopify before they are saved.

**Store figures** (`store/service.py`). Sales, orders, refunds, average order and best sellers for today, yesterday, 7 or 30 days (in the shop's own time zone); orders to ship (late after 2 days); open return requests; low stock (owner's threshold, default 5); products with cost and margin. Gross profit counts only items with a cost set in Shopify and is labelled "before ads and fees". Results are cached for 60 seconds.

**Briefing and alerts.** `GET /v1/personal/briefing` gives a few spoken sentences; the app says them after the greeting on the first "Hey Alfred" of each day ("Good morning, Alex. [briefing] What can I do for you?"). `GET /v1/personal/alerts?only_new=true` returns late orders, return requests, low stock and approvals waiting, each once per server run; the app checks every minute and shows them in the app, and as a Windows pop-up when allowed and Alfred is in the background.

**Screens.** Settings → Modules; Business → Store (setup guide, then the dashboard); Business → Approvals (with a count badge). Store appears in the menu only while switched on.

## Testing

Never against the owner's real store. `tests/personal/fake_shopify.py` is a pretend shop answering Alfred's GraphQL operations by name; 32 backend tests cover the connector, connecting, switching, figures, tools, approvals and the prompt note. The full chain was checked with the real server, a stand-in AI model that calls the tools, and a browser: chat asks for a price change → it waits in Approvals → approve → the pretend shop's price changes.

## Not yet

Customer email replies, stock changes, approving by voice, a scheduled (not first-wake) briefing, WhatsApp alerts, ad spend and supplier messages.
