# Staying mergeable with upstream OpenJarvis

This repository is a fork of
[`open-jarvis/OpenJarvis`](https://github.com/open-jarvis/OpenJarvis). Upstream
ships fixes and new engines, agents and connectors often. We want those
improvements without painful merges, so the fork follows the rules below
(see [ADR 0001](adr/0001-fork-and-upstream-strategy.md)).

## Rules for new code

1. **New features go in new packages.**
   - Backend: `src/openjarvis/personal/` (owner's name and assistant settings; avoid `platform/`, which shadows the standard library), `src/openjarvis/realtime/` (voice), `src/openjarvis/automations/`, `src/openjarvis/workspaces/` (business packs).
   - Frontend: `frontend/src/os/` (new shell, design system, core).
2. **Extend through registries, not by editing upstream classes.** Use `AgentRegistry`, `ToolRegistry`, `ConnectorRegistry`, `TTSRegistry`, `SpeechRegistry`, `MemoryRegistry`, and so on.
3. **When an upstream file must change, keep the change small**, and mark it with a comment containing `jarvis-os:` so it is easy to find during merges:
   ```python
   # jarvis-os: forward workspace_id so stores can scope rows.
   ```
4. **Fixes that would help upstream too** (bug fixes, model catalog updates, security hardening) should be written so they could be offered upstream as a pull request unchanged.
5. **Never reformat or reorder upstream files** in the same commit as a behaviour change.

## Merging upstream (monthly, or when a needed fix lands)

One-time setup in a local clone:

```bash
git remote add upstream https://github.com/open-jarvis/OpenJarvis.git
```

Each sync:

```bash
git fetch upstream
git checkout -b sync/upstream-$(date +%Y-%m-%d) origin/main
git merge --no-ff upstream/main
```

Resolve conflicts (search for `jarvis-os:` markers first), then run the checks below. Open a pull request into `main` titled `Sync upstream YYYY-MM-DD`.

```bash
uv sync --extra dev --extra framework-comparison --extra server --extra inference-cloud
uv run maturin develop -m rust/crates/openjarvis-python/Cargo.toml
uv run ruff check src/ tests/
uv run pytest tests/ -n auto -q -m "not live and not cloud and not hub"
(cd frontend && npm ci && npm test && npm run build)
```

Compare the result against [`BASELINE.md`](BASELINE.md); any new failure must be explained before merging.

## Files this fork has changed in upstream code

Keep this list current. It is the checklist for every upstream merge.

| File | Change | Phase |
|---|---|---|
| `src/openjarvis/analytics/identity.py`, `analytics/__init__.py` | Deployment-wide analytics lock (`OPENJARVIS_DISABLE_ANALYTICS` / `DO_NOT_TRACK`) | 0 |
| `src/openjarvis/server/analytics_routes.py` | Reports the lock; refuses opt-in while locked | 0 |
| `src/openjarvis/cli/_analytics_consent.py` | Skips the consent prompt while locked | 0 |
| `scripts/install/install.sh` | Installer honours the lock | 0 |
| `frontend/src/lib/analytics.ts`, `analytics-invitation.ts`, `vite-env.d.ts` | Build flag `VITE_OPENJARVIS_DISABLE_ANALYTICS` | 0 |
| `src/openjarvis/engine/cloud.py` | Claude 5.5 pricing and model list; structured output without forced `tool_choice` | 0 |
| `src/openjarvis/intelligence/model_catalog.py` | Claude Opus/Sonnet/Haiku 5.5 entries | 0 |
| `src/openjarvis/cli/_bootstrap.py` | Anthropic install default → `claude-opus-5-5` | 0 |
| `desktop/` | Deleted (legacy duplicate of `frontend/src-tauri`, with a 74 MB binary) | 0 |
| `src/openjarvis/server/app.py` | Registers the personal router (`/v1/personal`) | 1 |
| `frontend/src/App.tsx` | OS shell replaces `Layout`; Command at `/`, chat at `/chat`, assistant settings at `/assistant`; dark by default | 1 |
| `frontend/src/main.tsx`, `index.html`, `vite.config.ts` | Geist font and OS theme; dark default; PWA colours; fonts never inlined | 1 |
| `frontend/src/lib/store.ts` | Theme default `dark` | 1 |
| `frontend/src/components/Chat/InputArea.tsx` | Starts from a prompt typed on the Command screen | 1 |
| `frontend/src/components/Chat/InputArea.tsx` | `sendMessage(spoken?)` for voice turns, registered with `os/voice/bridge`; personality system message via `withPersonality` | voice |
| `src/openjarvis/server/api_routes.py` | Speech routes use the owner's voice settings (`personal.voice`); local voice fallback when a cloud voice fails | voice |
| `src/openjarvis/server/app.py` | Loads a saved ElevenLabs key at startup | voice |
| `tests/server/test_speech_routes.py` | Autouse fixture sets the owner's voice to "auto" so the config tests still apply | voice |
| `pyproject.toml`, `uv.lock` | New `wake` extra (onnxruntime, sounddevice, pystray, Pillow, faster-whisper) | wake |
| `.gitattributes` | Windows line endings for `*.cmd` and `*.ps1` | wake |
| `frontend/src/components/Sidebar/*`, `pages/GetStartedPage.tsx` | Chat route `/` → `/chat` | 1 |
| `frontend/src/lib/analytics-invitation.ts` | Server analytics lock also suppresses the first-run sharing dialog | 1 |
| `src/openjarvis/server/app.py` | Starts the modules runtime (`openjarvis.modules.runtime.start_modules`) after the personal router | store |
| `frontend/src/App.tsx` | Routes `/modules`, `/store`, `/approvals`, `/markets` | store, markets |
| `frontend/index.html`, `frontend/vite.config.ts`, `frontend/src/components/Chat/InputArea.tsx` | User-facing name ALFRED (title, app manifest, message box placeholder) | alfred |
| `frontend/src/components/Chat/MessageBubble.tsx` | Only `$$…$$` is maths (`singleDollarTextMath: false`), so prices show as written | store |
| `frontend/src/lib/store.ts` | With no default model set, prefers a Claude model when one is listed (`preferredClaude`) | store |
| `frontend/src/App.tsx` | Routes `/notifications`, `/integrations`, `/workspaces` | A |
| `frontend/src/components/ApprovalBell.tsx` | Hidden while no agent tool call waits (the OS shell has its own notifications bell) | A |
| `pyproject.toml`, `uv.lock` | New `alfred` extra (`keyring` on Windows) | A |
| `.github/workflows/secret-scan.yml`, `.gitleaks.toml` | New: gitleaks secret scan on every push and pull request | A |
| `frontend/src/App.tsx` | Routes `/executive`, `/memory`, `/costs` | B |
| `tests/personal/test_store_module.py` | Executive tools are always present, so tool-set checks subtract them | B |
| `frontend/src/App.tsx` | Route `/my-health` (not `/health`, which is the server's status endpoint) | C |
| `pyproject.toml`, `uv.lock` | `alfred` extra adds `cryptography` (health data encrypted at rest) | C |
| `tests/personal/test_integrations.py`, `tests/personal/test_store_module.py` | LibreLinkUp is no longer "planned"; the coming-soon module example is now `research` | C |
| `frontend/src/App.tsx` | Routes `/email`, `/ops` | D |
| `tests/personal/test_integrations.py` | Gmail is no longer "planned" (the Email module, `email`); the planned example is now `market_candles` | D |
| `tests/personal/test_store_module.py` | Store insight tools join the expected tool set | D |
| `src/openjarvis/modules/workspaces.py` | Gives the Markets service the workspace's model writer (reports), as for Email | E |
| `src/openjarvis/modules/runtime.py` | Markets prompt note: indicators describe the past, news labels, a screen is not a ruling, funds named for indices | E |
| `src/openjarvis/modules/routes.py` | Markets routes for history key, research settings, technicals, fundamentals, screen, report, portfolio and holdings; symbols may contain `/` | E |
| `src/openjarvis/modules/integrations.py`, `tests/personal/test_integrations.py` | Twelve Data and SEC EDGAR lights replace the planned `market_candles`; the planned example is now `whatsapp_export` | E |
| `src/openjarvis/modules/registry.py` | WhatsApp and Content modules; Content replaces the planned `social` entry | F |
| `src/openjarvis/modules/runtime.py` | WhatsApp and Content services, tools, prompt notes, alerts and briefing lines | F |
| `src/openjarvis/modules/workspaces.py` | Gives the WhatsApp and Content services the workspace's model writer | F |
| `src/openjarvis/modules/routes.py` | Includes the WhatsApp and Content routers | F |
| `src/openjarvis/modules/integrations.py`, `tests/personal/test_integrations.py` | WhatsApp export and YouTube lights are built; WhatsApp Business, Instagram/TikTok and assisted browsing are planned for later; the planned example is now `assisted_browsing` | F |
| `src/openjarvis/modules/comms/store.py` | The encrypted store takes its key name and wording from the subclass (reused for chats and content) | F |
| `src/openjarvis/modules/store/service.py` | `units_sold(days)` for the supplier comparison | F |
| `frontend/src/App.tsx`, `frontend/src/os/shell/nav.ts`, `frontend/src/os/pages/ModulesPage.tsx` | Routes and navigation for `/whatsapp` and `/content` | F |
| `frontend/src/os/pages/ApprovalsPage.tsx` | Details keep their line breaks (content reviews show the script by section) | F |
| `src/openjarvis/modules/runtime.py` | Alert modules in one table (`ALERT_MODULES`); starts the background monitor with the server (off under pytest or `OPENJARVIS_MONITOR=0`) | G |
| `src/openjarvis/modules/workspaces.py` | Alerts split per module; `deliver()`; phone notifications, monitor and worker link per install; optional key store backend (for the worker) | G |
| `src/openjarvis/modules/notify.py` | `record()` and `since()` for alerts found elsewhere; new kinds: order spike, supplier quote, watchlist news, glucose pattern, service failing/back | G |
| `src/openjarvis/modules/routes.py` | `/background*` routes; `/alerts` takes `visible`; Markets `news_alert` setting; Integrations get phone/worker lights and 24/7 labels | G |
| `src/openjarvis/modules/integrations.py` | ntfy and cloud worker entries; `watched` label; Check sends a test or calls the worker | G |
| `src/openjarvis/modules/store/service.py`, `comms/service.py`, `markets/service.py`, `health/service.py` | New alerts: order spike, new supplier quote, watchlist news, glucose patterns | G |
| `frontend/src/App.tsx`, `frontend/src/os/shell/nav.ts` | Route and navigation for `/background` | G |
| `frontend/src/os/modules/alerts.ts`, `frontend/src/os/modules/api.ts` | Pop-up polling says whether the window is in view; background API | G |
| `frontend/src/os/pages/IntegrationsPage.tsx`, `frontend/src/os/pages/MarketsPage.tsx` | "Checked 24/7" labels; watchlist news choice | G |
| `src/openjarvis/modules/runtime.py` | `tool_groups()` per department; each group's tools logged by the Workforce; `rt.workforce` | H |
| `src/openjarvis/modules/model_router.py` | `AGENT` context variable recorded on each ledger entry; `spent_by_agent()` | H |
| `src/openjarvis/modules/workspaces.py` | Templates on create; Workforce per workspace; `workforce_delegate` when there is a team; hosted mode: per-person visible workspaces and active workspace, `chat_for()` | H |
| `src/openjarvis/modules/routes.py` | `/workforce*` and `/workspace-templates` routes; notifications and pop-ups filtered in hosted mode | H |
| `src/openjarvis/server/app.py` | Installs hosted mode (sign-in routes and gate) when `ALFRED_HOSTED=1` | H |
| `src/openjarvis/server/auth_middleware.py` | `check_bind_safety` accepts a hosted install (it has its own sign-in) | H |
| `tests/personal/test_store_module.py` | The delegate tool is left out of the expected store tool set | H |
| `frontend/src/App.tsx`, `frontend/src/os/shell/nav.ts`, `frontend/src/os/shell/Rail.tsx` | Routes for `/workforce` and `/sharing`; hosted menu hides owner pages and health; signed-in email at the foot | H |
| `frontend/src/os/shell/OsLayout.tsx` | Sign-in screen first on a hosted install | H |
| `frontend/src/App.tsx` | Upstream analytics opt-in pop-up never shown on a hosted install | H |
| `frontend/src/os/pages/WorkspacesPage.tsx` | Template picker; rename and delete follow the hosted role | H |
| `frontend/src/os/personal/Onboarding.tsx` | `Frame` exported for the sign-in screen | H |
