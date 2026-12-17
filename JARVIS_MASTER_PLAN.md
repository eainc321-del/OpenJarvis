# JARVIS Master Plan

> **Superseded as the working plan by [`ALFRED_MASTER_PLAN.md`](ALFRED_MASTER_PLAN.md) (2026-12-17).** Kept as the architecture audit of OpenJarvis (sections 2–3), cost reference (13) and security notes (14), which the ALFRED plan refers to.

**Turning OpenJarvis into a premium, multi-user, modular AI operating system**

| | |
|---|---|
| Status | **Draft for review.** Nothing in this document has been built yet. |
| Scope | Architecture audit of the current repository, target architecture, a phased plan, technology choices, costs, security and deployment |
| Basis | Fork `eainc321-del/OpenJarvis` (upstream `open-jarvis/OpenJarvis`), about 181k lines of Python, 27k lines of TypeScript and 32k lines of Rust |

---

## Contents

1. [Summary](#1-summary)
2. [Architecture audit](#2-architecture-audit)
3. [Reuse vs. build](#3-reuse-vs-build)
4. [Target architecture](#4-target-architecture)
5. [Multi-user and isolated workspaces](#5-multi-user-and-isolated-workspaces)
6. [Design system: "Stark × Matrix × Cupertino"](#6-design-system)
7. [Voice: natural conversation with a British assistant](#7-voice)
8. [Agents, automations and approvals](#8-agents-automations-and-approvals)
9. [Business workspace modules](#9-business-workspace-modules)
10. [Phased implementation plan](#10-phased-implementation-plan)
11. [Technologies and dependencies](#11-technologies-and-dependencies)
12. [API keys and accounts](#12-api-keys-and-accounts)
13. [Estimated operating costs](#13-estimated-operating-costs)
14. [Security and compliance](#14-security-and-compliance)
15. [Deployment options](#15-deployment-options)
16. [Risks](#16-risks)
17. [Decisions needed before Phase 1](#17-decisions-needed-before-phase-1)

---

## 1. Summary

OpenJarvis is a much stronger starting point than a chatbot. It already has:

- 25+ inference backends (local and cloud) and a model router.
- 13+ agent types, plus persistent scheduled agents.
- An MCP client and server.
- An approval queue with risk tiers.
- Encrypted credential storage and a serious security layer: guardrails, taint tracking, SSRF protection, an audit log and sandboxing.
- Hybrid search memory and a knowledge graph.
- 35 messaging channels and about 35 data connectors.
- Speech in and out. A **British voice (`bm_george`) is already the default.**
- A React 19 / Tailwind 4 web app and a Tauri 2 desktop shell.

It is built as a **single-user, single-machine assistant**:

- No user accounts, no tenants or workspaces, and one shared API key.
- Every store is a global SQLite file under `~/.openjarvis`.
- Voice is request/response only: no streaming, no interruption, no wake word.
- The UI is a developer console, not a cinematic product.

**The strategy:** keep the OpenJarvis engine room (inference, agents, tools, MCP, memory primitives, security, scheduler) and put three new layers on top:

1. **Identity and tenancy.** Users, workspaces, roles, per-workspace data and secrets.
2. **A real-time interaction layer.** Streaming voice, an event bus to the UI, and the animated core.
3. **Business modules.** Pluggable "workspace packs" for each business, each with its own agents, integrations, dashboards and compliance rules.

New code goes into **new packages** (`src/openjarvis/platform/`, `src/openjarvis/workspaces/`, `src/openjarvis/realtime/`, `frontend/src/os/`). Upstream files are touched as little as possible, so improvements from the upstream project can still be merged.

---

## 2. Architecture audit

All paths are relative to `src/openjarvis/` unless stated otherwise.

### 2.1 Frontend and backend capabilities

**Backend: FastAPI (`server/app.py`), OpenAI-compatible**

| Area | Endpoints / modules | Notes |
|---|---|---|
| Chat | `POST /v1/chat/completions` (SSE), WebSocket `/v1/chat/stream` | OpenAI-compatible; works with any OpenAI client |
| Models | `/v1/models`, pull, delete, `/v1/recommended-model`, `/v1/cloud/reload` | Ollama pull/delete built in |
| Agents | `/v1/agents`, `/v1/managed-agents/*` (CRUD, pause/resume/run/recover, tasks, checkpoints, messages, learning) | `server/agent_manager_routes.py` (about 2.6k lines) |
| Live events | WebSocket `/v1/agents/events` | `server/ws_bridge.py`: **the basis of the real-time UI bus** |
| Memory | `/v1/memory/{store,search,stats,config,index}` | |
| Approvals | `/v1/approvals/pending`, `/{id}/approve`, `/{id}/deny` | `server/approval_routes.py` |
| Connectors | `/v1/connectors/*` incl. OAuth start/callback, sync, upload/ingest | |
| Speech | `/v1/speech/{transcribe,synthesize,health,tts/health}` | Batch only |
| Observability | `/v1/traces`, `/v1/telemetry/*`, `/metrics`, `/v1/budget`, `/v1/savings` | Prometheus metrics endpoint |
| Other | `/v1/skills`, `/v1/sessions`, `/v1/learning`, `/v1/optimize`, `/api/digest`, `/api/research`, `/webhooks/{twilio,whatsapp,bluebubbles,sendblue}` | Webhooks are signature-verified |
| Security | Single bearer key (`server/auth_middleware.py`), refuses non-loopback bind without a key, strict CORS, security headers | No per-user auth |

**Frontend: `frontend/`**

- **Stack:** React 19.3, TypeScript, Vite 8, Tailwind CSS 4, shadcn/ui ("base-nova" on `@base-ui/react`), Zustand 5, react-router 8, recharts 3, `motion` 14 (barely used), lucide icons, sonner toasts. It is a PWA.
- **Pages:**
  - Chat, with tool-call cards, a research timeline and an "X-ray" footer showing tokens, latency and energy.
  - Dashboard: energy, cost and traces only.
  - Agents (4,007 lines), Data Sources (2,400 lines), Settings, Get Started and Logs.
- **Shell features:** a Cmd+K command palette, an approval bell (polls every 10 s), a system pulse indicator and a setup wizard.
- **Gaps:**
  - No login, users or workspaces. Conversations live only in browser `localStorage`.
  - No 3D or canvas layer.
  - No business dashboards.
  - About 176 hard-coded hex colours and two competing token systems (custom and shadcn).
  - Orphaned `components/Desktop/*` panels and duplicated dashboard components.

### 2.2 Voice recognition and text-to-speech

| | Existing | File |
|---|---|---|
| STT | faster-whisper (local, default `base`), OpenAI `whisper-1`, Deepgram `nova-2` (batch only) | `speech/faster_whisper.py`, `openai_whisper.py`, `deepgram.py` |
| STT selection | `auto` order: faster-whisper → OpenAI → Deepgram, health-checked | `speech/_discovery.py` |
| TTS | **Kokoro-82M** (local; British `bm_george`, `bm_lewis`, `bf_emma`, `bf_isabella`), OpenAI `tts-1`, **Cartesia** `sonic-3` (default voice described as a "British Butler" voice), **ElevenLabs** `eleven_multilingual_v2` | `speech/kokoro_tts.py`, `openai_tts.py`, `cartesia_tts.py`, `elevenlabs_tts.py` |
| Default voice | `tts_backend="kokoro"`, `voice_id="bm_george"` (British male) | `core/config.py:1636` |
| CLI voice chat | Press Enter to talk; plain loudness-threshold silence detection; reply split into sentences, first sentence synthesized and played while the next is prefetched | `cli/_voice_chat.py`, `speech/voice_io.py` |
| Web voice | Click-to-toggle mic (MediaRecorder → `/transcribe`), "speak this message" button, optional autoplay after the reply finishes | `frontend/src/hooks/useSpeech.ts`, `lib/tts.ts` |
| Desktop | Microphone entitlements; Rust `transcribe_audio` command forwards to the HTTP API | `frontend/src-tauri/` |

**Missing:**

- Streaming STT (no partial transcripts).
- Streaming TTS (playback starts only after the whole reply is finished).
- Voice-activity detection in the browser, end-of-turn detection, and barge-in (interrupting the assistant).
- Echo cancellation and a wake word.
- WebRTC transport and speech-to-speech realtime models.
- Listening/thinking/speaking states for the UI, and audio levels to drive the core animation.
- Per-user voice preferences, and metering of voice costs.

### 2.3 AI models and providers

- **Local:**
  - Ollama, vLLM, SGLang, llama.cpp, MLX, LM Studio, Exo, Nexa, Uzu, Lemonade.
  - Apple Foundation Models, Gemma.cpp, NVIDIA NIM.
  - Defined in `engine/`; the OpenAI-compatible ones come from data in `engine/openai_compat_engines.py`.
- **Cloud** (`engine/cloud.py`): OpenAI, Anthropic, Google Gemini, OpenRouter, DeepSeek, MiniMax, AtlasCloud, OpenAI Codex (OAuth). Plus LiteLLM (`engine/litellm.py`) for about 100 more.
- **Catalog:** about 78 model specs in `intelligence/model_catalog.py`, covering Qwen3/3.5, Llama 3.x, gpt-oss, Granite, the GPT-4o/5 family and the Claude 4.x family. **This needs updating** to current models, such as the Claude 5 family (Opus 5.5, Sonnet 5.5, Haiku 5.5) and current OpenAI and Gemini models.
- **Routing:**
  - `HeuristicRouter` (scores query complexity: code → coder model, simple → small model, hard → large model).
  - `LearnedRouterPolicy`, trained from traces.
  - Local/cloud "hybrid" agents (conductor, minions, advisors) that let a cloud supervisor direct local workers.

### 2.4 Memory and databases

| Layer | Implementation |
|---|---|
| Durable facts | `memory/service.py` + `memory/extractor.py`: an LLM pulls facts from conversations, scans them for secrets and PII, and stores them in `memory_facts.jsonl` with trust levels. **Off by default.** |
| Markdown memory | `MEMORY.md`, `USER.md`, `SOUL.md` (persona) in the config folder |
| Retrieval | `tools/storage/`: SQLite FTS5 (default), BM25, FAISS, ColBERT, dense embeddings, **hybrid fusion**, **knowledge graph** (`entities`/`relations`) |
| Personal knowledge | `connectors/store.py` `knowledge.db`: text chunks with provenance and embeddings, FTS5, hybrid BM25 + cosine search with thread context |
| Sessions | `sessions/session.py`: identity across channels, history compression, 24 h decay |
| Databases | About 12 SQLite files: `memory`, `knowledge`, `sessions`, `traces`, `telemetry`, `agents`, `digest`, `scheduler`, `approvals`, `audit` (Merkle-chained), `optimize`, `attachments` |
| Secrets | `credentials.toml` (0600), `cloud-keys.env`, Fernet `vault.enc` + local `.vault_key`; the desktop uses the OS keychain |

**No Postgres, Redis or vector database server. No owner, user or workspace column on any table.**

### 2.5 Tools, integrations, APIs and MCP

- **About 60 built-in tools:**
  - Web search (Tavily / You.com / Serply / Firecrawl / Brave) and an HTTP client.
  - A Playwright browser.
  - Code interpreter (local and Docker), shell, git, apply_patch.
  - Files and PDFs.
  - Memory and knowledge-graph tools, SQL/db_query.
  - Text-to-speech, transcription, image generation.
  - Calendar, weather, FX/macro data.
  - Channel send; agent spawn/send/kill; schedule_task.
  - Approval tools.
- **MCP:**
  - Client over stdio and Streamable HTTP (`mcp/transport.py`); external tools are wrapped as native tools (`tools/mcp_adapter.py`).
  - **Server:** `mcp/server.py` exposes OpenJarvis tools with read-only and destructive hints.
  - Configured under `[tools.mcp]` or in `~/.openjarvis/mcp/`.
- **A2A** (agent-to-agent protocol): server and client (`a2a/`).
- **Channels (35):**
  - Chat: Slack, Discord, Teams, Google Chat, Mattermost, Matrix, Rocket.Chat, Zulip, IRC, XMPP, Feishu.
  - Messaging: Telegram, WhatsApp (Cloud API and Baileys), Signal, iMessage / BlueBubbles / Sendblue, LINE, Viber, Messenger.
  - SMS: Twilio.
  - Email: Gmail, generic email.
  - Social: X, Reddit, Mastodon, Nostr, Twitch.
  - Generic: webchat, webhook.
- **Connectors (about 35):**
  - Google: Gmail, Calendar, Contacts, Drive, Tasks.
  - Microsoft: Outlook. Generic: IMAP.
  - Apple: Notes, Calendar, Contacts, Health, Music, iMessage.
  - Knowledge and team: Notion, Obsidian, Granola, Dropbox, Slack, GitHub.
  - Feeds and personal: Hacker News, RSS, weather, Oura, Strava, Spotify.
- **Skills:** the SKILL.md standard, importers for the Hermes and OpenClaw skill catalogues and GitHub, 20 built-in skills.
- **No business integrations exist yet:** no Shopify, Stripe, QuickBooks, ad platforms, CRM, logistics or learning platforms.

### 2.6 Agent orchestration

- **Agent types:**
  - `simple`, `orchestrator` (tool loop), `native_react`.
  - `native_openhands` / `openhands` (CodeAct style), `opencode`.
  - `claude_code` (Claude Agent SDK via a Node bridge).
  - `rlm` (recursive LM), `deep_research`.
  - `operative` (persistent, scheduled), `monitor_operative`.
  - `proactive` (proposes actions that go through approval tiers), `morning_digest`.
- **Hybrid multi-agent:** `agents/hybrid/` has conductor (plans a DAG of up to 5 workers), minions, advisors, archon, skillorchestra and toolorchestra.
- **Lifecycle:**
  - `AgentManager` keeps persistent agents in SQLite with checkpoints and recovery.
  - `AgentScheduler` runs cron or interval ticks.
  - `TaskScheduler` handles cron, interval and one-off tasks.
  - The workflow DAG engine (`workflow/`) supports agent, tool, condition, parallel, loop and transform nodes.
  - Operators (scheduled autonomous agents defined by manifests) and recipes.
- **Safeguards:**
  - Loop guard: blocks repeated identical calls and ping-pong patterns.
  - Per-agent capability policy (RBAC).
  - `requires_confirmation` on dangerous tools.
  - Approval store with trivial/low/medium/high tiers and remembered decisions.
- **Gaps:**
  - `daemon/gateway.py` is a **stub**: `start()` and `stop()` only flip a flag.
  - Spawned sub-agents are tracked in an in-memory dictionary.
  - `requires_confirmation` tools **fail** over HTTP instead of waiting for approval.
  - No business-event triggers (such as "new Shopify order" or "stock below threshold").

### 2.7 Desktop application

- **Tauri 2** app in `frontend/src-tauri/` (`lib.rs` is one 4,492-line file).
- **Plugins:** tray, global shortcut, autostart, updater, single-instance, notifications, deep links (`openjarvis://`), and OS keychain storage for keys.
- **Ships Ollama as a bundled sidecar.** The Python backend is not bundled: the app runs `uv sync` and `uv run jarvis serve` on first launch, so `uv` must be installed.
- The Cmd+Shift+Space overlay works only on macOS.
- **Packaging:**
  - macOS is ad-hoc signed and Windows is unsigned.
  - The updater is configured but produces no artifacts.
  - The content security policy and shell permissions are broad.
- `desktop/src-tauri/` is **legacy**: one HTML file and a 77 MB Ollama binary. Remove it.

### 2.8 Infrastructure already present

- Docker images (CPU, NVIDIA, ROCm, sandbox), `docker-compose`, a Render blueprint, systemd and launchd units, Windows service scripts.
- 14 GitHub Actions workflows, including CI, frontend, desktop builds, security static analysis and docs.
- A Prometheus metrics endpoint, an energy and cost telemetry suite, and an evaluation harness with about 30 benchmarks.
- **Privacy note:** PostHog analytics and a Supabase leaderboard are wired in. They must be **off by default** for business tenants.

---

## 3. Reuse vs. build

### 3.1 Reuse (keep, extend lightly)

| Capability | Reuse as |
|---|---|
| Inference engines + cloud engine + router | The model layer, unchanged; add a per-workspace model policy and budget |
| Agent types, `AgentManager`, `AgentScheduler`, workflow DAG, operators | The agent runtime; add a workspace ID to every record |
| Tool registry, `ToolSpec`, capability policy, loop guard | The tool runtime; add per-workspace tool allow-lists |
| MCP client/server, A2A | **The main way to add business integrations** (Shopify, Stripe and others ship official MCP servers) |
| Approval store + `/v1/approvals` + `ApprovalBell` | The approval center (extend with roles and channels) |
| Guardrails, PII and secret scanners, injection scanner, taint, SSRF, audit log, sandbox | The security baseline for every workspace |
| Hybrid search, knowledge store, knowledge graph, fact extractor | Memory engine (moved to a per-workspace store) |
| Speech registries, Kokoro British voices, Cartesia and ElevenLabs backends, sentence prefetch logic | The voice pipeline (made streaming) |
| `/v1/agents/events` WebSocket | The real-time bus that drives the UI and the core |
| Channels (WhatsApp, Telegram, Slack, email, SMS) | Notifications and remote approval/control |
| Connectors (Gmail, Calendar, Drive, Notion, Outlook) | Workspace data sources |
| Skills system | Per-business playbooks (SOPs) |
| Traces, telemetry, evals | Cost and quality monitoring per workspace |
| React 19 / Tailwind 4 / shadcn / Zustand / Tauri 2 | Keep the stack; rebuild the shell and design system on it |

### 3.2 Refactor

- Frontend: split `AgentsPage`, `DataSourcesPage` and `SettingsPage` into modules. Merge the two token systems. Remove inline colours.
- Desktop: split `lib.rs` into modules. Tighten the security policy and shell permissions. Bundle the backend (or connect to the hosted one). Remove the legacy `desktop/` folder.
- Replace polling (approvals, savings, overlay) with the WebSocket event bus.
- Implement `daemon/gateway.py` properly. It becomes the always-on worker for each workspace.
- Make `requires_confirmation` tools **wait for approval** over HTTP instead of failing.

### 3.3 Missing (build new)

1. **Identity:** users, sign-in (passkeys and email), sessions, roles.
2. **Tenancy:** organizations, workspaces, membership, per-workspace data, secrets, budgets and policies.
3. **Server-side conversation storage**, synced across devices.
4. **Real-time voice:** WebRTC, streaming STT and TTS, voice-activity detection, barge-in, wake word, voice states.
5. **Animated intelligence core** (WebGL) and the new design system.
6. **Business integrations and workspace packs** (Section 9).
7. **Dashboard framework:** live KPI widgets per workspace.
8. **Event-driven automations:** business triggers, conditions, approval gates and retries.
9. **Background job infrastructure:** a durable queue and workers instead of in-process threads.
10. **Billing and metering** per workspace (model, voice and tool costs) with budgets.
11. **Mobile access:** a responsive PWA first, then native apps if needed.

---

## 4. Target architecture

```
┌──────────────────────────── Clients ────────────────────────────┐
│  Desktop (Tauri 2)    Web / PWA (React 19)    Mobile PWA        │
│  WhatsApp / Telegram / Slack / Email / SMS (existing channels)  │
└───────────────┬───────────────────────────────┬─────────────────┘
                │ HTTPS + WebSocket (events)    │ WebRTC (voice)
┌───────────────▼───────────────────────────────▼─────────────────┐
│ Gateway (FastAPI)                                               │
│  • Auth (users, sessions, passkeys)  • Workspace resolver       │
│  • Rate limits / budgets             • Event bus → UI           │
├─────────────────────────────────────────────────────────────────┤
│ Platform layer (NEW: src/openjarvis/platform/)                  │
│  orgs · workspaces · members · roles · secrets vault ·          │
│  policies · usage metering · audit                              │
├───────────────┬───────────────┬───────────────┬─────────────────┤
│ Realtime voice│ Agent runtime │ Automations   │ Workspace packs │
│ (NEW)         │ (EXISTING)    │ (NEW + sched.)│ (NEW)           │
│ VAD/STT/TTS   │ orchestrator, │ triggers →    │ ecommerce,      │
│ barge-in      │ operative,    │ conditions →  │ containers,     │
│ wake word     │ deep_research,│ approvals →   │ finance,        │
│               │ hybrid, tools │ actions       │ education,      │
│               │ MCP, skills   │               │ peptides        │
├───────────────┴───────────────┴───────────────┴─────────────────┤
│ Engine room (EXISTING): engines · router · memory · guardrails  │
│ · approvals · sandbox · traces/telemetry · connectors · channels│
├─────────────────────────────────────────────────────────────────┤
│ Data: Postgres + pgvector (RLS per workspace) · Redis (queue,   │
│ pub/sub) · Object storage (files, audio) · KMS (secret keys)    │
│ Local mode: existing SQLite + per-workspace folders             │
└─────────────────────────────────────────────────────────────────┘
```

**Key principles**

1. **The workspace is the security boundary.** Every request, job, memory record, secret, tool call and log entry carries a `workspace_id`, and it is enforced in the database, not only in application code.
2. **Two storage modes behind one interface.** *Local mode* is the existing SQLite stores, one data folder per workspace. *Hosted mode* is Postgres with row-level security. A storage interface lets the same code run in both.
3. **Integrations through MCP first.** Use vendor or community MCP servers where they exist (Shopify, Stripe, Google, Notion, and others), run per workspace with that workspace's credentials. Write native tools only where no good server exists.
4. **Agents ask; humans approve.** Anything that spends money, sends external messages, changes prices or stock, or touches finance or regulated content goes through the approval center.
5. **Mergeable fork.** New features live in new packages and plug into existing registries (`AgentRegistry`, `ToolRegistry`, `ConnectorRegistry`, `TTSRegistry`) rather than editing upstream code.

---

## 5. Multi-user and isolated workspaces

### 5.1 Data model (new)

```
Organization ─┬─ Workspace ("Snoopy Robe Store", "Container Sales", ...)
              │     ├─ Membership (user, role)
              │     ├─ Secrets (encrypted, per integration)
              │     ├─ Policies (models allowed, budget, tools, approval rules)
              │     ├─ Agents, automations, schedules
              │     ├─ Memory (facts, documents, knowledge graph)
              │     ├─ Conversations, traces, audit log
              │     └─ Dashboards
              └─ User ── personal memory (spans workspaces only if the user opts in)
```

Roles per workspace:

| Role | Rights |
|---|---|
| **Owner** | Billing, secrets, members |
| **Admin** | Integrations, agents, policies |
| **Operator** | Use agents, approve medium-risk actions |
| **Viewer** | Dashboards only |
| **Auditor** | Read-only access including logs |

Approval rules can require a specific role, for example "finance actions need the Owner".

### 5.2 Isolation mechanisms

| Layer | Mechanism |
|---|---|
| Database | Postgres **row-level security** on `workspace_id`. Each request runs as `SET app.workspace_id = …`. Phase 2 tests check that queries without the setting see nothing. |
| Vectors | `pgvector` tables with a `workspace_id` column and RLS. **No cross-workspace search** unless the user explicitly links workspaces. |
| Files | Object storage paths `org/{org}/ws/{ws}/…` with per-workspace signed URLs |
| Secrets | Envelope encryption: a per-workspace data key wrapped by a cloud key-management service (AWS KMS, GCP KMS or Vault). Secrets are decrypted only in the worker running that workspace's job and are never sent to the LLM (the existing `credential_stripper` and taint tracking enforce this). |
| Tools / MCP | MCP server processes run **per workspace** (or receive per-request credentials), so one business never uses another's Shopify token |
| Agents | Every agent, job and schedule record carries `workspace_id`; workers resolve credentials and policies from it |
| Memory | Separate fact stores per workspace and per user. The extractor tags each fact with its scope. |
| Model calls | Per-workspace model allow-list and monthly budget (extend `/v1/budget`). The regulated workspaces (peptides, finance) can be forced onto providers with zero data retention or onto local models. |
| Audit | Existing Merkle-chained audit log, extended with workspace ID, user ID and action |
| Local mode | One `OPENJARVIS_HOME` folder per workspace (the existing path logic supports this), plus OS-keychain secrets |

### 5.3 Authentication

- **Hosted:** a managed identity provider (Clerk, WorkOS, or Supabase Auth) or self-hosted (Authentik or Keycloak). Require passkeys or TOTP for Owner and Admin.
- **Desktop:** OAuth device flow against the hosted gateway, or a local single-user mode with no sign-in (today's behaviour).
- **API keys:** keep the existing bearer key for machine-to-machine use, but scope each key to a workspace with an expiry date.

---

## 6. Design system

### 6.1 Principles

- **Restraint over spectacle.** One animated element (the core) and calm surfaces. No flashing, scanlines, glitch effects or neon glow on text.
- **Depth through light, not colour.** Subtle panel elevation, 1 px hairline borders, very soft inner glows on focus only.
- **Data feels alive, but readable.** Numbers update with gentle transitions, never flicker.
- **Accessibility:**
  - Minimum body text 15 px; minimum UI label 13 px; nothing under 12 px.
  - WCAG AA contrast at least.
  - Full `prefers-reduced-motion` support.
  - Keyboard first.

### 6.2 Tokens

| Token | Value | Use |
|---|---|---|
| `--bg` | `#090D12` | App background (charcoal) |
| `--panel` | `#111920` | Cards, panels, sidebars |
| `--panel-raised` | `#16212A` | Hover/raised (derived) |
| `--line` | `rgba(128,220,232,0.10)` | Hairline borders |
| `--text` | `#DCE9EF` | Primary text |
| `--text-muted` | `#8FA3AD` | Secondary text (derived; check ≥ 4.5:1 on `--panel`) |
| `--accent` | `#80DCE8` | Ice-blue: focus, active, links, core |
| `--accent-soft` | `rgba(128,220,232,0.14)` | Selection, active backgrounds |
| `--ok` | `#76BCA4` | Muted emerald: healthy, approved, online |
| `--warn` | `#D9B86C` | Muted amber (derived) |
| `--danger` | `#D9797A` | Muted red (derived) |

- **Dark theme only** at first. The existing light theme stays in the code, hidden behind a setting.
- **Typography:**
  - Interface: **Geist Sans** (already installed, currently unused) or Inter.
  - Data and system readouts: **Geist Mono** or JetBrains Mono, used sparingly for numbers, IDs and status lines (the "Matrix" touch).
  - Optional display face for big headings only.
- **Motion:** 150–250 ms ease-out for UI; 600–1200 ms for core state changes; no infinite animations except the core's slow idle breathing.

### 6.3 Layout

```
┌────────┬──────────────────────────────────────────────┬───────────┐
│ Rail   │  Workspace header: name · status · cmd-K     │ Activity  │
│ (ws    ├──────────────────────────────────────────────┤ stream    │
│ switch,│                                              │ (agent    │
│ nav)   │        ◉  Intelligence core (centre)         │  events,  │
│        │   transcript / responses beneath the core    │ approvals,│
│        │                                              │ alerts)   │
│        │   Dashboard widgets (grid, per workspace)    │           │
└────────┴──────────────────────────────────────────────┴───────────┘
```

- **Workspace switcher** in the left rail; each workspace has its own subtle accent tint (still within the palette).
- **Modes:**
  - *Focus:* the core and the conversation.
  - *Command:* dashboards and the activity stream.
  - *Ambient:* the core only, a full-screen voice mode for a second monitor.

### 6.4 The intelligence core

- **Technology:** react-three-fiber (three.js) with a custom shader: a layered, translucent sphere of particles or rings. Fallback: Canvas2D or a static SVG when WebGL is unavailable or reduced motion is set.
- **States** (driven by the event bus):
  - *Idle:* slow breathing.
  - *Listening:* rings react to the microphone level.
  - *Thinking:* slow rotation; sub-orbits represent active agents or tools.
  - *Speaking:* pulse driven by the amplitude of the TTS audio.
  - *Awaiting approval:* a calm amber ring.
  - *Error:* a brief, muted red tick.
- **Budget:** under 3 ms per frame on integrated GPUs; pause when the tab is hidden; 30 fps cap on battery.
- **"Matrix" accent:** a very faint glyph-rain texture *inside* the core while thinking, at about 5% opacity, never across the page.

### 6.5 Brand and IP caution

"JARVIS", Iron Man and The Matrix are trademarks and copyrighted works of Marvel/Disney and Warner Bros.

- Using them as **inspiration** for a private tool is fine.
- If the product is ever **offered to other entrepreneurs**, use an original product name and avoid film logos, the "J.A.R.V.I.S." styling and film audio.
- **Do not clone a real actor's voice.** Use a licensed stock or designed British voice (Section 7).

The internal codename can remain "Jarvis".

---

## 7. Voice

### 7.1 Target experience

- Natural back-and-forth with **under about 800 ms** from the end of the user's speech to the first audio of the reply.
- **Barge-in:** the user can interrupt mid-sentence.
- Optional wake phrase on desktop ("Jarvis…"), push-to-talk everywhere, and a full-screen ambient voice mode.
- A consistent **British assistant voice** (calm, measured, dry) across every backend, chosen per user.

### 7.2 Architecture

```
Mic → (browser: echo cancellation on) → WebRTC → Voice worker
   VAD (Silero) + end-of-turn detection
   → Streaming STT (partial transcripts → UI)
   → Agent runtime (streaming tokens; tool calls go to the event bus)
   → Sentence chunker (reuse cli/_voice_chat.py logic)
   → Streaming TTS (British voice) → WebRTC → Speaker
   ← Barge-in: VAD while speaking cancels TTS and the LLM stream
```

- **Transport:** **LiveKit** (open source, self-hostable, or LiveKit Cloud) with **LiveKit Agents (Python)**. It provides WebRTC, VAD, turn detection, barge-in and plugins for Deepgram, Cartesia, ElevenLabs, OpenAI and others, which saves months of audio engineering. The existing OpenJarvis agents become the "LLM node" of the voice pipeline.
- **Alternative or extra path:** a speech-to-speech realtime model (OpenAI Realtime, Gemini Live) for the lowest latency. The downsides are less control over tools and approvals, higher cost, and voice choice tied to the provider. Offer it as an optional "fast mode".

### 7.3 Recommended voice stack

| Function | Premium (cloud) | Private (local) |
|---|---|---|
| STT | Deepgram **Nova-3** streaming (upgrade from `nova-2`), or ElevenLabs/AssemblyAI streaming | faster-whisper `small`/`medium` (exists) via chunked streaming |
| TTS | **ElevenLabs** (Flash/Turbo models for low latency) or **Cartesia Sonic** streaming, with a licensed or designed British voice | **Kokoro `bm_george` / `bm_lewis`** (exists; no API key) |
| VAD / turn detection | Silero VAD + LiveKit turn detector | Same |
| Wake word | openWakeWord (open source) or Picovoice Porcupine (custom "Jarvis" keyword, commercial licence) | openWakeWord |
| Echo cancellation | Browser/WebRTC built-in | Same |

- **Voice personas:** one *Assistant* persona with British male and female options. A separate mapping ensures that a voice ID set for one backend never leaks to another.
- The persona's personality (formal, dry wit, concise, addresses the user by name) lives in a per-workspace system prompt layered on the existing `SOUL.md`.

### 7.4 What changes in the codebase

- Add `realtime/` (voice worker, LiveKit agent entrypoint, state events).
- Add streaming methods to the `TTS` and `Speech` base classes (keeping the batch methods).
- Add a Deepgram streaming backend and update ElevenLabs/Cartesia to their streaming endpoints.
- Publish `voice.state` events (listening/thinking/speaking plus audio level) on the existing WebSocket bus for the core.
- Frontend:
  - A `useVoiceSession` hook (LiveKit client) and a voice-mode screen.
  - Push-to-talk and a wake-word toggle.
  - Live partial transcripts.

---

## 8. Agents, automations and approvals

### 8.1 Agent roster (built on existing agent types)

| Agent | Base type | Scope |
|---|---|---|
| **Jarvis (Chief of Staff)** | `orchestrator` + hybrid `conductor` | User-level; routes requests to workspace agents; morning briefing across workspaces (extends `morning_digest`) |
| Research Analyst | `deep_research` | Any workspace |
| Operations Monitor | `monitor_operative` | Watches KPIs and thresholds; raises alerts |
| Inbox / Comms | templates `inbox-triager` + channels | Drafts replies and sends after approval |
| Workspace specialists | `operative` + pack skills and tools | See Section 9 |
| Builder | `claude_code` / `opencode` | Internal development tasks; Owner only and sandboxed |

### 8.2 Automations

A new `automations/` package built on `scheduler/`, `workflow/` and the event bus.

- **Triggers:** cron (exists), webhook from an integration (Shopify order, Stripe payment, form submission), data change (a connector sync), threshold ("ROAS < 1.5", "stock < 20"), or a manual request.
- **Steps:** use the existing workflow DAG (agent, tool, condition, parallel, loop nodes) and add **approval nodes** and **wait/retry nodes**.
- **Execution:** a durable job queue (Redis + **arq** or **Dramatiq**; or Temporal at larger scale) with per-workspace concurrency limits, retries and dead-letter handling. Replaces in-process threads for hosted mode.

### 8.3 Approval center

Extends the existing `ApprovalStore`, `/v1/approvals` routes and `ApprovalBell`.

- **Risk policy per workspace:**
  - *Trivial / low:* auto-run (reading data, drafting).
  - *Medium:* operator approval (sending messages, editing listings).
  - *High:* Owner approval and an extra confirmation (spending money, changing prices in bulk, refunds, ad budgets, payments, regulated content).
- **Approve from anywhere:** desktop, web, WhatsApp, Telegram or Slack (channels exist), with signed one-time approval links. Voice approval only for low and medium actions; high-risk actions need a tap or click.
- **Each approval card shows:**
  - What, why, cost and impact.
  - A diff or preview of the change.
  - The agent's reasoning summary.
  - Expiry, with an "always allow this for 7 days" option.
- **Fix:** `requires_confirmation` tools pause the agent and create an approval request instead of failing (Section 3.2).
- **Kill switch per workspace:** pause all agents and automations instantly.

---

## 9. Business workspace modules

Each business is a **workspace pack**: a versioned bundle of

- an MCP and integration manifest,
- agent templates,
- skills (SOPs),
- automations,
- dashboard widgets,
- compliance rules, and
- default approval policies.

Packs install into a workspace from a catalogue. The format extends the existing `recipes/` and `operators/` TOML.

### 9.1 E-commerce (dropshipping, Shopify)

- **Integrations:**
  - Store: **Shopify** (Admin API / official MCP).
  - Ads: Meta Ads, TikTok Ads, Google Ads.
  - Social publishing: OmniSocial or Buffer.
  - Supplier messaging: WhatsApp (channel exists).
  - Payments: Stripe/PayPal (read).
  - Email marketing: Klaviyo.
- **Agents:** Product Scout, Creative Producer (existing Higgsfield/ElevenLabs workflows can be called), Ads Analyst, Customer Service, Supplier Liaison.
- **Dashboards:** revenue, orders, ad spend, ROAS/CPA, conversion rate, top products, refund rate, stock alerts.
- **Approvals:** ad budget changes, price changes, refunds and supplier orders are high risk.

### 9.2 Shipping container sales

- **Integrations:**
  - CRM: HubSpot, Pipedrive, or a built-in light CRM.
  - Email/SMS/WhatsApp (existing channels).
  - Documents: DocuSign or Dropbox Sign for contracts; Google Drive.
  - Invoicing: QuickBooks or Xero.
  - Freight: a freight or trucking quote API where available.
  - Maps: Google Maps (key already supported) for delivery distance.
- **Agents:** Lead Qualifier, Quote Builder (container type and condition, depot, delivery distance), Follow-up Agent, Inventory & Depot Tracker.
- **Dashboards:** pipeline by stage, quotes sent and won, inventory by depot and grade, margin per unit, delivery schedule.
- **Approvals:** quotes above a threshold, contracts and discounts.

### 9.3 Online finance

- **Integrations:**
  - Banking (read-only): **Plaid**.
  - Accounting: QuickBooks / Xero.
  - Payments: Stripe.
  - Brokerage (read-only first): Alpaca / Interactive Brokers.
  - Market data: Polygon/Massive or similar; existing `fx_macro_data` tool.
- **Agents:** Bookkeeper (categorises transactions, reconciles), Cash-flow Forecaster, Market Research Analyst, Report Writer.
- **Dashboards:** cash position, burn and runway, P&L by business, receivables and payables, portfolio summary.
- **Hard rules:**
  - Read-only by default.
  - **No autonomous trading or money movement.** Every transfer, payment or trade needs Owner approval with a second factor.
  - Outputs are labelled "information, not financial advice".
  - If you manage money for others, licensing and regulation apply; talk to a professional before building client-facing features.

### 9.4 Online education

- **Integrations:**
  - Course platform: Kajabi, Teachable, Thinkific, Skool, or a self-hosted LMS.
  - Payments: Stripe.
  - Email marketing: ConvertKit/Kit, Mailchimp.
  - Video and community: YouTube, Vimeo, Discord, Circle.
  - Scheduling: Calendly.
- **Agents:** Curriculum Designer, Content Producer (scripts, slides, voiceover via TTS), Student Success (answers questions from course material with citations, using the existing hybrid search), Launch Marketer.
- **Dashboards:** enrolments, completion rates, revenue, refunds, engagement, support queue.

### 9.5 Licensed peptide business (regulated)

The highest-risk workspace. It gets the strictest defaults.

- **Integrations:**
  - Store: Shopify or WooCommerce (check payment-processor policy; many processors restrict this category).
  - CRM.
  - Quality documents: certificates of analysis, lot and batch tracking, in a document store.
  - Inventory and cold-chain logging.
  - Compliance document library.
- **Agents:** Compliance Reviewer (checks every outward-facing text against a rulebook), Inventory & Lot Tracker, Customer Service (scripted, limited), Regulatory Watch (monitors FDA/FTC and state rule changes with the research agent).
- **Hard rules (enforced by the guardrails engine and approval policy):**
  - No medical, dosing or treatment claims generated by AI. Marketing and product copy **always** goes through the Compliance Reviewer and human approval.
  - Customer health information is treated as sensitive. If the business handles protected health information (for example through prescribing or clinical partners), a HIPAA-eligible setup is needed: a BAA-covered cloud and model provider, or local models only.
  - The workspace is set to **zero-data-retention or local models only**, full audit logging, and no cross-workspace memory.
  - Licences, labelling and sales restrictions depend on jurisdiction and product. **Confirm requirements with a regulatory attorney.** This plan provides controls, not legal advice.

### 9.6 Cross-workspace (Chief of Staff)

- **One morning briefing across all workspaces**, spoken in the British voice.
- **Universal search** across workspaces the user is a member of. Results are labelled by workspace and never mixed into another workspace's agent context.
- **Unified approval inbox** and calendar.

---

## 10. Phased implementation plan

Estimates assume one experienced full-stack developer working with AI assistance. Phases 3 and 4 can run in parallel with a second developer.

### Phase 0: Foundations and hygiene (1 week)

- Set up a branch and upstream-sync strategy: `main` tracks our product; a regular merge from `open-jarvis/OpenJarvis`; new code in new packages.
- Run the existing test suite and CI; record a baseline.
- Remove the legacy `desktop/` folder (77 MB binary). Turn analytics (PostHog/Supabase) **off by default**.
- Update the model catalogue to current models (Claude 5 family, current OpenAI/Gemini).
- Write architecture decision records for tenancy, voice transport, job queue and identity provider (Section 17).
- **Exit:** CI green, decisions recorded, repository clean.

> **Status: complete (2026-12-17).**
> - **Analytics:** turned out to be opt-in already. Phase 0 added a deployment-wide lock instead (`OPENJARVIS_DISABLE_ANALYTICS` / `DO_NOT_TRACK`, plus the frontend build flag `VITE_OPENJARVIS_DISABLE_ANALYTICS`); see ADR 0002.
> - **Models:** Claude Opus/Sonnet/Haiku 5.5 are added, with structured output fixed for models that reject a forced `tool_choice`.
> - **Not done:** the OpenAI and Gemini catalogue entries were left as they are, because their current model IDs and prices haven't been verified.
> - **Records:** ADRs are in `jarvis/adr/`, the baseline is in `jarvis/BASELINE.md`, and the upstream merge process is in `jarvis/UPSTREAM_SYNC.md`.

### Phase 1: Design system and new shell (2–3 weeks)

- Single token set (Section 6.2) in `frontend/src/index.css`; remove the duplicate token system; replace hard-coded colours.
- Load Geist Sans/Mono; set the type scale; update the shadcn primitives (button, input, dialog, select, tooltip, toast) and add card, tabs, badge, table, sheet and skeleton.
- New `AppShell`: left rail, workspace header, activity stream, command palette (reuse Cmd+K).
- **Intelligence core v1** (react-three-fiber) with idle, thinking and speaking states, driven by the existing `/v1/agents/events` WebSocket. Reduced-motion fallback.
- Restyle chat (keep tool-call cards, research timeline, X-ray footer). Move the approval bell to WebSocket updates.
- Split the 4k-line pages into feature modules.
- **Exit:** the existing features work in the new look; Lighthouse accessibility score ≥ 95; the core runs at 60 fps on a mid-range laptop.

> **Status: first pass ready for design review (2026-12-17).** Scope changed at the owner's request; see ADR 0007 and ADR 0008.
> - **Model:** each family member gets their own private install on their own computer. There are no shared accounts, and business workspaces come later.
> - **Done:**
>   - OS shell and navigation.
>   - Command screen with the animated core, in six states with a preview control.
>   - Palette and Geist font, dark by default.
>   - First-run name prompt.
>   - Assistant settings (personality, voice, AI provider, privacy), saved but not yet applied.
> - **Changed:** the core uses Canvas 2D instead of react-three-fiber (no new dependency).
> - **Not done yet:**
>   - removing the duplicate token system;
>   - restyling the shadcn primitives and the chat side panel;
>   - splitting the large pages;
>   - mobile navigation;
>   - Lighthouse and frame-rate checks.

### Phase 2: Identity and multi-tenant workspaces (3–4 weeks)

- `platform/` package: orgs, workspaces, users, memberships, roles, API keys, audit.
- **Storage interface** over the existing stores; Postgres + pgvector implementation with RLS; the SQLite implementation stays for local mode.
- Migrate the stores in priority order: sessions/conversations, agents, approvals, scheduler, memory/knowledge, traces.
- Identity provider integration; passkeys/TOTP for admins; workspace-scoped API keys; WebSocket auth per user.
- Per-workspace secrets vault (envelope encryption with a key-management service); move `cloud-keys.env` and `credentials.toml` into it in hosted mode.
- Server-side conversation storage plus sync; workspace switcher in the UI; members and roles screens.
- Per-workspace policies: allowed models and providers, monthly budget, tool allow-list, data-retention mode.
- **Isolation test suite:** automated tests that each user and workspace cannot read another's data through any API, the event socket, search or agent tools.
- **Exit:** two test organizations with several workspaces each, completely isolated; isolation tests in CI.

### Phase 3: Real-time voice (3 weeks, can overlap Phase 2)

> **Status (2026-12-17):** a first version is done ahead of schedule (ADR 0009). It is a hands-free talk loop in the browser using the existing batch speech endpoints. Default voice: Butler, an original older British gentleman voice on ElevenLabs, falling back to local Kokoro `bm_george`. Personality settings are applied as a system prompt. Still to do for this phase: streaming STT/TTS, talking over the assistant to interrupt, voice usage metering.
>
> **Wake word (2026-12-17):** "Hey Alfred" is done for Windows (ADR 0010). A background listener starts at login and detects the phrase on the computer, double-checking with Whisper. It opens or focuses Alfred, which greets the owner and listens. A one-click installer is in `scripts/windows`.


- LiveKit (self-hosted or Cloud) and a voice worker using LiveKit Agents; OpenJarvis agent as the LLM node.
- Streaming STT (Deepgram Nova-3; faster-whisper fallback); streaming TTS (ElevenLabs or Cartesia British voice; Kokoro `bm_george` fallback).
- Silero VAD, turn detection, barge-in; `voice.state` and audio-level events to the core.
- Voice mode UI (ambient full screen), push-to-talk, live transcript; per-user voice choice; voice usage metering.
- Desktop: global hotkey for all platforms; optional openWakeWord.
- **Exit:** median latency from end of speech to first audio under 800 ms in the cloud stack (under 1.5 s fully local); barge-in works reliably.

### Phase 4: Agents, automations and approval center (3 weeks)

- Chief-of-Staff agent; workspace specialist template format; per-workspace agent roster UI (refactor of `AgentsPage`).
- `automations/` package: triggers (cron, webhook, threshold, data change), DAG steps, approval and wait nodes; durable queue (Redis + arq/Dramatiq) and workers.
- Implement `daemon/gateway.py` properly as the per-workspace always-on worker host.
- Approval center v2: roles, risk policies, diff previews, approvals via WhatsApp/Telegram/Slack, kill switch; `requires_confirmation` waits for approval instead of failing.
- Memory v2: fact extractor on by default per workspace, user-visible "what I remember" panel with edit and delete, per-workspace knowledge base.
- **Exit:** an automation fires from a webhook, pauses for approval on a phone, resumes and logs the full trail.

### Phase 5: Dashboards and the first business pack (3 weeks)

- Dashboard framework: widget registry (KPI tile, time-series, table, funnel, map, alert list), per-workspace layouts, live updates over the event bus, data from integrations or the warehouse.
- **E-commerce pack first** (the most immediate need): Shopify, Meta Ads, social publishing, supplier WhatsApp; agents, automations and dashboards from Section 9.1.
- Pack format and installer (extends `recipes/` and `operators/`).
- **Exit:** a real store's KPIs live on the dashboard; the ad-budget change approval works end to end.

### Phase 6: Remaining business packs (6–8 weeks, about 1.5–2 weeks each)

- Container sales → education → finance (read-only) → peptides (with compliance review in place before launch).
- Each pack: integrations, agents, skills, automations, dashboards, approval policy, compliance rules, tests.
- **Exit:** each pack used by its business owner for 2 weeks with no isolation or approval incidents.

### Phase 7: Hardening, desktop and deployment (2–3 weeks)

- Desktop: split `lib.rs`; bundle or connect to the hosted backend (no `uv` needed); code-signing (Apple Developer ID and notarisation; Windows signing certificate); updater artifacts; tighter security policy and shell permissions.
- Mobile: polished responsive PWA with push notifications for approvals (native app later if needed).
- Observability: OpenTelemetry traces, error tracking (Sentry), uptime alerts, per-workspace cost dashboards.
- Security review: threat model, dependency scanning (CI already has static analysis), external penetration test before onboarding outside entrepreneurs; backups and restore drill.
- **Exit:** production deployment with backups, monitoring, signed desktop builds and a documented incident process.

**Total:** about 6–7 months for one developer; about 4 months for two.

The plan is designed so that something useful is delivered from Phase 1 onward. Each phase ends with a demo and a review gate for your approval.

---

## 11. Technologies and dependencies

| Area | Keep | Add |
|---|---|---|
| Backend | Python 3.11–3.13, FastAPI, uvicorn, pydantic, Rust extension (PyO3/maturin) | SQLAlchemy 2 / asyncpg, Alembic (migrations), Redis client, arq or Dramatiq, `livekit-agents`, `livekit-plugins-*`, `pgvector`, Authlib or the identity provider SDK, `cryptography` (already an optional extra), OpenTelemetry, Sentry SDK |
| Data | SQLite (local mode) | PostgreSQL 16+ with pgvector, Redis 7, S3-compatible object storage (AWS S3, Cloudflare R2, Backblaze B2), a key-management service |
| Frontend | React 19, Vite, Tailwind 4, shadcn/ui, Zustand, react-router, recharts, `motion`, lucide | `three`, `@react-three/fiber`, `@react-three/drei`, `@livekit/components-react` and `livekit-client`, TanStack Query (server state), Geist fonts (installed), a grid layout library for dashboards (`react-grid-layout`) |
| Desktop | Tauri 2 + plugins, OS keychain | Platform-specific global hotkeys, optional native wake word, code-signing toolchain |
| Voice | faster-whisper, Kokoro, Cartesia, ElevenLabs, Deepgram backends | Silero VAD, openWakeWord (or Porcupine), streaming adapters |
| Integrations | MCP client and server, channels, connectors | Vendor MCP servers (Shopify, Stripe, Notion, Google, and others), Plaid, QuickBooks/Xero, ad-platform SDKs, CRM SDKs |
| DevOps | Docker images, GitHub Actions, systemd/launchd | Docker Compose for the full stack (API, worker, Postgres, Redis, LiveKit), infrastructure-as-code (Terraform) for hosted mode |

---

## 12. API keys and accounts

Keys are stored **per workspace** in the vault. Never put them in the repository or chat.

| Purpose | Provider | Required? |
|---|---|---|
| Main LLM | Anthropic (Claude Opus/Sonnet/Haiku 5.5) and/or OpenAI; optional Google Gemini, OpenRouter | **One required** (or local models via Ollama) |
| Voice STT | Deepgram | Recommended (local fallback exists) |
| Voice TTS | ElevenLabs **or** Cartesia | Recommended (Kokoro local fallback) |
| Realtime transport | LiveKit Cloud (API key + secret), or self-hosted LiveKit | Required for real-time voice |
| Wake word | Picovoice access key (if Porcupine) | Optional |
| Web search | Tavily, Brave, or Firecrawl | Recommended |
| Identity | Clerk / WorkOS / Supabase (or self-hosted Keycloak) | Required for multi-user |
| Infrastructure | Hosting provider, managed Postgres, Redis, object storage, key-management service | Required for hosted mode |
| Monitoring | Sentry, uptime monitor | Recommended |
| E-commerce | Shopify app credentials (per store), Meta Marketing API, TikTok/Google Ads, Klaviyo | Per workspace |
| Container sales | HubSpot/Pipedrive, DocuSign/Dropbox Sign, QuickBooks/Xero, Google Maps | Per workspace |
| Finance | Plaid, QuickBooks/Xero, Stripe, brokerage API (read-only), market data | Per workspace |
| Education | Kajabi/Teachable/Thinkific, Stripe, Kit/Mailchimp, Calendly | Per workspace |
| Peptides | Shopify/WooCommerce, CRM, document storage; BAA-covered providers if handling protected health information | Per workspace |
| Messaging | WhatsApp Cloud API / Twilio / Telegram bot token / Slack app | For remote approvals and notifications |
| Code-signing | Apple Developer Program, Windows code-signing certificate | For distributing the desktop app |

---

## 13. Estimated operating costs

> These are rough planning ranges as of late 2026, based on typical public pricing tiers. **Check current vendor pricing before committing**; prices change often. Volume, model choice and how much voice is used change these numbers dramatically.

### 13.1 Fixed platform costs (monthly)

| Item | Lean (self-host where sensible) | Comfortable (managed) |
|---|---|---|
| App server + worker (VPS or PaaS) | $20–60 | $100–250 |
| Managed Postgres (+pgvector) | $0–25 | $50–150 |
| Redis | $0–10 | $15–50 |
| Object storage + backups | $5–15 | $20–50 |
| LiveKit (self-host on the same VPS vs. Cloud) | $0–20 | $50–200 (usage-based) |
| Identity provider | $0 (free tier / self-host) | $25–100 |
| Monitoring (Sentry, uptime) | $0–26 | $50–100 |
| Domain, email, key-management service | $5–15 | $10–30 |
| **Subtotal** | **about $30–170** | **about $320–930** |

### 13.2 Usage costs (per active user, monthly)

| Usage | Light | Heavy |
|---|---|---|
| LLM (mix of a frontier model for planning and a cheap or local model for routine work, with prompt caching) | $10–30 | $100–400+ |
| Voice: STT streaming (about $0.005–0.01/min) | 100 min → $1 | 1,500 min → $8–15 |
| Voice: premium TTS (roughly $0.03–0.15 per 1,000 characters depending on vendor and plan) | $5–22 (starter plans) | $99–330 (pro plans) |
| Web search / scraping | $0–10 | $30–100 |
| Background agents (scheduled monitors, digests) | $5–20 | $50–200 |

**Cost controls built into the plan:**

- Per-workspace budgets and alerts (extending `/v1/budget`).
- Router sends routine tasks to cheaper or local models.
- Prompt caching.
- Local Kokoro/faster-whisper fallback.
- Cost per message shown in the X-ray footer.

**Rough total for the first year** (you plus about 4 entrepreneurs, moderate voice use): **about $400–1,500/month**, dominated by LLM and premium voice use.

**One-off costs:**

- Apple Developer Program ($99/year) and a Windows code-signing certificate (about $200–500/year).
- An external penetration test before onboarding outside customers (about $3k–15k).
- A regulatory/legal review for the finance and peptide workspaces.

---

## 14. Security and compliance

### 14.1 Threat model highlights

| Threat | Control |
|---|---|
| Cross-tenant data leak | Postgres RLS, per-workspace vectors, per-workspace MCP credentials, isolation test suite in CI |
| Prompt injection from emails, web pages or supplier messages leading to harmful actions | Existing injection scanner + **taint tracking** (untrusted content cannot trigger high-risk tools without approval) + approval tiers |
| Secret exfiltration via the LLM | Secrets never placed in prompts; `credential_stripper`; output guardrails in `block` mode for hosted |
| Over-privileged agents | Existing capability policy per agent + per-workspace tool allow-lists; least privilege by default |
| Account takeover | Passkeys/TOTP for Owner and Admin, short sessions, device list, sign-in alerts |
| Malicious skills or MCP servers | Existing skill security scan; pin MCP server versions; run third-party servers in a sandbox (Docker); allow-list per workspace |
| Runaway costs | Budgets, rate limits (existing limiter), automation concurrency caps, kill switch |
| Voice spoofing | Voice cannot approve high-risk actions; approvals need an authenticated device |
| Data loss | Daily encrypted backups, point-in-time recovery for Postgres, quarterly restore drill |
| Supply chain | Lockfiles (`uv.lock`, `package-lock.json`), dependency scanning, signed releases |

### 14.2 Data protection

- Encryption in transit (TLS everywhere, WebRTC DTLS-SRTP) and at rest (database and storage encryption, plus envelope-encrypted secrets).
- **Data-retention modes per workspace:** standard; zero-retention providers only; local models only.
- Users can see, export and delete their memory and data (GDPR/CCPA-style controls).
- The existing Merkle-chained audit log is extended with user, workspace, action and approval records, exportable for compliance review.

### 14.3 Regulated domains

- **Finance:** read-only by default; no autonomous money movement; disclaimers; investment-advice or money-management services for others need licences.
- **Peptides:** compliance review on every outward-facing text; no health claims; HIPAA posture if handling protected health information; jurisdiction-specific licensing.

**Both need professional legal review.** This plan supplies technical controls only.

---

## 15. Deployment options

| Option | Description | Best for | Trade-offs |
|---|---|---|---|
| **A. Local desktop** | Tauri app + local backend + Ollama/Kokoro; one folder per workspace | Personal use, maximum privacy | No multi-user; the machine must be on for automations; limited by local hardware |
| **B. Hosted (recommended for multi-user)** | Gateway + workers + Postgres/Redis/LiveKit on a cloud provider; desktop and web clients connect to it | Multiple entrepreneurs, always-on automations, mobile access | Monthly cost; you operate the service (backups, security) |
| **C. Hybrid** | Hosted control plane + optional **local inference nodes** (a home GPU box running Ollama/vLLM) reached over a secure tunnel (Tailscale or Cloudflare Tunnel; `tunnel_cmd.py` already exists) | Lower LLM costs and privacy for sensitive workspaces | More moving parts |

**Hosting choices:**

- **Simplest:** Render (a blueprint already exists), Railway, or Fly.io, with managed Postgres (Neon/Supabase), Upstash Redis and LiveKit Cloud.
- **Best value and control:** a Hetzner or DigitalOcean VPS with Docker Compose (API, worker, Postgres, Redis, LiveKit, Caddy for TLS).
- **Enterprise or HIPAA-ready:** AWS (ECS/Fargate, RDS Postgres, ElastiCache, S3, KMS) under a BAA.

**Recommended path:**

1. Phases 0–1 run locally.
2. From Phase 2, run a **single VPS with Docker Compose** for staging.
3. Move to managed services (or AWS) before onboarding entrepreneurs outside your own businesses, or immediately for the peptide workspace if it handles protected health information.

---

## 16. Risks

| Risk | Mitigation |
|---|---|
| Upstream OpenJarvis changes create merge conflicts | New code in new packages; minimal edits to upstream files; merge upstream regularly (monthly); the storage interface hides store changes |
| Scope creep (five businesses at once) | One pack at a time; e-commerce first; strict phase gates |
| Voice latency or quality disappoints | LiveKit + streaming vendors; measure from day one; optional speech-to-speech mode |
| Multi-tenancy bugs | Database-level RLS (not only app checks) and an isolation test suite in CI from Phase 2 |
| Costs exceed expectations | Budgets and alerts, routing to cheaper models, local fallbacks |
| Regulatory exposure (finance, peptides) | Read-only defaults, compliance agent + human approval, legal review before launch |
| Trademark/IP (JARVIS, Iron Man, Matrix) | Original product name and visuals for any commercial offering; licensed voices only |
| Agents taking wrong actions | Approval tiers, dry-run previews, kill switch, audit trail, per-workspace budgets |

---

## 17. Decisions needed before Phase 1

1. **Deployment:** Hosted multi-user (B), hybrid (C), or stay local-first (A) for now? *Recommendation: B, with C as an option for the peptide/finance workspaces.*
2. **Who are the users in year one?** Only you and your own businesses, or also outside entrepreneurs (which raises the bar for security, billing and legal)?
3. **Identity provider:** managed (Clerk/WorkOS/Supabase) or self-hosted (Keycloak/Authentik)? *Recommendation: managed, to start.*
4. **Primary LLM provider(s):** Anthropic, OpenAI, both, or local-first? *Recommendation: Claude as the main model with routing to cheaper or local models for routine tasks.*
5. **Voice vendor and voice:** ElevenLabs vs. Cartesia, and male vs. female British voice (or both as options). We can produce short samples of candidate voices for you to choose from.
6. **First business pack:** e-commerce (recommended), or another?
7. **Product name** for anything shared beyond personal use (see Section 6.5).
8. **Budget ceiling** per month for infrastructure and AI usage.
9. **Peptide workspace:** will it handle customer health information (protected health information)? This determines whether HIPAA-eligible infrastructure is required from day one.

---

*Prepared from a direct audit of the repository code (server, agents, tools, memory, speech, security, frontend and desktop). Nothing has been implemented yet; this document is for review and approval.*
