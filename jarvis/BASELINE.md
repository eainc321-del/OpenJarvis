# Phase 0 baseline

Recorded on 2026-12-17 on branch `claude/tender-davinci-3kbs1l`, after the Phase 0 changes. Use this to judge whether later work (or an upstream merge) broke anything.

## Environment

- Linux x86_64, 4 cores, Python 3.13, Rust extension built with `maturin develop`.
- Node 22.23, npm 11 (the frontend requires npm ≥ 11.19, as CI pins; npm 10 refuses `npm ci`).

## Python

Run the same way CI does:

```bash
uv sync --extra dev --extra framework-comparison --extra server --extra inference-cloud
uv run maturin develop -m rust/crates/openjarvis-python/Cargo.toml
uv run pytest tests/ -n auto -q -m "not live and not cloud and not hub"
uv run ruff check src/ tests/
uv run ruff format --check src/ tests/
```

| Check | Result |
|---|---|
| pytest | **10,239 passed**, 76 skipped, 1 failed (environment-only, see below), about 50 s on 4 workers |
| ruff check | passed |
| ruff format --check | passed (1,442 files) |

**Known environment-only failure:** `tests/deployment/test_windows_arm64_desktop.py::test_stages_arm64_runtime_without_unzip`.
- The test runs a shell script with `PATH` reduced to symlinks of a few system tools.
- The sandbox this baseline was recorded in replaces `rm` with a guard script that cannot run under that reduced `PATH`.
- The test also fails on the unchanged upstream code in the same sandbox. It passes on GitHub's CI runners.

## Frontend

```bash
cd frontend
npm ci      # with npm 11
npm test
npm run build
```

| Check | Result |
|---|---|
| vitest | **162 passed** (27 files) |
| `tsc -b && vite build` | passed |
| Build with `VITE_OPENJARVIS_DISABLE_ANALYTICS=1` | passed |

## Tests added in Phase 0

| File | Covers |
|---|---|
| `tests/analytics/test_deployment_lock.py` (18 tests) | `OPENJARVIS_DISABLE_ANALYTICS` / `DO_NOT_TRACK` lock across config, client, HTTP routes and `jarvis init` |
| `tests/engine/test_anthropic_claude_5_5.py` (12 tests) | Claude 5.5 catalog entries, pricing (including Haiku 5.5's long-prompt tier), structured output via `output_config` instead of the forced tool choice these models reject |
| `frontend/src/lib/analytics-invitation.test.ts` (+1 test) | Build flag suppresses the consent dialog |
