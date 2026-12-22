# Changelog

All notable changes to this package are recorded here. This project is an alpha:
breaking changes are allowed between versions, and **persistent formats still
require a migration or an explicit refusal** — an alpha is not a licence to drop
a user's existing session (see `docs/contract.md` and `docs/recovery.md`).

## 0.8.0a1 — dynamic groups, ACTOR budgets, multi-depth trees and multi-agent evals (2026-12-22)

* New optional subpackage `yanxu_harness.groups`:
  * Pure deterministic topologies (`CoordinationTopology`): `RoundRobinTopology`,
    `RouterTopology`, `FanoutGatherTopology` (round-tagged barrier rejecting stale
    outcomes), and `HandoffTopology` (bounded handoffs with durable
    `HandoffReceipt`).
  * Declarative `ActorProfile` (credential refusal, `intersect_tools` never
    widening host deployment, `profile.digest`) and durable `TurnCircuitBreaker`
    (total turns, per-actor turns, consecutive same actor, ping-pong cycles).
  * Composition-based `GroupStore` (`MemoryGroupStore` and `SqliteGroupStore`
    standalone or `.attach(control_store)` without adding a fifth mixin to
    `SqliteControlStore`), independent `GROUP_STORE_SCHEMA_VERSION = 1`, CAS
    `control_version`, read-only safety, and unknown-version refusal.
  * `GroupDriver` (single-transaction commit of snapshot, turn, handoff receipt,
    and peer-message wake when attached; loud refusal for unattached separate
    SQLite databases) and `GroupController` (`pause_actor`, `resume_actor`,
    `inject_moderator_message`, and `rewind_to_turn` with explicit
    `external_effects_not_reverted=True`).
* `tasks/budgets.py`: adds `BudgetOwnerKind.ACTOR` and `actor_budget_owner()`.
* `tasks/children.py`: hardens `max_depth >= 2` governance with ancestor cycle
  detection, monotonic tool/budget ceiling checks against the parent's committed
  `ChildAuthorization`, monotonic `deadline_at` tightening, and recursive
  `cancel_subtree` / `settle_children_on_parent_stop` across `WAITING_MESSAGE`
  and `PAUSED` descendants.
* `evals/multi_agent.py`: adds offline probes `run_scope_leak_probe`,
  `check_handoff_context_integrity`, `detect_deadlock_or_ping_pong`, and
  `compare_multi_agent_replay`.
* Offline example `examples/23_group_topologies.py` and regression test
  `tests/test_examples_groups.py`.
* New twelve-name top-level facade: `Harness`, `RunRequest`, `RunContext`,
  `Principal`, `tool`, `ToolDefinition`, `EffectBoundary`, `ApprovalStatus`,
  `Store`, `provider`, `RunOutcome`, `HarnessError` (plus `__version__`),
  imported lazily (PEP 562) — `import yanxu_harness` stays as cheap as before,
  and only the name a caller actually touches pulls its module in.
* `yanxu_harness.quick`: `tool` (one function into a `ToolDefinition`; a write
  needs its `preview`, because an approval binds to what the approver saw),
  `provider` (a real-model `stream_fn` from a model name; the key is read from
  the environment variable *named* by `api_key_env` and handed over as a
  `SecretReference`, never written to a config, an event or a log line),
  `Store` (the three SQLite ledgers under one directory) and `Harness` —
  `DefaultHarness` with quickstart `tools=[ToolDefinition, ...]` plus `store=`
  wiring. Mixing `ToolDefinition` and core `ToolSpec` adapters in one harness
  is refused rather than half-wired; anything that is not a `ToolDefinition`
  passes through unchanged.
* `yanxu_harness.effect_boundary`: `EffectBoundary` — the effect boundary
  without a run: ledger, approval and receipt for one tool call from an
  application that does not run the model loop. It owns no lease and no
  dispatch budget; before dispatching anything it asks the ledger for the
  owner's unsettled operations (an admitted intent with no receipt — the
  crash window) and refuses if another is still open (`OwnerBarrierBlocked`,
  a `HarnessError`). The reconciliation decision — business evidence, then the
  ledger's `promote` — stays the host's.
* A run record whose nested execution snapshot carries a schema version this
  build does not support is now refused at the read boundary
  (`RunRecord.from_record`), instead of handing the host a projection from a
  layout it does not understand.
* No change to the existing Run/Task/Plan persistence formats: the execution
  state codec is still schema 5 (this build writes 5 and reads 1–5), and the
  module-level typed API under `yanxu_harness.runtime`, `.tools`, `.storage`,
  `.context` and the rest of the module tree is unchanged — it is the
  advanced surface, not a second facade.
* Contract: the facade section, the `Harness` same-name split, the version-5
  execution-state history entry and the facade test coverage are recorded in
  `docs/contract.md`; the fork's relationship to upstream pi is recorded in
  `docs/upstream-pi.md`; the runnable quickstart is
  `examples/24_quickstart_facade.py`.

## 0.7.0a2 — multi-agent hardening: P0–P2 fixes (2026-12-22)

* **P0-1 (cross-namespace isolation)**: `register_actor` and `post_peer_message`
  now refuse binding or waking a task whose `namespace` differs from the group's
  `namespace` in both `MemoryControlStore` and `SqliteControlStore`.
* **P0-2 (immediate wake without TTL stall)**: transitioning a task to
  `WAITING`, `WAITING_MESSAGE`, or `PAUSED` via `save_task` /
  `save_task_with_notices` now clears its active `task_claims` row in the same
  transaction while preserving monotonic fencing counters, so a woken actor can
  be claimed immediately before the old claim TTL expires.
* **P0-3 (Event v2 persistence)**: `StoredEvent`, `InMemoryPersistence`,
  `SqlitePersistence`, `MemoryControlStore`, and `default_harness` now persist
  and replay `group_id`, `actor_id`, `causation_event_id`, and `visibility`.
  `SqlitePersistence` adds backward-compatible columns on writable open and
  reads legacy 5-column `events` tables untouched in `read_only=True` mode.
* **P1-4 (composition-based atomic blackboard + peer wake)**: adds
  `SqliteBlackboardStore.attach(control_store)` (reusing the control store's
  connection and lock without adding a fifth mixin) and
  `put_and_post_peer_message()` to commit a CAS blackboard write and peer wake
  in one SQLite transaction, loudly refusing unattached separate databases.
* **P1-5 (naming collision)**: introduces `CompartmentVisibilityPolicy` to avoid
  colliding with `yanxu_harness.tools.VisibilityPolicy` (keeping
  `VisibilityPolicy` as a compatibility alias in `yanxu_harness.context`).
* **P1-6 (`assert_no_scope_leak` coverage)**: recursively scans objects exposing
  `to_record()` / `as_dict()` (such as `PeerMessage` and `EventEnvelope`) with
  cycle protection to prevent silent false negatives.
* **P1-7 / P1-8 (strict validation)**: `post_peer_message` now requires a
  registered sender and rejects explicit non-coordinator recipients on
  `COORDINATOR_ONLY` messages; `tasks/types.py:_require_version` now refuses
  `None`, `bool`, and non-int values instead of coercing them.
* **P2 (projector guard, docs, and regression test)**: `ActorViewProjector`
  refuses to drop system/instructions fragments unless
  `allow_drop_instructions=True`; adds
  `tests/test_examples_peer_mailbox.py`; adds the authoritative SQLite store
  boundary table and composition-over-mixin direction in
  `docs/current-harness-architecture.zh-CN.md`; aligns version notes across
  `README.md`, `README.zh-CN.md`, `SUPPORT.md`, `docs/README.md`, and
  `docs/contract.md`; raises the curated public API cap in `test_public_api.py`
  to `< 280`.

## 0.7.0a1 — multi-agent message and view foundation (2026-12-22)

* Causal event envelope v2 (`EVENT_SCHEMA_VERSION = 2`,
  `SUPPORTED_EVENT_VERSIONS = (1, 2)`): adds `EventVisibility`
  (`public / private / host_only`), optional `group_id`, `actor_id`, and
  `causation_event_id`, `Event.to_record()` / `from_record()` with v1 backward
  read compatibility and unknown-version refusal, and `assert_public_event()` to
  block non-public events from entering public fanout streams. `EventEnvelope`
  accepts the same optional causal fields while keeping v1 records compact.
* Compartments, blackboard, scratchpad, and view projection
  (`yanxu_harness.context.compartments`): adds `CompartmentScope`,
  `VisibilityScope`, `VisibilityPolicy`, `BlackboardEntry`, `BlackboardStore`
  (`InMemoryBlackboardStore` and durable `SqliteBlackboardStore` with independent
  `BLACKBOARD_SCHEMA_VERSION = 1`, CAS `revision`, read-only safety, and unknown
  version refusal), owner-only `PrivateScratchpad` wrapping `NoteLedger`, and
  `ActorViewProjector` (drops hidden tool-call/result fragments atomically).
* Cross-compartment isolation test fixtures (`yanxu_harness.testing.isolation`):
  adds `LeakFinding`, `ScopeLeakReport`, `assert_no_scope_leak()`, and the shared
  `check_blackboard_contract()` suite.
* Wakeable actor lifecycle and transactional peer mailbox (`yanxu_harness.tasks`):
  adds `TaskStatus.WAITING_MESSAGE` and `TaskStatus.PAUSED` (non-terminal, hold no
  execution slot, preserve terminal immutability), `GroupRecord`, `ActorSpec`,
  `MessageVisibility`, `PeerMessage`, `PeerMessagingStore`, and opt-in
  `SqlitePeerMessagingMixin` / `MemoryPeerMessagingMixin`
  (`enable_peer_messaging=True`, independent `PEER_STORE_SCHEMA_VERSION = 1`).
  `post_peer_message` atomically persists the message, monotonic per-group
  sequence, idempotency digest, per-recipient deliveries,
  `ControlOutboxEntry(kind="peer_message")`, and `WAITING_MESSAGE -> QUEUED`
  wake transitions so `LocalWorker` schedules woken actors without reviving
  terminal tasks.
* Offline example `examples/22_peer_mailbox_compartments.py` and multi-agent
  roadmap `docs/multi-agent-roadmap.zh-CN.md` covering `0.7.0a1`–`0.9.0-alpha`.

## 0.6.0a1 — session goals and bounded rounds (2026-12-14)

* Optional `yanxu_harness.goals`: one durable objective per
  `(namespace, session_id)` with `active/paused/completed/blocked/cancelled`
  states, control-version CAS, idempotent request stamps and an append-only audit
  trail. `completed`/`cancelled` are terminal; `blocked` is resumable only by a
  trusted host action.
* A bounded round driver. Each round is one existing `Harness.start` invocation —
  no second model loop, no background daemon and no second operation ledger.
  `begin_round` commits before dispatch; `settle_round` accepts only terminal run
  statuses; a suspended or missing run keeps the round open and stops the driver.
* `MemoryGoalStore` and `SqliteGoalStore` with an independent schema version,
  request deduplication, live-goal uniqueness, read-only refusal and unknown
  version refusal. A host can implement the `GoalStore` port instead.
* Reference `create_goal` / `get_goal` / `update_goal` tools with previews,
  `WRITE`/`READ` effects, identity taken from `RunContext`, and refusals returned
  as explicit `FAILED` results instead of `UNKNOWN`. `GoalControlPolicy` is a
  reference wrapper that relaxes only goal-control tools.
* Offline two-round example (`examples/21_goal_rounds.py`) through the real
  harness, gateway, receipts and SQLite store; focused contract, store, service,
  tool, driver and crash-recovery tests.
* No change to the existing Run/Task/Plan persistence formats; deployments that
  do not import `yanxu_harness.goals` keep the previous behaviour.

## 0.5.0a1 — governed Plans, shared budgets and Step context (2026-10-30)

* Optional immutable, revisioned Plan/DAG definitions with trusted approvals,
  atomic Step/Task admission, evidence-based acceptance, pause/cancel/replan,
  bounded reconciliation, and durable outbox delivery. Task completion alone
  does not unlock dependencies.
* Host-resolved execution bindings persist the approved deployment identity;
  model and tool dispatch recheck actual scope, including after async budget
  reservation. Existing receipts remain readable without repeating handlers.
* Opt-in typed budgets cover Plan, Task-root and child-grant scopes atomically.
  Policies use versioned CAS, integer units and explicit hard-bound capabilities;
  unresolved spend retains coverage across retries, revisions and recovery.
* Step context combines bounded, versioned materials with provenance and source
  rechecks through the existing ContextController and Provider request path.
  Full transcripts remain separate from request projections.
* Read-only Plan and budget diagnostics, optional correlated timeline ports,
  deterministic timeline evaluation fixtures, and examples 15–20. Timeline
  fixtures do not establish real-model quality or replay external effects.
* Repair cancellation-before-dispatch and stop-hook boundaries, WorkResult
  serialization, concurrent budget policy changes, handler-phase accounting,
  and cancellation-safe reservation recovery and receipt settlement.
* Plan control schema is 3 and typed-budget schema is 2. Capabilities require
  explicit enablement; writable upgrades are transactional, read-only paths
  refuse unsupported migrations, and no downgrade guarantee is introduced.
  Existing unbound Run/Task integrations remain independently usable.
* See [migration and release evidence](docs/release-0.5.0a1.zh-CN.md).

## 0.4.0a1 — explicit extension packs, public alpha distribution (2026-10-21)

* Versioned, bounded extension manifests and explicit host factories/bindings;
  pure planning and atomic assembly of tools, skills and optional MCP tools.
* Frozen deployments with scoped dispatch guards, revocation, owner-aware lifecycle,
  reverse cleanup and public-safe close reports. Local tools and borrowed MCP
  adapters follow the same deployment boundaries.
* Deployment identity joins the configuration fingerprint compared by real SQLite
  recovery. Host config cannot overwrite it; a matching deployment can recover
  across processes while drift refuses further tool/model dispatch.
* Two reference packs, examples 13/14, developer documentation, independent probes
  and installed-artifact gates. EXT-R1–R7 are independently closed; see the
  [review record](docs/extensions-independent-review.zh-CN.md).
* Manual APIs and persisted schema versions remain unchanged. Python 3.10 startup
  and cleanup deadlines preserve the resource owner task; the real interpreter
  run exposed and fixed a task-group close failure. See the
  [release preparation record](docs/release-0.4.0a1.zh-CN.md) for interpreter-specific evidence.
* Windows recovery provenance checks use native path components. The MCP recovery
  example closes every SQLite store before temporary-directory cleanup, including
  failure paths; failed example stderr is retained by the release verifier.
* Recovery and scheduler race tests coordinate on observed startup and claim
  boundaries, with delayed-start coverage, instead of relying on machine speed.

## 0.3.0a1 — MCP client adapter, public alpha distribution (2026-10-20)

The MCP implementation and all five independent-review findings have passed local
review. This alpha adds the optional client adapter and the public tool-result and
dispatch-guard hooks below. The alpha is packaged for distribution through PyPI.
See [the original local release record](docs/release-0.3.0a1.zh-CN.md) for artifact verification and
the host adoption results. Historical implementation gates below used `0.2.0a1`.

* **A neutral tool result.** `ToolExecutionResult` lets a handler declare
  `SUCCEEDED`/`FAILED`/`UNKNOWN` explicitly. Plain return values keep their previous
  meaning (a success), both ledgers normalise through one function, a declared success
  that cannot be stored becomes `UNKNOWN` for a mutating tool and `FAILED` for a
  read-only one, and the handler now sees the gateway's authoritative `operation_id`
  through `RunContext.for_operation` (a host-owned context is passed through unchanged
  and a host-owned ledger still records exactly one intent and one receipt).
* **An optional MCP client adapter** (`pip install 'yanxu-harness[mcp]'`): Tools over
  stdio and Streamable HTTP for protocol revisions `2025-11-25` and `2026-07-28`,
  pinned to `mcp==2.3.0`. The SDK is imported lazily, so a base install imports every
  submodule without pulling it in. Included are bounded stdio and HTTP transports
  (per-frame/per-body byte limits, bounded stderr, bounded process-group shutdown),
  a connection manager with per-scope isolation and deadlines that cover slot
  waiting, bounded discovery with stable local aliases, real JSON Schema validation,
  frozen definition versions with drift refusals, a result codec, receipt facts, and
  read-only diagnostic projections.
* **One admission sends at most one `tools/call`.** The adapter uses the public
  low-level `ClientSession`; the high-level `Client.call_tool` resends the same call
  after a `HEADER_MISMATCH` rejection, which was reproduced against a real loopback
  server before choosing the entry point.
* **Unknown stays unknown.** A request that may have reached the server is recorded as
  `UNKNOWN` and is never replayed automatically; business evidence is required to
  promote it, and a settled receipt is reused instead of re-run.
* Evidence, limits, refusals and open items are recorded in
  `docs/mcp-client-sdk-baseline.zh-CN.md`, `docs/mcp-client-progress.zh-CN.md` and
  `docs/mcp-client-delivery-report.zh-CN.md`.
* **Independent-review fixes.** The five blocking gaps found by the independent review
  (`docs/mcp-client-independent-review.zh-CN.md`) are closed and covered by default tests:
  every schema-retrieval keyword (`$ref`/`$dynamicRef`/`$recursiveRef`) is refused and the
  compiled validator is bound to a registry that never retrieves; a catalog refresh observed
  by the client invalidates the frozen adapter (and a host tool can refuse a resume before
  dispatch via the new optional `dispatch_guard`); a *failed* refresh (a directory read error,
  a missing bound tool or an unusable schema) also invalidates that connection scope's old
  catalog until a new snapshot is published successfully; remote text is scrubbed of the
  host's own credentials before it becomes a receipt or model content; and a
  bound-but-missing tool now fails the binding assembly instead of yielding a `complete`
  empty catalog. MCP-specific fault windows (intent, receipt, promotion and partial-batch
  crashes) run in real child processes in `tests/mcp/test_fault_windows.py`.

## 0.2.0a1 — local alpha distribution, not published to a package index

This milestone consolidates context engineering, per-tool recovery, diagnostics and
durable task orchestration on the single Core Runner.

* Durable inbox admission and application share the Run's control-store transaction.
  Pending inputs are selected by state and kind, so older follow-ups remain visible
  after newer steering inputs and across long histories.
* A bounded local worker schedules tasks with fenced claims, namespace limits,
  absolute task deadlines and shared budget reservations. Recoverable parent/child
  work uses stable spawn semantics, completion notifications and durable result waits.
* Parent recovery rechecks deployment fingerprints and committed child evidence,
  preserves the original turn budget, applies each child result once, and resumes
  committed preparation states after an executor exits. Budget exhaustion remains a
  terminal stop and records the owned children's cancellation/settlement policy.
* Committed-state recovery now applies the task's remaining absolute deadline before
  executing the Runner, including the case where the deadline expired during downtime.
* Context projection, controlled summaries and output references preserve the full
  transcript; tool batches persist and recover each call using the operation ledger.
* Read-only run/task diagnostics and offline evaluations expose execution evidence.
  Evaluation identities include acceptance conditions and command policy; command
  output is bounded during collection and sample matching does not duplicate costs.

Package versions and persisted-format versions are independent. See the
[public contract](docs/contract.md), [recovery rules](docs/recovery.md) and
[verification record](docs/verification.md) for supported records, conservative
legacy refusals and the actual test/platform boundaries. Python 3.10+ remains the
declared floor and the base install remains standard-library only.

## 0.1.0a2 — local candidate, not published

The alpha that makes the end-to-end chain runnable and recoverable. `0.1.0a1` had
the parts; `0.1.0a2` connects them and writes down how they behave.

What is new:

* **A concrete harness** (`yanxu_harness.runtime.DefaultHarness`) implementing
  `start`/`resume`/`cancel`/`state` with constructor-injected dependencies. Run state
  is read from the store, so a new instance sees the same run; a duplicate
  submission reuses it, different input is refused (`RunRequestDrift`), and an active
  run raises `RunBusy` instead of starting a second loop.
* **Explicit results.** `LoopResult` and `RunStatus` (now including `RUNNING`) carry
  a machine-readable reason for every exit: a budget stop is `USAGE_LIMITED`, a model
  failure `FAILED` with the provider's own kind, a host stop hook `COMPLETED` with
  `stop_code=stop_hook`. Nothing is inferred from the answer's text, the last
  message's role or the number of events.
* **A pause is an outcome, not a list.** The list-returning entries
  (`run_agent_loop`, `run_agent_loop_continue`) raise `LoopSuspended` — carrying the
  readable `LoopResult` — instead of returning messages that look like a finished
  answer. `Agent` gained `prompt_result` / `continue_run_result` / `last_result`
  while `prompt()` keeps its signature and raises the same control signal. A model
  turn that ends with `stop_reason=deferred` suspends too (its tool calls are not
  dispatched), and a failing host hook is `LoopStop.INTERNAL_ERROR`, kept apart from
  a provider failure so retries cannot cross over.
* **One runner, explicit state.** The two-layer loop became a pure reducer
  (`core/transitions.py#advance`, state and actions in `core/execution.py`) driven by
  one runner (`core/runner.py#Runner`). Hooks, the model request and tool batches are
  actions the reducer asks for and the runner performs; a duplicate or late event is
  ignored with a reason, a conflicting one is refused. Every entry point — the list
  and structured functions, `Agent`, `DefaultHarness` — goes through that runner, and
  `core/agent_loop.py` is now a re-export of the same objects. Tool concurrency is
  configured explicitly (`max_concurrent_tools`) without changing event, message or
  result ordering.
* **An explicit state at the durable boundary.** The reducer's state is committed through
  a port (`AgentLoopConfig.state_sink`) called before any action runs, so a crash inside a
  tool batch leaves a durable record of the model's response and the calls it declared —
  with no outcome claimed for them. `RunRecord.execution` stores that snapshot (optional:
  a record without one is read from `messages`/`batch` alone), `RunOutcome.pending_work`
  and `RunState.pending_work` project it (`blocking`, `replayable`, `declared`,
  `batch_outcome_unknown`, `model_request_outstanding`), a resume refuses to continue when
  the snapshot and the recorded batch disagree about which calls are waiting, and an
  orphaned run names the calls it had declared instead of only saying "unrecorded".
* **Cancellation and isolation.** A result that answers a call this turn never declared
  (a stale callback, or two answers to one call) is refused instead of applied; a late
  event after a run ended cannot start a new turn; a cancellation the run observed while
  paused is durable and a resume turns that pause into the `CANCELLED` it already is
  without dispatching anything (`EventKind.RUN_CANCELLED`); and two agents on one loop
  do not block each other while a listener is slow.
* **Suspension and resume.** A batch that needs a decision (or contains an unproven
  operation) stops the run before the next model request and commits the run state,
  the recorded batch and the events in one transaction. A resume reuses recorded
  results, re-dispatches waiting calls through the same gateway under the same
  operation id, settles an unproven operation only from host-supplied business
  evidence, and refuses a drifted arrangement with the drift named.
* **A provider→core adapter** and a **tool→core adapter**, so a real streaming
  provider drives the one loop and every tool call goes through the gateway. The
  blocking HTTP transport is pumped on a worker thread: a slow model no longer
  freezes the event loop.
* **Event envelopes and fences.** Every published event carries namespace, run,
  attempt, order and schema, and an event from another attempt is refused before
  anything is mutated.
* **Leases and identity isolation.** Commits carry the run's lease, the fencing token
  is checked inside the write, and derived operation ids are composite
  (`namespace:session:run:call`) so two projects cannot collide.
* **Cancellation** reaches the provider, the tools and the drive task, and a run
  cancelled from another thread stops within a bound.
* **An end-to-end example** (`examples/05_durable_approved_edit.py`) that runs the
  whole chain in child processes, plus an optional real-provider variant outside the
  gate.
* `docs/verification.md` records what is verified by which test, and what is not.

Behaviour changes worth noting when upgrading from `0.1.0a1`:

| Change | Consequence |
| --- | --- |
| `RunStatus` moved to `yanxu_harness.core.outcome` and gained `RUNNING` | `yanxu_harness.runtime.RunStatus` is the same object; code matching on the enum keeps working, but a terminal-status set that assumed the old five members should use `TERMINAL_STATUSES` |
| `RunRecord` is written under a schema version | a record without one is refused rather than reconstructed |
| `EventEnvelope` is what a run listener receives | a listener typed for `Event` should take the envelope (`Event` remains the store-level type) |
| derived operation ids are composite | an explicit `operation_id` is unchanged; a derived one now includes the namespace, session and run |
| the `Persistence` port requires `commit_transition` | a host store must implement it (state and events in one transaction) |

## 0.1.0a1 — local candidate, not published

First working version. There is no release date for a published artifact because
nothing has been published: the source repository exists, but there is no package
index, no release account behind an upload and no tag. The distribution name
`yanxu-harness`, the import name `yanxu_harness` and the version string are this
package's own choices, not verified names on an index.

What is in it:

* **One model loop** (`yanxu_harness.core`): neutral messages, streaming events,
  tool batches, turn budgets, steering/follow-up queues, cancellation. No second
  implementation hides behind a shim — compatibility paths re-export the same
  objects.
* **Run lifecycle** (`yanxu_harness.runtime`): run identity, principal,
  cancellation tokens and a suspend/resume contract with versioned state.
* **Tools in four layers** (`yanxu_harness.tools`): definition+registry,
  deployment visibility, per-turn declaration/discovery, and
  authorization+execution through a single gateway. Discovery takes effect on the
  *next* batch and grants nothing; rejected calls leave no intent behind.
* **Skills in three layers** (`yanxu_harness.skills`): metadata catalog,
  on-demand body/resources, session-bound version fingerprints. Skill content is
  untrusted guidance and cannot authorize or execute anything.
* **Optional decision routing** (`yanxu_harness.decisions`): no-op, rule and
  model-backed routers behind one port, with bounded payloads, a call budget, a
  cache and per-kind validation. A host that configures no decision model still
  runs every task.
* **Context management** (`yanxu_harness.context`): the raw transcript archive
  and the model projection are separate; summarization is a budgeted view and
  never rewrites the archived history; a final payload gate measures the exact
  serialized bytes before dispatch.
* **Persistence and recovery** (`yanxu_harness.storage`): store and
  unit-of-work ports with in-memory and SQLite reference implementations,
  operation intent/receipts, approval binding, lease/CAS fencing and
  cross-process fault windows. External side effects are reported as `unknown`
  when they cannot be proven, and are never retried blindly.
* **Providers** (`yanxu_harness.providers`): a provider protocol plus explicitly
  configured transports. Credentials come from the host; the package ships no
  network client of its own.
* **Examples**: basic dialogue, an approved data edit, cross-process recovery,
  and a non-fiction pipeline combining custom tools, a skill and an optional
  decision router.

Not in this version (deliberate): automatic skill marketplaces, remote plugin
installation, distributed scheduling, multi-agent swarms, automatic provider
switching and production sandboxing. Extension points are kept, but no generic
platform is built ahead of need.

## Format changes

| Version | Change |
| --- | --- |
| 0.1.0a1 | initial event/checkpoint/schema versions; unknown or future versions are refused rather than guessed |
| 0.1.0a2 | run records gain a schema version (`SUPPORTED_RUN_RECORD_VERSIONS`); event envelopes gain their own (`SUPPORTED_EVENT_VERSIONS`); checkpoints gain the third partition class `uncertain_tool_call_ids`, which an older record reads as empty — the only backwards-compatible reading. A future or missing version is refused. |
