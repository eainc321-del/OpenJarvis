# ADR 0006: Background job queue

- **Status:** Proposed (to be finalised at the start of Phase 4)
- **Date:** 2026-12-17

## Context

Background work currently runs in in-process threads:
- the scheduler polls every 60 s;
- agent ticks, connector syncs and the memory extractor each run their own threads;
- spawned sub-agents are tracked in an in-memory dict;
- `daemon/gateway.py` is a stub.

Hosted multi-workspace automations need jobs that:
- survive restarts;
- retry with backoff;
- respect per-workspace concurrency and budgets;
- can pause for human approval and resume later.

## Options

| Option | Pros | Cons |
|---|---|---|
| Redis + arq (asyncio) | Small, async-native, simple | Fewer built-in workflow features |
| Redis + Dramatiq | Mature, retries and rate limits built in | Thread/process based |
| Temporal | Durable workflows with long waits (approvals) as a first-class concept | Heavy to operate; overkill at first |
| Postgres-backed queue (e.g. procrastinate) | No Redis needed | Ties queue load to the main database |

## Proposed decision

- **Redis + arq** for Phase 4, behind a small `automations/queue` interface.
- Approval waits are modelled as a job that stores its state in Postgres, then re-enqueues when the approval arrives, rather than sleeping inside a worker.
- Keep the existing in-process scheduler for local desktop mode.
- Revisit Temporal if automations grow into long multi-day workflows.

## Consequences

- Adds Redis to hosted deployments (also useful for WebSocket fan-out across server instances).
- `daemon/gateway.py` becomes the per-workspace worker host that consumes the queue.
