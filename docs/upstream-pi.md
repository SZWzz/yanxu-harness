# Upstream pi: fork point and divergence

This package's agent loop and durable runtime descend from
`@earendil-works/pi-agent-core` **0.86.1** (published 2026-09-20). This file
records three facts that define the relationship, so a future maintainer does
not have to re-derive them; the source readings are npm's
`@earendil-works/pi-agent-core` version line (71 published versions,
0.86.1 → 1.10.0 as of 2026-12-11) and the `earendil-works/pi` repository's
`packages/agent/CHANGELOG.md` and `packages/durable/README.md`.

## 1. The fork point is 0.86.1

The 0.86.1 snapshot is the base this port was cut from: the model loop, the
provider proxy stream and — still inside `agent-core` at that version — the
durable runtime, the harness tools, sessions, compaction, skills and
telemetry schemas. The fork sits exactly one version before upstream's
`1.0.0` milestone.

## 2. Upstream 1.0.0 moved the durable layer out of agent-core

Upstream `1.0.0` (2026-10-01, breaking) removed the entire experimental
harness from `agent-core`: `AgentHarness`, sessions and session storage, the
durable runtime, the harness tools, compaction, skills, prompt templates,
system-prompt helpers, telemetry schemas and the `./harness/*` subpaths.
`agent-core` contracted to the `Agent` loop, the provider proxy stream and
the types. The durable runtime was split into the standalone package
`@earendil-works/pi-durable` (experimental, TypeScript).

Consequence: the 0.86.1 snapshot this fork ports **contains** the durable
runtime, and re-syncing to upstream 1.x **cannot get it back** — it no longer
lives in `agent-core`.

## 3. This fork keeps the durable layer and the effect boundary, and does not follow upstream

The port therefore evolves independently: it is not tracking
`@earendil-works/pi-agent-core` releases, and no upstream sync is promised.
The divergence is intentional and one-directional. This build keeps the
durable runtime bundled with the loop, plus the host-side effect boundary —
the operation ledger, approval binding, receipts and the reconciliation
barrier ("stop when the effect cannot be proven", not "re-run and bet on
deduplication").

The boundary is worth naming against the closest same-layer project,
`@earendil-works/pi-durable`: its tool-side-effect model is
**target-side idempotency plus replay** — an idempotency key memoized before
the external call, a crashed replay-safe tool re-run, and the external
system's own deduplication as the final guarantee. It carries no host-side
operation ledger, no evidence sealing, no reconciliation barrier and no
approval binding. This fork stops at that first line and adds the second:
an effect that cannot be proven is not re-run — it is held, and reconciled
with business evidence, instead.
