# ADR 0001: Fork layout and upstream strategy

- **Status:** Accepted (Phase 0)
- **Date:** 2026-12-17

## Context

This repository is a fork of `open-jarvis/OpenJarvis`. Upstream is active: about 181k lines of Python, frequent releases, and new engines, agents and connectors. We are adding large new subsystems: identity, tenancy, real-time voice, business packs and a new UI. If those were woven through upstream files, every upstream merge would become a large manual conflict resolution, and we would stop taking upstream fixes.

## Decision

- `main` is our product branch. Upstream is merged into it through a regular `sync/upstream-*` branch and pull request, monthly or on demand.
- New subsystems live in new packages (`platform/`, `realtime/`, `automations/`, `workspaces/`, `frontend/src/os/`) and plug in through the existing registries.
- Edits to upstream files are kept small, marked `jarvis-os:` in a comment, and listed in `jarvis/UPSTREAM_SYNC.md`.
- Generic improvements (bug fixes, model catalog updates, security hardening) are written so they could be sent upstream as-is.

## Consequences

- Merges stay mechanical and fast; we keep receiving upstream security and model updates.
- Some new code goes through adapter layers instead of editing upstream classes directly, which costs a little extra code.
- The `UPSTREAM_SYNC.md` change list must be kept current. Reviewers check it in every pull request that touches upstream files.
