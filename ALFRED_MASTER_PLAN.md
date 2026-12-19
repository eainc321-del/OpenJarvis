# ALFRED Master Plan

**A.L.F.R.E.D.: Autonomous Life, Finance, Research & Executive Director.**

The primary planning document for this fork, written 2026-12-17. It replaces [`JARVIS_MASTER_PLAN.md`](JARVIS_MASTER_PLAN.md) as the plan to follow. That file stays as the original architecture audit of OpenJarvis (what the codebase contains, sections 2–3), and this plan refers to it rather than repeating it.

Related documents: [`jarvis/PERSONAL_PLAN.md`](jarvis/PERSONAL_PLAN.md) (module notes, now folded into the phases below), [`jarvis/HOME_SETUP.md`](jarvis/HOME_SETUP.md) (Windows setup), [`jarvis/adr/`](jarvis/adr/) (decision records), [`jarvis/UPSTREAM_SYNC.md`](jarvis/UPSTREAM_SYNC.md) (staying mergeable with upstream OpenJarvis).

## Contents

1. [Vision in one page](#1-vision-in-one-page)
2. [Where we are today](#2-where-we-are-today)
3. [What exists to reuse](#3-what-exists-to-reuse)
4. [Gaps against the vision](#4-gaps-against-the-vision)
5. [Conflicts with earlier decisions, and how to resolve them](#5-conflicts-with-earlier-decisions-and-how-to-resolve-them)
6. [Integration reality check](#6-integration-reality-check)
7. [Target architecture](#7-target-architecture)
8. [Security, privacy and approvals](#8-security-privacy-and-approvals)
9. [Model routing and operating costs](#9-model-routing-and-operating-costs)
10. [Phased roadmap](#10-phased-roadmap)
11. [Decisions needed from the owner](#11-decisions-needed-from-the-owner)
12. [Rules for every phase](#12-rules-for-every-phase)

---

## 1. Vision in one page

ALFRED is a proactive personal and business operating system, not a chatbot. The owner sits down, speaks to it, and hears what matters across their health, money, businesses and plans: what is happening, why it matters, what to consider, what ALFRED can do, and what needs approval.

It is organised as **departments**, each a module with its own data, tools, agent, page and briefing section:

| # | Department | Spec section |
|---|---|---|
| D1 | Personal Health (type 1 diabetes, FreeStyle Libre 3, fitness log) | 2 |
| D2 | Markets and Investments | 3 |
| D3 | Communications (email, customer service, suppliers) | 4 |
| D4 | Content Intelligence (three divisions: personal fitness brand, uncle's peptide business, dropshipping) | 5 |
| D5 | E-commerce (multiple Shopify stores) | 6 |
| D6 | WhatsApp Intelligence (partners, suppliers) | 7 |
| D7 | Executive (chief of staff: briefings, planning, recommendations) | 8 |

Supporting systems: proactive background workers (9), an AI workforce of department agents (10), workspaces and multi-user isolation (11), the interface (12), memory (13), integration management (14), security and approvals (15), cost control (16).

Hard lines that hold in every phase:
- **Health:** read-only device access; never recommend or change insulin; always show reading age; a supplement to Libre alarms, never a replacement.
- **Money:** research only; no trades, transfers or commitments without explicit approval; no guaranteed outcomes.
- **Messages and shops:** nothing is sent, published, refunded or changed without the approval rules in section 8.
- **Data:** no fabricated figures; disconnected integrations say so; external content is untrusted data.

---

## 2. Where we are today

Status after Phase H (branch `claude/tender-davinci-3kbs1l`, ADRs 0013 to 0021). Three labels are used throughout:
- **Built:** works end to end and is tested.
- **Demo:** visual or sample behaviour, not connected to real data.
- **Planned:** not started.

| Area | Status | Notes |
|---|---|---|
| Branding | Built | The app, voice and wake word are "Alfred". Internal package names stay `openjarvis` (upstream compatibility). |
| Visual shell, palette, animated core | Built | Charcoal / ice-blue / emerald design system; Canvas core with idle, listening, thinking and speaking states (ADR 0007). |
| Core states: researching, executing, awaiting approval, done, error, offline | Built | Phase A. Researching and executing are judged from the tool in use. |
| Workspaces in one install | Built | Phase A, ADR 0013. Personal (private) plus up to 20 businesses; own modules, keys and approvals each; switcher. |
| Notifications centre | Built | Phase A. Priorities per kind, quiet hours, daily pop-up limit, bell with unread count. |
| Approval center: change, put off, cost and undo | Built | Phase A. |
| Integrations page with honest status lights | Built | Phase A. Green only after a real call; planned services listed with their phase. |
| Keys in Windows Credential Manager; CI secret scan | Built | Phase A. File fallback (0600) where there's no credential store. |
| Private install per person | Built | ADR 0008. One owner per PC, data in `%USERPROFILE%\.openjarvis`. |
| Voice conversation | Built | Hands-free talk loop (ADR 0009). Butler voice through ElevenLabs **only if the owner adds a key**; local Kokoro otherwise. |
| "Hey Alfred" wake word (Windows) | Built | ADR 0010. One-click installer. |
| Claude as the default brain | Built | Used when an Anthropic key is set; local model otherwise. |
| Modules switchboard, approvals inbox, alerts, daily briefing pop-up | Built | ADR 0011. |
| E-commerce: Shopify stores | Built | Sales, orders to ship, returns, stock, margins; price, stock, discount and fulfilment changes through approvals; approve by voice. |
| Markets: watchlist, research, alerts | Built | ADR 0012. Crypto (CoinGecko, no key), stocks (Finnhub free key). Research only. |
| Markets: charts and indicators; funds, indices, commodities, currencies | Built, needs setup | Phase E, ADR 0018. Daily candles from Twelve Data (free key) and CoinGecko; SMA/EMA, RSI, MACD, volatility, turning points, checked against pandas. Indices and commodities through tracking funds, named as such. |
| Markets: company accounts, labelled news, Sharia screen, reports | Built, needs setup | Phase E, ADR 0018. SEC EDGAR (contact email). Screen criteria are the owner's and shown in full. Reports keep every fact's source and date; unmatched numbers are flagged. |
| Markets: read-only portfolio | Built | Phase E, ADR 0018. Entered by hand or CSV; priced by ALFRED; no broker or exchange connection. Exchange read-only keys planned (needs a choice of exchange). |
| Glucose, fitness log | Built, needs setup | Phase C, ADR 0015. Read-only: LibreLinkUp follower login, optional Nightscout, LibreView CSV import. Time in range, GMI, CV, patterns, training correlation, logs, reports, backup alerts. Encrypted at rest; health questions use a local model by default; no dose advice. |
| Email: sort, waiting/overdue, summaries, order-matched drafts, draft check, automation levels, supplier quotes | Built, needs setup | Phase D, ADR 0016. App password (IMAP/SMTP), read-only, encrypted at rest; sending only through approvals (level 3 only for checked delivery updates). |
| Several stores, net profit, comparison, payouts, opportunities | Built, needs setup | Phase D, ADR 0016. Ad spend entered by hand; "incomplete" when a cost is missing. Meta/TikTok ad APIs planned. |
| Operations: read-only API into a business's own system | Built, needs the business's developer | ADR 0017, `jarvis/OPS_API.md`. Today, deliveries, money owed, inquiries, stock, alerts. Nothing shown until connected. |
| WhatsApp: chat exports, what's in them, partner timeline, supplier comparison, reply drafts | Built | Phase F, ADR 0019. Exports only (`.txt`/`.zip`); ALFRED never connects to WhatsApp or sends. Encrypted at rest. Quotes, dates and waiting questions by rule; decisions, promises and disagreements by AI, kept only when quoted word for word. Quotes compared with email quotes, store price and units sold. |
| WhatsApp Business number (official API) | Planned | Later, on the owner's decision. |
| Content: brands, YouTube research, video analysis, opportunity score, scripts, rules check, library, calendar | Built, needs setup | Phase F, ADR 0019. Free YouTube key with a daily quota guard; numbers show source and date. Original scripts with a copy check. Regulated brands (research peptides) need the rules check and a named reviewer in Approvals. ALFRED never posts. |
| Content: own Instagram/TikTok insights | Built (CSV import) | Phase F. Their APIs are planned for later. |
| Content: assisted browsing of TikTok Creative Center and Meta Ad Library; a scheduler such as Buffer | Planned | Later. |
| Goals by horizon, "what should I do today?" plan with reasons and sources | Built | Phase B, ADR 0014. Ranked by fixed rules; changes explained. |
| Morning, evening and weekly briefings | Built | Phase B. Written and spoken, a section per department with its source. |
| Recommendations in the full format | Built | Phase B. Facts and assumptions kept apart. |
| Memory page and decisions log | Built | Phase B. Per workspace; saved only when asked; refuses keys and card numbers. |
| Model routing, AI budgets, cost report | Built | Phase B. Daily and monthly limits; local fallback or pause at 100%. Streamed costs are estimates. |
| Google Calendar (read-only) | Built, needs setup | Phase B. Needs the owner's own free Google OAuth client. |
| Contextual card on Command | Built | Phase B. |
| Background checks with schedules, daily limits and a run log; service health alerts | Built | Phase G, ADR 0020. In-process scheduler while ALFRED runs; Settings → Background. |
| New alerts: order spike, new supplier quote, watchlist news, glucose patterns | Built | Phase G. News follows the chosen label (confirmed only by default). |
| Phone notifications (ntfy) | Built, needs setup | Phase G. Free; private topic; short messages by default, health always short; only when away by default. |
| Cloud worker for checks with the PC off | Built, not deployed | Phase G, ADR 0020. Same code headless (`deploy/worker/`); pairing, encrypted sync of chosen modules only, glucose needs a yes. Needs a server the owner rents (~$5–25/month). |
| Workforce page: each department's role, tools, permissions, budget, performance and history; rename, colour, note | Built | Phase H, ADR 0021. Operate → Workforce. |
| Delegation: ALFRED (or you) hands a department a task | Built | Phase H. Only that department's tools; budget per agent; changes still go to Approvals. |
| Business templates: online store, containers, online finance (education only), education, research peptides | Built | Phase H. Switch modules on and give each department a starting note. |
| Shared hosted ALFRED: Google sign-in, roles per workspace, audit log, encrypted backups | Built, not deployed | Phase H, ADR 0021 (`deploy/hosted/`). Needs a server (~$5–25/month) and the owner's own Google sign-in client. Personal and health never there. |
| Windows installer and shareable zip | Built | `scripts/windows/`, `jarvis/HOME_SETUP.md`. |

Test baseline: 1,041 Python tests in the personal, server and analytics suites, 214 frontend tests, plus the upstream suite (10,239 at Phase 0, see `jarvis/BASELINE.md`).

---

## 3. What exists to reuse

OpenJarvis already provides most of the plumbing. Full audit: `JARVIS_MASTER_PLAN.md` section 2. What matters for ALFRED:

| Need | Reuse | Where |
|---|---|---|
| Agents with tools | Orchestrator, deep-research, proactive, morning-digest, operative agents; hybrid conductor (DAG of workers) | `src/openjarvis/agents/` |
| Scheduled work | `TaskScheduler` (cron, interval, one-off), `AgentScheduler`, workflow DAG engine, operators | `scheduler/`, `workflow/`, `operators/` |
| Memory | Fact extractor with trust levels and PII scan (off by default), `MEMORY.md`/`USER.md`, hybrid search (FTS5 + vectors), knowledge graph, per-source knowledge store with provenance | `memory/`, `tools/storage/`, `connectors/store.py` |
| Connectors | Gmail, Outlook, IMAP, Google Calendar/Drive/Tasks, Apple Health, Oura, Strava, Notion, RSS and more | `connectors/` |
| Channels | WhatsApp (Cloud API and Baileys), Telegram, email, Slack and 30 others | `channels/` |
| Web research | Web search providers, HTTP client, Playwright browser | `tools/` |
| MCP | Client and server; external tools wrapped as native tools | `mcp/` |
| Approvals | Our inbox with executors (ADR 0011) plus upstream approval tiers | `modules/approvals.py` |
| Secrets | Our private secrets file; upstream Fernet vault and OS keychain on desktop | `personal/store.py`, `security/` |
| Audit | Merkle-chained audit log | `security/` |
| Budgets and cost | Cost telemetry per message, `/v1/budget` | `telemetry/`, `server/` |
| Voice | STT (faster-whisper, Deepgram, OpenAI) and TTS (Kokoro, ElevenLabs, Cartesia) registries | `speech/` |

Rule: extend these; don't rebuild them. New departments are modules under `src/openjarvis/modules/` that register tools, routes, alerts and briefing sections with the existing `ModuleRuntime`.

---

## 4. Gaps against the vision

| Spec | Missing today | Size |
|---|---|---|
| 2 Health | Libre data source, glucose store, statistics (time in range, GMI, CV, patterns), log for meals, carbs, insulin, exercise, sleep and weight, health page, encryption at rest | Large |
| 3 Markets | Candles and history, indicators (SMA/EMA, RSI, MACD, support/resistance), ETFs/indices/FX/commodities, fundamentals and statements, news monitoring, opportunity reports, Sharia screening, portfolio (read-only) | Large |
| 4 Communications | Email triage and categories, order matching, draft replies with brand voice and policies, automation levels 1–3, supplier quote extraction | Large |
| 5 Content | Trend discovery by platform, metrics with sources, scoring, scripts and filming notes, content library and calendar, compliance review for peptide content | Very large; platform access is the constraint |
| 6 E-commerce | Multiple stores, net profit (fees, ads, supplier costs), payouts, traffic and conversion, opportunity detection, store comparison | Medium |
| 7 WhatsApp | Any import or reading of chats, extraction of decisions, commitments and quotes, supplier comparison | Medium–large; access is the constraint |
| 8 Executive | Goals and priorities model, morning, evening and weekly briefings across departments, recommendation format, planning horizons | Large |
| 9 Background | Durable jobs with the PC off, notification priorities, quiet hours, budgets per job, integration health monitoring | Large; needs a server |
| 10 Workforce | Department agents with roles, permissions, budgets, logs and performance; delegation from ALFRED | Medium (agents exist; the registry and UI don't) |
| 11 Workspaces | Workspaces inside an install; later, multi-user tenancy with database-level isolation | Large |
| 12 Interface | New core states, contextual panels that follow the conversation, companion mode, pages listed in spec 12 | Medium |
| 13 Memory | Memory page (search, edit, delete), decisions log, sources and timestamps on facts, "remember this" | Medium (engine exists) |
| 14 Integrations | One integrations page with honest status lights and a documented capability record per integration | Medium |
| 15 Security | Encryption at rest for health and messages, approve/reject/**modify/postpone**, approval cost and reversibility fields, retention controls, prompt-injection guards on tool results | Medium |
| 16 Costs | Model routing by task, daily/monthly/per-agent/per-workspace limits, cost reports | Medium |

---

## 5. Conflicts with earlier decisions, and how to resolve them

**1. Multi-user tenancy (spec 11) vs. one private install per person (ADR 0008).**
ADR 0008 chose separate PCs, no accounts, because the owner wanted each family member's data private and nothing shared. Spec 11 asks for shared business workspaces and backend-level tenant isolation.
*Proposal:* keep ADR 0008 for family installs. Add **workspaces inside one install** first (Phase A); the owner's own businesses are separate workspaces on their PC. When a shared workspace with an uncle is actually needed, or the PC-off background work arrives, add a **hosted mode** with Postgres row-level security and sign-in (ADRs 0003, 0004, 0006, still Proposed). Health data never goes to the hosted side unless the owner chooses it.

**2. Always-on background work (spec 9) vs. everything on the owner's PC.**
Today briefings and alerts run only while the PC is on. Continuous monitoring needs a small always-on server.
*Proposal:* Phase G adds an optional personal cloud worker (one small VPS, about $10–25/month) that holds only the integrations the owner moves there. The app shows each integration's real monitoring state ("monitored while your PC is on" vs. "monitored 24/7"), as spec 14 requires.

**3. "Do not activate paid voice services" (spec 12) vs. the Butler voice already built.**
ElevenLabs is used only when the owner pastes their own key; without it, Alfred uses the free local voice. Nothing was purchased. Voice, accent and wake word stay configurable in Assistant settings.
*Proposal:* no change. Keep it off unless a key is added.

**4. "Identify potentially undervalued companies", "recommend decisions" (spec 3, 8) vs. research-only (ADR 0012).**
*Proposal:* opportunity reports in the spec 3 format (thesis, bull/neutral/bear cases, risks, sources, uncertainty) are research the owner reads. ALFRED does not say "buy" or size positions, and it labels screens and indicators as analytical tools. Business recommendations (spec 8) are allowed and use the recommendation format in section 8.

**5. "Phase 1 underway" (spec 17).**
Phase 1 (visual shell) is complete, and the personal modules M0, M1 and M4 followed. The roadmap below starts from that point and keeps building on the same shell.

---

## 6. Integration reality check

What each integration can really do, so nothing is promised that the platform doesn't allow. Prices and limits are as understood in December 2026; check before committing.

| Integration | Official API | Auth | Read | Write | Freshness | Cost | Notes and risks |
|---|---|---|---|---|---|---|---|
| **FreeStyle Libre 3 via LibreLinkUp** | No public API. The follower app's API is undocumented | LibreLinkUp email/password of a follower account | Latest reading, trend, ~12 h graph | None (read-only by design) | About 1 min | Free | Unofficial: Abbott can change or block it. Region-specific servers. Used by many home tools (e.g. Nightscout's bridge). |
| **Nightscout** | Yes (open source, self-hosted REST API) | API secret / token | Full history, treatments | Treatments (we won't write) | 1–5 min | Hosting ~$0–12/month | Reliable long-term store; needs a bridge from LibreLinkUp. Good choice for history and 24/7. |
| **LibreView** | No public API for patients | — | Reports via website export | — | Hours | Free | Use CSV export for back-filling history only. |
| **Apple Health** | HealthKit, on-device only | iPhone app permission | Glucose (if Libre writes it), workouts, sleep, weight | — | Phone sync | Free | Needs an iPhone companion or export file; no Windows access. OpenJarvis has an Apple Health connector for exports. |
| Wearables (Oura, Strava, Garmin, Whoop) | Yes (OAuth) | OAuth | Sleep, workouts, heart rate | — | Minutes to hours | Free tiers | Oura and Strava connectors already exist upstream. |
| **CoinGecko** | Yes | None (free) or demo key | Prices, history, coin facts | — | ~1 min | Free; paid from ~$129/month | In use. Free tier: few calls a minute. |
| **Finnhub** | Yes | Free key | Quotes, profiles, metrics, analyst counts, earnings, news | — | Real-time US quotes | Free; paid from ~$50/month | In use. Free plan: no candles for many symbols, ~60 calls/min. |
| Candles, indicators, FX, indices, commodities | Twelve Data, Alpha Vantage, Polygon, FMP | Key | OHLCV history | — | 1 min–daily | Free tiers are small; ~$30–80/month for usable limits | Needed for charts and RSI/MACD. Phase E decision. |
| Fundamentals and filings | SEC EDGAR (free), FMP | None / key | Statements, filings | — | Daily | EDGAR free | EDGAR covers US companies only. |
| Sharia screening | No free authoritative API | — | Ratios from fundamentals | — | Daily | — | Compute AAOIFI-style ratios ourselves and show the criteria; let the owner pick the standard. |
| Portfolio (read-only) | Brokerage-specific; aggregators (SnapTrade, Plaid Investments); exchanges' read-only keys | OAuth / read-only key | Holdings, balances | None (read-only keys only) | Daily to minutes | Aggregators ~$0–2/user/month; exchanges free | Depends on the owner's broker. |
| **Shopify** | Yes (Admin GraphQL) | Dev Dashboard app per store | Orders, products, stock, payouts, refunds | Prices, stock, discounts, fulfilment | Real-time; webhooks | Free | In use for one store. Payouts need `read_shopify_payments_payouts`. Traffic and conversion come from ShopifyQL analytics. |
| Ad spend (Meta, TikTok) | Yes (Marketing APIs) | OAuth, app review | Spend, ROAS | (we won't write) | Hours | Free | Meta app review can take weeks. |
| **Gmail / Outlook** | Yes | OAuth | All mail, labels | Drafts, send, labels | Push (Gmail watch) or minutes | Free | Connectors exist upstream. Gmail's restricted scopes need Google verification for apps used by others; fine for the owner's own use in testing mode. |
| **WhatsApp Business Cloud API** | Yes | Meta business verification | Only messages sent to the business number **from now on** | Send (24-hour window rules; templates outside it) | Real-time webhooks | Per-conversation fees | Does **not** give personal chat history. Fits supplier chats moved to a business number. |
| WhatsApp chat export | Official app feature | — | Full history of chosen chats (.txt/.zip) | — | Manual | Free | The reliable way to analyse existing personal and partner chats. |
| WhatsApp Web automation (Baileys etc.) | No (unofficial) | QR link | Live chats | Send | Real-time | Free | Against WhatsApp's terms; ban risk. Only with the owner's explicit choice, on a non-critical number. |
| **TikTok** | Research API (academics only), Display API (own account), Content Posting API | OAuth, app review | Own videos and stats; public search is **not** available to businesses | Post to own account | — | Free | Trend discovery needs the Creative Center (website, browser-based) or a paid data provider. |
| **Instagram / Facebook** | Graph API (business/creator accounts) | OAuth, app review | Own media and insights; hashtag search (limited); Business Discovery of other business accounts' public stats | Publish to own account | Hours | Free | No access to the Reels feed or personal accounts. |
| Meta Ad Library | Yes (political ads only via API); website for all ads | Meta login | Website browsing | — | — | Free | Commercial ads only browsable on the website. |
| **YouTube** | Data API v3 | Key / OAuth | Search, video stats, trending by region | Upload to own channel | Minutes | Free quota (10k units/day) | The most open of the platforms. |
| Scheduling (Buffer, Later, etc.) | Yes | OAuth | Posts, analytics | Schedule posts | — | ~$6–15/channel/month | Avoids separate app reviews per platform. |
| Google Calendar / Drive / Sheets | Yes | OAuth | Yes | Yes | Push or minutes | Free | Connectors exist upstream. |
| Claude / OpenAI / Gemini / local | Yes | Keys | — | — | — | Usage-based | Router in section 9. |

**Consequences for the plan:**
- Health: LibreLinkUp for "now", with an optional Nightscout for history and 24/7 alerts; CSV import for the past.
- WhatsApp: start with **chat export import** (safe, complete), and add the Business Cloud API for a supplier number later.
- Content: YouTube API plus the owner's own Instagram/TikTok insights, plus **assisted browsing** (Playwright in the owner's logged-in browser, at human pace, read-only) for TikTok Creative Center and the Meta Ad Library. Every metric shows where and when it was read; nothing is estimated as a fact.

---

## 7. Target architecture

```
                ┌───────────────────────────── ALFRED app (Windows, browser) ─────────────────────────────┐
                │ Command Center · Health · Markets · Comms · WhatsApp · Content · E-commerce · Planning   │
                │ Workforce · Automations · Memory · Integrations · Approvals · Notifications · Companion  │
                └───────────────▲─────────────────────────────────────────────────────────▲───────────────┘
                                │ REST /v1/personal/*  + events WebSocket                 │ voice
┌───────────────────────────────┴──────────────── ALFRED server (owner's PC) ─────────────┴───────────────┐
│ Executive layer (D7): briefings, priorities, recommendations, delegation                                │
│ Workforce: one agent per department, with role, tools, permissions, budget, log                        │
│ Departments (modules): health · markets · comms · content · ecommerce · whatsapp                        │
│   each: data source adapters → store → analysis → tools → alerts → briefing section → page             │
│ Shared: ModuleRuntime · approvals · notifications (priority, quiet hours) · memory · router & budgets   │
│ Storage: workspace folders · encrypted health and message stores · secrets file / vault · audit log     │
└──────────────────────────────▲──────────────────────────────────────────────────────────────────────────┘
                               │ optional sync (Phase G)
                 ┌─────────────┴─────────────┐
                 │ Personal cloud worker     │ 24/7 polling and webhooks for integrations the owner moves
                 │ (small VPS)               │ there; push notifications; no health data unless chosen
                 └───────────────────────────┘
```

Principles:
- **A department is a module.** Each registers adapters, tools, routes, alerts, a briefing section, a page and an agent definition. The executive layer only reads their summaries and tools, so departments can be added one at a time.
- **Workspaces** (Phase A): a workspace is a folder under the ALFRED home with its own module settings, secrets, memory and logs. Personal departments (health, investments) live in a private workspace that business workspaces can't read. Cross-workspace reads need an explicit grant, recorded in the audit log.
- **Facts carry provenance:** source, time read, and whether verified. Briefings quote them; nothing without a source is presented as fact.
- **Approvals everywhere:** every outward action is a proposal with an executor (the ADR 0011 pattern).

---

## 8. Security, privacy and approvals

**Storage and secrets**
- Secrets: Windows Credential Manager (or the macOS Keychain) since Phase A, one service name per workspace; a 0600 file where there's no credential store.
- Health and message stores: encrypted at rest with a key held in the OS keychain (Fernet/AES-GCM; the upstream vault already has the pieces). Exports are explicit and logged.
- Server binds to `127.0.0.1` only. The hosted mode (Phase H) adds sign-in, TLS and RLS (ADRs 0003, 0004).
- Keys never reach the browser, logs or Git. CI runs a secret scan on every push (Phase A).

**Untrusted content**
- Email, WhatsApp, web pages, documents and tool results are data. They're wrapped and labelled as such in prompts; tool results can't add tools, change permissions or approve anything.
- Actions proposed while untrusted content is in context always go to the approvals inbox, even in automation level 3, unless the category is on the owner's allow-list and the content passed checks.

**Approval center (extends ADR 0011)**
- Every request shows: proposed action, reason, supporting facts with sources, expected outcome, risks, cost, and whether it can be undone.
- Actions: approve, reject, **modify** (edit the draft or parameters), **postpone** (snooze until a time).
- Always requires approval: refunds, chargebacks, legal complaints, payments and spending, price changes, regulated (peptide) marketing, investment transactions, sharing sensitive data, important settings.
- Automation level 3 applies only to categories the owner switched on, with verified data, and is logged.

**Notifications**
- Priorities: critical, high, medium, informational, daily briefing only, weekly only.
- Per-category settings, quiet hours (critical health alerts may override, the owner's choice), and a daily cap.

**Audit and retention**
- Every tool call that reads private data or acts outside is written to the Merkle-chained audit log.
- Retention per store (e.g. raw emails 90 days, summaries kept), with delete-all per department.

---

## 9. Model routing and operating costs

**Routing (Phase B)**

| Task | Default model | Why |
|---|---|---|
| Classify email, tag a chat line, extract a quote | Haiku-class model or local | Cheap, high volume |
| Chat, tool use, daily briefings | Sonnet-class model | Good tool use at moderate cost |
| Deep research, opportunity reports, weekly strategy | Opus-class model | Accuracy matters most |
| Health data | Local model by default, cloud only with the owner's opt-in | Privacy |

Prompt caching for the long system prompts; results cached per source; duplicate jobs merged.

**Budgets:** daily and monthly limits overall, per agent and per workspace; at 80% ALFRED warns, at 100% it switches to the local model and asks before continuing.

**Estimated recurring costs (owner only)**

| Item | Lean | Comfortable |
|---|---|---|
| Claude API (with routing and caching) | $15–40 | $80–200 |
| ElevenLabs voice (optional) | $0 (local voice) | $5–22 |
| Market data (Phase E: candles and indicators) | $0 (free tiers) | $30–80 |
| Nightscout hosting (optional) | $0 | $5–12 |
| Personal cloud worker (Phase G) | $0 (PC-only) | $10–25 |
| Social scheduling (Buffer or similar) | $0 | $6–30 |
| WhatsApp Business API conversations | $0 (exports) | $5–20 |
| **Total per month** | **about $15–40** | **about $140–390** |

Multi-user hosted mode (Phase H) adds the platform costs in `JARVIS_MASTER_PLAN.md` section 13.1.

---

## 10. Phased roadmap

Each phase ends with a report to the owner (section 12) and waits for approval before the next. Order is chosen so each phase is useful on its own and sets up the next. Complexity: S (days), M (1–2 weeks), L (2–4 weeks), XL (4+ weeks), for focused work.

### Phase A: Foundation for departments

- **Objectives:** make adding a department routine, and make the shell match ALFRED.
- **Features:**
  - ALFRED branding (wordmark, titles, onboarding) without renaming internals.
  - Workspaces inside one install: Personal (private), plus one per business; switcher; per-workspace module settings, secrets and logs.
  - Integrations page: every integration with status (connected, disconnected, authorization required, limited, syncing, error, configuration required), last success time, capability record from section 6.
  - Notifications centre with priorities, quiet hours and a daily cap; Windows pop-ups use it.
  - Approval center upgrade: modify, postpone, cost and reversibility fields.
  - Core states: researching, executing, awaiting approval, done, error, offline.
  - Secrets in Windows Credential Manager; CI secret scan.
- **Dependencies:** none.
- **Integrations:** none new.
- **Architecture:** `modules/workspaces.py`, `modules/integrations.py` (status registry each module reports into), `modules/notify.py`; ModuleRuntime per workspace.
- **Security:** workspace folders separated; private workspace unreadable from business ones; keychain storage.
- **Complexity:** L.
- **Recurring cost:** $0.
- **Testing:** isolation tests (a business workspace's tools can't read Personal data), notification rules, approval modify/postpone, UI screenshots.
- **Acceptance:** two workspaces run side by side with separate stores; integrations page shows true states; a quiet-hours alert is held until morning.
- **Deliverables:** code, ADR 0013 (workspaces in one install), updated HOME_SETUP, new zip.
- **Limitations:** still one person per install; nothing runs with the PC off.

### Phase B: Executive layer, memory and model routing

- **Objectives:** ALFRED as chief of staff over the departments that exist.
- **Features:**
  - Goals and priorities (immediate, today, tomorrow, week, month, quarter, year, long-term), editable and spoken.
  - Morning and evening briefings (written and spoken) assembled from each department's section; weekly review report.
  - Recommendation format (action, reasoning, evidence, benefit, risks, cost, time, urgency, confidence, alternatives, approvals, next steps), with facts vs. assumptions labelled.
  - "What should I do today?" plan view; plan changes explained, not silently replaced.
  - Memory page: search, edit, delete; decisions log; "remember this"; sources and timestamps.
  - Model router and budgets (section 9); cost report page.
  - Contextual panel: the Command Center shows the relevant department card for what is being discussed.
- **Dependencies:** A.
- **Integrations:** Google Calendar (OAuth, read-only) for "today's schedule".
- **Architecture:** `modules/executive/` (planner store, briefing composer, recommendation schema); upstream memory service switched on with the PII scanner; router wrapping the engine.
- **Security:** memory stays local; deletion is real; calendar read-only scope.
- **Complexity:** L.
- **Recurring cost:** routing lowers Claude spend; about $10–30/month total.
- **Testing:** briefing composition with fake departments, router decisions, budget cut-off, memory CRUD.
- **Acceptance:** "Alfred, what should I do today?" returns a ranked plan citing store, markets and calendar facts; evening briefing at a set time; budget limit switches to local model.
- **Deliverables:** code, ADR 0014, docs, zip.
- **Limitations:** briefings only cover connected departments.

### Phase C: Personal Health (D1)

- **Objectives:** glucose awareness and a fitness log, safely.
- **Features:**
  - LibreLinkUp connection (guided), optional Nightscout URL; CSV import from LibreView for history.
  - Readings in mmol/L with trend arrow, **age of the reading always shown**, stale and disconnected states.
  - Graphs (day, week, overlay of days), time in range (3.9–10.0 mmol/L by default, editable), time below/above, average, GMI, coefficient of variation.
  - Patterns: overnight lows and highs, post-meal rises, during and after boxing or weightlifting.
  - Logging by voice or form: meals and carbs, insulin taken (as a record only), exercise sessions, sleep, weight, goals.
  - Daily, weekly, monthly reports; spoken glucose briefing.
  - Supplementary alerts for the owner's own thresholds and fast falls, labelled as secondary to Libre alarms.
- **Dependencies:** A (private workspace, encryption, notifications).
- **Integrations:** LibreLinkUp (unofficial), Nightscout (optional), Strava/Oura (optional, upstream connectors).
- **Architecture:** `modules/health/` with an encrypted SQLite store; statistics as pure functions with tests against reference values.
- **Security:** read-only; encrypted at rest; local model by default for health questions; prompt rules forbidding dose advice; disclaimers on every view.
- **Complexity:** L.
- **Recurring cost:** $0 (Nightscout optional, ~$5–12/month).
- **Testing:** statistics against known data sets; stale-data and outage behaviour; refusal tests for dosing questions; alert de-duplication.
- **Acceptance:** current reading within ~2 minutes of the Libre app with correct age; TIR matches LibreView's report for the same period within rounding; "how was training this week?" correlates logged sessions with readings.
- **Deliverables:** code, ADR 0015 (health data and safety), setup guide, zip.
- **Limitations:** LibreLinkUp is unofficial and may break; alerts work only while the PC (or Phase G worker) is on; not a medical device.

### Phase D: Communications (D3) and E-commerce expansion (D5)

- **Objectives:** customer and supplier email handled with ALFRED's help; all stores, real profit.
- **Features:**
  - Gmail/Outlook connection; categories (urgent, complaint, refund, delivery, supplier, partnership, suspicious, other); unanswered and overdue tracking; thread summaries.
  - Match emails to Shopify orders; drafts using real order, fulfilment and tracking data, store policies and brand voice; customer's language.
  - Automation levels 1–3 per category; sensitive categories always need approval.
  - Supplier email extraction: quotes, MOQs, lead times, shipping costs; comparison table.
  - Multiple Shopify stores; payouts; fees and ad spend for net profit, with "incomplete" labels when costs are missing; store comparison; week-over-week.
  - Opportunity detection: rising and falling products, margin outliers, bundle and upsell candidates.
- **Dependencies:** A, B.
- **Integrations:** Gmail/Outlook (OAuth), Shopify (more scopes, more stores), Meta/TikTok ad spend (read-only, app review).
- **Architecture:** `modules/comms/` on the upstream Gmail/Outlook connectors; `modules/store/` multi-store.
- **Security:** email bodies encrypted; untrusted-content wrapping; drafts never contain invented tracking or dates (validator checks every number and date against order data).
- **Complexity:** XL.
- **Recurring cost:** mostly Claude usage, ~$10–40/month.
- **Testing:** classification on a labelled sample, draft validator, approval flows, multi-store figures against a fake shop.
- **Acceptance:** a delivery inquiry produces a correct draft with real tracking; a refund request can't be sent without approval; two stores compared correctly.
- **Deliverables:** code, ADR, docs, zip.
- **Limitations:** Gmail verification needed before sharing with others; ad APIs depend on Meta/TikTok approval.

### Phase E: Markets deepening (D2)

- **Features:** candlestick and line charts with history; SMA/EMA, RSI, MACD, volatility, support/resistance (labelled as analysis, not prediction); ETFs, indices, FX, commodities; fundamentals and statements (EDGAR); news monitoring with "confirmed vs. rumour" labels; opportunity reports in the spec 3 format with sources; configurable Sharia screening with visible criteria; read-only portfolio (exchange read-only keys or an aggregator).
- **Dependencies:** B (reports, router).
- **Integrations:** a candles provider (decision needed), EDGAR, the owner's broker/exchange.
- **Security:** read-only keys only; refuse keys with trade permissions where detectable.
- **Complexity:** L.
- **Recurring cost:** $0–80/month by provider choice.
- **Acceptance:** indicators match a reference library on sample data; every report has sources and timestamps; no trade function exists.
- **Limitations:** free data is delayed or limited; screening standards differ.

### Phase F: WhatsApp Intelligence (D6) and Content Intelligence (D4)

- **Features:**
  - WhatsApp: import chat exports; extract decisions, commitments, deadlines, disagreements, open questions, quotes; partner timeline; supplier comparison across WhatsApp and email against orders and cash; drafts for replies (sent by the owner, or via a Business number later).
  - Content: three divisions with brand profiles; YouTube API trends; own Instagram/TikTok insights; assisted browsing of TikTok Creative Center and Meta Ad Library; analysis per video (hook, structure, audience, editing, length, CTA) with metrics only as read and dated; transparent opportunity score; original scripts, filming notes, captions, hashtags; content library and calendar; peptide content goes through a compliance check **and** a human reviewer before publishing.
- **Dependencies:** A, B, D.
- **Integrations:** WhatsApp exports (free), WhatsApp Business Cloud API (optional), YouTube Data API, Instagram Graph API, TikTok APIs (own account), a scheduler such as Buffer.
- **Security:** chats encrypted; no unofficial WhatsApp automation unless the owner opts in; no copying of others' content.
- **Complexity:** XL.
- **Recurring cost:** ~$0–50/month plus Claude usage.
- **Limitations:** platforms restrict discovery; metrics may be partial.

### Phase G: Always-on background operation

- **Features:** optional personal cloud worker that runs scheduled research, monitoring and webhooks with the PC off; push notifications to phone; per-job schedules and budgets; integration health monitor; event triggers (new supplier quote, order spike, overdue fulfilment, watchlist news, glucose pattern).
- **Dependencies:** A–D.
- **Architecture:** ADR 0006 (Redis + arq) on a small VPS; encrypted sync of the selected workspaces; the PC app shows which integrations are monitored 24/7.
- **As built (ADR 0020):** an in-process scheduler instead of Redis + arq; ntfy for phone alerts; the worker is the same code run headless in Docker behind Caddy; pairing code → HKDF keys, every body Fernet-sealed. Not deployed: needs the owner's server.
- **Security:** only chosen integrations move; keys encrypted with a key the owner holds; health stays local unless chosen.
- **Complexity:** L.
- **Recurring cost:** ~$10–25/month.

### Phase H: AI workforce UI and multi-user hosted mode

- **Features:** workforce page (each department agent's role, tools, permissions, budget, history, logs, performance; rename and personalise); delegation by ALFRED. Hosted mode for shared workspaces with uncles: sign-in (ADR 0004), Postgres RLS (ADR 0003), roles, audit, backups. Business workspaces for containers, online finance, education and the peptide business, each a set of modules.
- **Dependencies:** all above, and a real need for sharing.
- **Complexity:** XL.
- **Recurring cost:** platform costs in `JARVIS_MASTER_PLAN.md` 13.1.

### Interface work spread across phases

| Item | Phase |
|---|---|
| New core states | A |
| Contextual panels in the Command Center | B, then each department adds its card |
| Companion mode (full screen, clock, status, notifications, voice controls) | B |
| Pages: Health C; Communications D; WhatsApp, Content F; Planning, Memory B; Integrations, Notifications A; Workforce, Automations H | — |

---

## 11. Decisions needed from the owner

| # | Decision | Needed before | Recommendation |
|---|---|---|---|
| 1 | Approve the roadmap order (A → H) | Phase A | As written; Health could move ahead of B if it matters most |
| 2 | Workspaces in one install now, hosted multi-user later (section 5) | Phase A | Yes |
| 3 | Glucose units and target range (default 3.9–10.0 mmol/L) | Phase C | Confirm with your diabetes team |
| 4 | Accept that LibreLinkUp is unofficial; add Nightscout for history? | Phase C | LibreLinkUp now, Nightscout optional |
| 5 | Mail provider(s) to connect, and which store emails | Phase D | — |
| 6 | Candles data provider and budget | Phase E | Decided: free Twelve Data, CoinGecko and SEC EDGAR; upgrade only with approval |
| 7 | Sharia screening standard (AAOIFI, S&P, MSCI, or "show all") | Phase E | Built: AAOIFI, DJIM, MSCI presets, every limit editable, criteria shown |
| 8 | WhatsApp: exports only, or also a Business number for suppliers | Phase F | Exports first |
| 9 | A personal cloud worker for 24/7 monitoring (~$10–25/month) | Phase G | Decide after C and D |
| 10 | Identity provider for hosted mode (ADR 0004) | Phase H | Built with Google by default (ADR 0021); any OpenID Connect provider by settings |

---

## 12. Rules for every phase

- Build on OpenJarvis; don't rebuild working parts; keep internal names (`openjarvis`) so upstream merges stay possible (`jarvis/UPSTREAM_SYNC.md`).
- No paid APIs, subscriptions or sensitive credentials are activated without the owner's approval. Keys go into ALFRED on the owner's PC, never into chat or Git.
- Mark every feature as built, demo or planned. Never show fabricated live data; disconnected means disconnected.
- Run ruff, pytest, tsc and vitest after each phase; record results.
- Commit and push to the development branch; rebuild the Windows zip; update `jarvis/HOME_SETUP.md`.
- The repository is the source of truth: on another computer, clone it, check out the branch, and follow `scripts/windows/README.md` (or `jarvis/HOME_SETUP.md`).
- End each phase with a report: completed, functional, unconnected, needs configuration, needs payment, limitations, decisions needed, next phase. Then wait for approval.
