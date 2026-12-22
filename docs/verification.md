# Verification record

## 0.6.0a1 release validation (2026-12-14)

`0.6.0a1` was published to PyPI from tag `v0.6.0a1` / source
`62ecf79500856156fb0dc6c119679e33ff14f48f`. The release workflow rebuilt from the
clean tag and its `SHA256SUMS` match the two files on PyPI byte for byte. The local
candidate below was a separate build and is retained as source-checkout evidence,
not as the published artifact.

| Check | Command | Observed |
| --- | --- | --- |
| Complete source suite | `.venv/bin/python -m pytest -q tests` | **1852 passed, 22 skipped in 113.56s**, exit 0 |
| Offline CI (install, tests, import fence, wheel/sdist outside tree, docs, provenance) | `.venv/bin/python scripts/ci_check.py --offline --wheelhouse build-wheelhouse` | **6 steps, failed: none** |
| Release verifier | `.venv/bin/python scripts/verify_release.py --offline --wheelhouse build-wheelhouse --out build/release-0.6.0a1` | wheel and sdist installed outside the tree; sdist suite **1925 passed, 30 skipped**; examples 01–21 OK |
| Goals contract group | `tests/test_goals_contract.py` … `tests/test_examples_goals.py` | **56 passed** |
| GitHub release workflow | [49324901193](https://github.com/SZWzz/yanxu-harness/actions/runs/49324901193) | build and OIDC publish jobs succeeded; Linux CPython 3.12.16, clean tree at `62ecf795…`, wheel/sdist installed outside the tree |
| Cross-platform matrix | [49324738381](https://github.com/SZWzz/yanxu-harness/actions/runs/49324738381) | 7 jobs succeeded: Linux Python 3.10/3.11/3.12, macOS/Windows Python 3.12, licenses, doc anchors |
| PyPI artifact identity | PyPI JSON + workflow `pypi-verification/SHA256SUMS` | wheel `2e62d146…978a25` (778802 bytes), sdist `d04904c0…6e6617` (1870836 bytes); identical |
| Public install | fresh venv, `pip install --no-cache-dir --index-url https://pypi.org/simple/ 'yanxu-harness==0.6.0a1'` | distribution and runtime `0.6.0a1`; module from that venv's site-packages; example 21 exited 0 |

The source suite and the release verifier use scripted providers. No real or paid model
provider was called. The GitHub matrix covers the named interpreters and platforms; it does
not establish real-model task quality or production capacity.

## 0.5.0a1 release validation (2026-10-30)

Release source/tag: `c6f8dca24b435c3ee7bab5802c3b1a02b7b0f712` / `v0.5.0a1`.
The [seven-job matrix](https://github.com/SZWzz/yanxu-harness/actions/runs/40988868905)
passed Linux Python 3.10/3.11/3.12 and macOS/Windows Python 3.12, including wheel/sdist
installations and examples. Linux/macOS source suites: 1,796 passed / 22 skipped;
Windows: 1,795 passed / 23 skipped. The [main replay](https://github.com/SZWzz/yanxu-harness/actions/runs/40991379313)
also passed all seven jobs on the same source commit. Local macOS 3.12 offline CI passed all six steps;
the optional MCP SDK 2.3.0 source group passed 102 checks.

The [dry run](https://github.com/SZWzz/yanxu-harness/actions/runs/40990710450) and
[release workflow](https://github.com/SZWzz/yanxu-harness/actions/runs/40991940827)
verified the same clean source; the latter built and uploaded the exact PyPI distributions.
Official PyPI hashes match those verified files. A new environment installed version 0.5.0a1
from the public index with cache disabled; runtime/distribution versions and site-packages
provenance matched. Examples 07/15/20 passed; after installing the MCP extra, example 14
passed with SDK 2.3.0. No real or paid model provider was called.

The [release record](release-0.5.0a1.zh-CN.md) retains artifact identities, migration rules
and the initial stale-version test failure. The older entries below retain their own source,
platform and validation scope.

## Goals candidate — G1–G6 (2026-12-14)

Source-checkout result on `main`, before the `0.6.0a1` version bump and before any
published artifact. Environment: macOS arm64, CPython 3.12.13, repository `.venv`.
This is not a complete-suite or installed-artifact claim; the release gate is recorded
separately once it runs.

| Check | Command | Observed |
| --- | --- | --- |
| Goal values, stores, service, tools, driver, recovery and offline example | `.venv/bin/python -m pytest -q tests/test_goals_contract.py tests/test_goals_store.py tests/test_goals_service.py tests/test_goals_tools.py tests/test_goals_driver.py tests/test_goals_recovery.py tests/test_examples_goals.py` | **56 passed in 0.72s**, exit 0 |

The recovery case starts a real child interpreter, writes a goal and an open round,
exits with `os._exit(9)`, then re-opens the SQLite store. The parent proves the round is
still `started`, refuses to redispatch the missing run (`round_unresolved`), abandons it
explicitly, and only then starts round 2. The example runs two rounds through the real
`DefaultHarness`, `ToolGateway` and `RecordingExecutionBackend` with a scripted model.
`tests/test_goals_contract.py` covers the pure state machine; `tests/test_goals_store.py`
runs one shared contract against `MemoryGoalStore` and `SqliteGoalStore`, including
read-only and unknown-schema refusal.

## Plan/DAG development candidate — P0.4 (2026-10-24)

This is an unreleased source-checkout result on the `codex/plan-dag-harness`
branch. It does not change or replace the 0.4.0a1 release record. The checks
cover the current acceptance, scheduler, store, contract, public API, and sdist
whitelist paths; they are not a complete-suite or installed-artifact claim.

| Check | Command | Observed |
| --- | --- | --- |
| Acceptance / scheduler / storage / DAG contracts | `.venv/bin/python -m pytest -q tests/test_plans_acceptance.py tests/test_plans_scheduler.py tests/test_plans_store.py tests/test_plans_contract.py` | **90 passed in 0.72s**, exit 0 |
| Public API / sdist whitelist | `.venv/bin/python -m pytest -q tests/test_public_api.py tests/test_public_snapshot_whitelist.py` | **6 passed in 0.15s**, exit 0 |

The acceptance checks cover both Memory and SQLite behavior, plus SQLite v1 to
v2 migration and read-only refusal. Environment: macOS arm64, CPython 3.12.
Python 3.10/3.11, other operating systems, the complete test suite, and
wheel/sdist installations are not verified by this P0.4 record.

## Harness next-stage B2 dispatch budgeting (2026-10-29)

This is a targeted source-checkout result on `codex/plan-dag-harness`, after the
B2 implementation and its recovery tests. Environment: macOS arm64, CPython
3.12.13, repository `.venv`. It is not a complete-suite or installed-artifact
claim.

| Check | Command | Observed |
| --- | --- | --- |
| Typed dispatch, store, summary, decision, Gateway recovery, examples, public API and import fence | `.venv/bin/python -m pytest -q tests/test_typed_budget_dispatch.py tests/test_typed_budget_store.py tests/test_context_summary.py tests/test_context_summary_isolation.py tests/test_context_durability.py tests/test_context_wiring.py tests/test_decisions_model.py tests/test_tools_ledger_recovery.py tests/test_examples_plans.py tests/test_public_api.py tests/test_import_fence.py` | **162 passed in 8.66s**, exit 0 |

The process tests use a real child interpreter and SQLite database for four
boundaries: a reservation committed before dispatch, a request marker written
before the child exits without a response, usage committed before the Run can
observe it, and an usage-report transaction committed immediately before its
reply is lost. Recovery keeps unresolved coverage unknown, refuses a free retry
at the exhausted limit, and replays a committed usage report idempotently. The
same focused group checks model retry identities, the Gateway's open-intent
review/reconciliation path, and the Memory/SQLite reference stores. Hidden retry
logic in a custom adapter is covered only when that adapter explicitly calls
`reserve_provider_retry`; no external or paid Provider was used.

## Harness next-stage B3 policy revision and Plan budget continuity (2026-10-29)

This is a targeted source-checkout result after adding versioned budget policy changes,
Plan replan continuity, and the typed-budget SQLite v1-to-v2 migration. Environment:
macOS arm64, CPython 3.12.13, repository `.venv`. The typed-budget capability is opt-in;
an old v1 database opens normally when that capability is disabled, while opening it
read-only with typed budgets enabled refuses the unsupported view without writing.

| Check | Command | Observed |
| --- | --- | --- |
| Policy CAS/history, Memory and SQLite stores, Plan replan/approval, typed dispatch, Task budgets, public API and import fence | `.venv/bin/python -m pytest -q tests/test_typed_budget_store.py tests/test_budget_policy.py tests/test_typed_budget_dispatch.py tests/test_tasks_budgets.py tests/test_plans_replanning.py tests/test_plans_store.py tests/test_plans_acceptance.py tests/test_public_api.py tests/test_import_fence.py` | **200 passed in 3.36s**, exit 0 |

The regression set covers a shared Plan owner across an approved new revision and Task,
limit increase then reduction while preserving actual usage, stale/concurrent CAS,
idempotency conflicts, cost currency refusal, SQLite v1 migration and backfill, rollback
on invalid legacy policy or audit insertion failure, and read-only refusal. The actor
and authorization reference are persisted audit inputs; the host remains responsible
for authenticating and authorizing the caller before invoking the policy update.

## Harness next-stage B4 diagnostics and legacy budget import (2026-10-29)

This is a targeted source-checkout result after adding canonical Task/Plan budget diagnostics
and explicit legacy reservation import. Environment: macOS arm64, CPython 3.12.13, repository
`.venv`. It is not a complete-suite or installed-artifact claim.

| Check | Command | Observed |
| --- | --- | --- |
| Task/Plan diagnostics, legacy migration, policy/store/dispatch regressions | `.venv/bin/python -m pytest -q tests/test_diagnostics_plans.py tests/test_diagnostics_tasks.py tests/test_typed_budget_store.py tests/test_budget_policy.py tests/test_typed_budget_dispatch.py tests/test_tasks_budgets.py` | **108 passed in 1.62s**, exit 0 |

The migration tests cover Memory and SQLite, exact representability, real Root Task lineage,
Task-root-only coverage, deterministic replay after later settlement, unchanged legacy rows,
read-only refusal, and SQLite all-or-nothing rollback after an injected coverage insert failure.
The diagnostic tests show a Plan-bound dispatch once in both Task and Plan reports while each
scope references the same canonical reservation ID. They also verify that observe-only cost
without a host upper-bound reference is never described as an available hard enforcement gate,
and that the read-only CLI reports an unsupported legacy view without attempting migration.

## Harness next-stage C0 bounded Step materials (2026-10-29)

This focused source-checkout check validates the new public Step material and manifest value
objects, their safe provenance projection, and the package import boundary. It does not claim
that a Provider request is assembled from these values; that wiring is scheduled for C1/C2.

| Check | Command | Observed |
| --- | --- | --- |
| Step context contract, public API and import fence | `.venv/bin/python -m pytest -q tests/test_step_context.py tests/test_public_api.py tests/test_import_fence.py` | **19 passed in 0.63s**, exit 0 |

The cases cover inline digest and content hiding, artifact reference accounting without copying
the original payload, required-material refusal and no-drop behavior, model/acceptance trust
boundaries, predecessor references, deterministic manifests, and nested budget immutability.

## Harness next-stage C1 Step material assembly (2026-10-29)

This focused source-checkout check validates Plan/binding/acceptance selection, host resolver
authorization and version evidence, source rechecks, artifact presence, and the manifest's
non-atomic cross-store boundary. It does not claim Provider request wiring; C2 owns that gate.

| Check | Command | Observed |
| --- | --- | --- |
| Step assembler, material contract, public API and import fence | `.venv/bin/python -m pytest -q tests/test_step_assembler.py tests/test_step_context.py tests/test_public_api.py tests/test_import_fence.py` | **34 passed**, exit 0 |

The cases cover current approved revision and binding checks, current accepted direct
predecessors, stale retry rejection, required and optional source drift, source authorization,
artifact presence, request-count and total-time bounds, Plan/acceptance changes during reads,
and safe omission of source content from public records. This is macOS CPython 3.12 source
checkout evidence only; it is not a complete-suite, installed-artifact, cross-platform or live
Provider result.

## Harness next-stage C2 Provider request and recovery wiring (2026-10-29)

This focused source-checkout check exercises `StepContextRuntime` through `DefaultHarness` and a
loopback OpenAI-compatible Provider. The manifest association and measured request view are
committed before dispatch; the original Run transcript remains separate.

| Check | Command | Observed |
| --- | --- | --- |
| Step context runtime, assembler/material contract, context recovery, public API and import fence | `.venv/bin/python -m pytest -q tests/test_step_context_runtime.py tests/test_step_assembler.py tests/test_step_context.py tests/test_context_wiring.py tests/test_context_summary.py tests/test_context_summary_isolation.py tests/test_public_api.py tests/test_import_fence.py` | **90 passed in 9.45s**, exit 0 |

The runtime cases verify that the actual wire body contains the rendered Plan materials and its
digest matches those exact message bytes; the measured system prompt, tool declaration and
messages match the bridge conversion, with output reserve and output cap applied. They also
verify that an impossible required request and a failed prepared-state commit make zero
Provider calls, an optional Plan overview is recorded as dropped at the material render limit,
the transcript does not acquire synthetic messages, and a fresh Controller on resume reassembles
Step context without receiving a new summary allowance. This is macOS CPython 3.12 source
checkout and loopback evidence only; it is not a complete-suite, installed-artifact,
cross-platform, or real-provider result.

## Harness next-stage C3 three-Step context and recovery (2026-10-29)

This focused source-checkout check runs a real three-Step Plan over SQLite and
LocalWorker. A child process exits after the first Step's Run commit; the parent
reopens the store and settles that same Run before accepting the first Step and
continuing to the independent host verifier.

| Check | Command | Observed |
| --- | --- | --- |
| C3 context boundary tests and Plan examples | .venv/bin/python -m pytest -q tests/test_step_context_runtime.py tests/test_examples_plans.py | **19 passed in 8.32s**, exit 0 |

The example makes three Provider calls for three Steps, so the recovered first
Run is not sent twice. The verifier request's material messages reproduce the
persisted manifest's rendered_context_digest; it contains the current declared
source and accepted candidate but not the earlier Step's accepted output. Hostile
material stays in user/reference-data messages, outside the system prompt.
Required source change, missing artifact, permission revocation at recheck,
oversized output, a cross-scope resolver result and parser failure all refuse
before a Provider request. The refusal cases also verify that persisted Run
history contains the original prompt and no synthetic Step material. This is
macOS CPython 3.12 source-checkout and loopback evidence; Linux/Windows, installed
artifacts, and a real paid Provider are not covered.

## Harness next-stage O0–O2 correlated diagnostics and evaluations (2026-10-29)

These checks exercise the bounded timeline contract, the optional Plan Inspector facade,
existing read-only diagnostics, and six frozen deterministic source-fixture evaluations.
Environment: macOS arm64, CPython 3.12.13, repository `.venv`.

| Check | Command | Observed |
| --- | --- | --- |
| Timeline, Plan/Task/Run diagnostics, frozen evals and three-Step Plan examples | `.venv/bin/python -m pytest -q tests/test_diagnostics_timeline.py tests/test_diagnostics_plans.py tests/test_diagnostics_tasks.py tests/test_diagnostics_reader.py tests/test_diagnostics_types.py tests/test_evals_timeline.py tests/test_evals_offline.py tests/test_examples_plans.py` | **123 passed in 35.84s**, exit 0 |
| Six-case timeline suite identity | `run_timeline_suite()` from `yanxu_harness.evals` | **6 passed**; suite digest `sha256:371806f3ce3c52824930c1e323dc902c65494242a9552f269e82e7a478387699`; 0 Provider requests |

O0 tests cover fixed watermarks over repeated source-cursor pages, a scan checkpoint across
unrelated source rows, causal references independent of wall-clock display, visible source
unavailability/truncation/missing relationships/duplicate references, missing sequence
capability, and refusal of a writable source. O1 tests cover redacted JSON/Markdown,
same-clock duration requirements, deterministic root causes, acceptance and approval counts,
canonical reservation dedupe and conflicting usage. The eval suite covers normal multi-Step
correlation, last-quota contention, post-approval resource drift, partial-effect crash,
stale dependency context and rejection replanning. A negative control verifies that omitting a
required fact fails its independent verifier; non-offline model cases return `not_run`.

The timeline is a generic host-source read port. This check does not claim that this package
ships adapters for every host database, a cross-database atomic snapshot, a real external
side-effect replay, or model task quality. No provider was configured or contacted. Linux,
Windows and installed wheel/sdist execution are outside this O0–O2 focused record.

## Harness next-stage cancellation boundary follow-up (2026-10-29)

The full-suite run after O0–O2 found that a cancellation raised by an event listener at
the initial user `message_end` escaped the Runner as a bare `asyncio.CancelledError`.
The Runner now reports an explicit pre-dispatch cancellation fact, the reducer ends at a
safe request boundary, and an existing recorded cancellation prevents the next model
request from being prepared. The tool-call cancellation test now scopes its cancellation
to the Assistant message it intends to observe.

| Check | Command | Observed |
| --- | --- | --- |
| Core cancellation isolation and reducer state | `.venv/bin/python -m pytest -q tests/core/test_core_cancellation_isolation.py tests/core/test_core_execution_state.py` | **51 passed in 0.21s**, exit 0 |

The focused checks cover cancellation at user-event notification, cancellation during API-key
resolution, no Provider dispatch, no tool handler start, and preservation of real tool receipts.
The full candidate gate is recorded separately after the final snapshot refresh.

## Harness next-stage final source matrix after O0–O2 (2026-10-29)

After O0–O2 and the cancellation-boundary follow-up, the full offline candidate gate was
rerun against the final source tree and its 412-file public snapshot. Each interpreter passed
the source suite, cold import fence, wheel and sdist tree-outside suites, examples, relative
Markdown targets and provenance-file check.

| Python | Complete suite | Offline CI | Retained artifacts |
| --- | --- | --- | --- |
| 3.10.18 | **1780 passed / 22 skipped** | **6 steps; none failed** | `/tmp/yanxu-harness-final-ci-310-20261029` |
| 3.11.15 | **1780 passed / 22 skipped** | **6 steps; none failed** | `/tmp/yanxu-harness-final-ci-311-20261029` |
| 3.12.13 | **1780 passed / 22 skipped** | **6 steps; none failed** | `/tmp/yanxu-harness-final-ci-312-20261029` |

The host is macOS arm64. Linux and Windows runtimes were unavailable, so this matrix does not
certify those platforms. The matrix used interpreter-specific wheelhouses prepared before the
offline run; no paid or external Provider was contacted.

## Harness B2/E2 dispatch and cancellation findings (2026-10-29)

This follow-up closes the four concrete findings reported against the current uncommitted
candidate and the additional recovery/cancellation windows found during independent review.
The regressions cover handler-phase budget settlement, transactional policy-digest coverage,
post-reservation execution-binding checks, `WorkResult.to_record()`, pre-admission cancellation,
admission/reservation cancellation, ambiguous reservation handles, and shielded post-receipt
settlement. The independent reviewer found no remaining concrete issue in its final read-only
recheck.

| Check | Command | Observed |
| --- | --- | --- |
| Budget dispatch/store, Gateway, recovery, scheduler and public API | `pytest -q tests/test_typed_budget_dispatch.py tests/test_typed_budget_store.py tests/test_tools_gateway.py tests/test_tools_ledger_recovery.py tests/test_runtime_recovery_compat.py tests/test_plans_scheduler.py tests/test_public_api.py` | **182 passed in 2.17s**, exit 0 |

The current source tree then requires a fresh complete offline CI run. The earlier run against a
stale wheel/sdist captured before the final cancellation fixes failed two newly added sdist
regressions; it is retained as a diagnostic result and does not count as candidate acceptance.
The refreshed current-source result is recorded in the following entry.

## Harness current-source B2/E2 repair candidate (2026-10-29)

After fixing the independently reproduced dispatch-budget, execution-binding, receipt-phase,
public projection and cancellation/recovery findings, the candidate passed the six-step offline
CI gate on macOS 27.2 arm64 with isolated CPython 3.12.13. The public snapshot contained 412
files and digest `sha256:6eac4dd6221d0378ee0daa9c092d6ed1055b3885ecfa3ccc21677c833326581f` at gate time.

| Check | Command | Observed |
| --- | --- | --- |
| Complete offline candidate CI | `/tmp/yanxu-r2-followup-venv-312/bin/python scripts/ci_check.py --offline --wheelhouse /tmp/yanxu-r2-followup-wheelhouse-312 --artifacts-dir /tmp/yanxu-r2-final-ci-artifacts` | **6 steps; failed: none**, exit 0 |
| Complete source suite | Run by the CI gate | **1796 passed, 22 skipped in 112.44s** |
| Cold import fence | Run by the CI gate | Passed |
| Wheel/sdist out-of-tree install, tests and examples | Run by the CI gate | Passed |
| Relative Markdown targets and provenance files | Run by the CI gate | Passed |

The offline gate installed `dev,yaml,pydantic` extras from the prepared wheelhouse. The script
removed its temporary artifact directory after success; no wheel, sdist or external/paid Provider
was published or contacted. Current-source Python 3.10/3.11 and Linux/Windows results remain
unverified. The earlier 3.10/3.11/3.12 table above is historical evidence for its prior snapshot,
not this patch.

## 0.4.0a1 release validation (2026-10-21)

The current alpha is `0.4.0a1`. The explicit extension assembly and EXT-R1–R7
fixes were independently reviewed on `ccd5543` while still versioned `0.3.0a1`;
those results remain attached to that version. New-version verification is recorded
separately in the [0.4.0a1 release record](release-0.4.0a1.zh-CN.md).
The release preparation subsequently ran CPython 3.10.22, fixed a task-ownership
failure and passed 131 extension checks / 1 skip plus both independent probes.
The final main matrix at `d2f5486` passed all seven jobs on Linux Python 3.10/3.11/3.12 and macOS/Windows Python 3.12, including newly built wheel/sdist installations and all fourteen examples. AC38 is closed. The release dry-run also passed; see the release record for the final publishing outcome and retained RED/GREEN evidence.

After the version bump: base full suite **1445 passed / 21 skipped**; targeted public
API/build/snapshot/compatibility checks **30 passed**. The new-version gate passed
wheel/base **122/8**, wheel/MCP extra **129 extension + 93 MCP / 0 skips**, and
sdist/base **122/8**. All three installed environments report `0.4.0a1` through both
the runtime and distribution metadata. See the candidate record for commands and scope.

## Extension assembly E0–E3 (2026-10-20)

Version: `0.3.0a1` (unchanged). Branch `codex/extensions-implementation`, based on
`main@077d91b` plus the planning docs. Evidence: [delivery report](extensions-delivery-report.zh-CN.md),
[progress](extensions-progress.zh-CN.md), [ADR](extensions-adr.zh-CN.md).

Environment: macOS, Python 3.12.13 (`.venv` base, `.venv-mcp` extra). Python 3.10 is
**BLOCKED**: no interpreter on this machine, so EXT-AC38 is not claimed as passed.
The table immediately below is the initial delivery; the repaired numbers after the
independent review are in the subsection at the end of this section.

| Check | Command | Observed |
| --- | --- | --- |
| Extension contracts/assembly/lifecycle/recovery (base) | `.venv/bin/python -m pytest -q tests/extensions` | **109 passed, 6 skipped**, exit 0. The 6 skips are exactly the MCP-extra integration module; they are listed, not counted as passes. |
| Extension + MCP (extra) | `.venv-mcp/bin/python -m pytest -q tests/extensions tests/mcp` | **207 passed, 1 skipped**, exit 0. The one skip is the base-only missing-extra negative check; the MCP integration nodes ran. |
| Independent extension probe | `.venv/bin/python scripts/probe_extensions_acceptance.py --report build/extensions-acceptance.json` | `ok: true`, exit 0: conflict atomicity, partial-start rollback, revocation, version drift, cross-process same-deployment recovery, diagnostics. |
| Out-of-tree install gate | `.venv/bin/python scripts/extensions_gate.py --workdir build/extensions-gate --report build/extensions-gate/report.json` | `ok: true`, exit 0. Base wheel: 109 passed/6 skipped from `site-packages`; extra: 114 passed/0 skipped plus 93 MCP passed/0 skipped; sdist: 109 passed/6 skipped; examples 13/14 ran; probe exit 0. Python 3.10 recorded BLOCKED. |
| MCP R1–R4 | `.venv-mcp/bin/python scripts/probe_mcp_independent_review.py --report /tmp/ext-mcp-r1-r4.json` | `passed: 4, failed: 0`, exit 0. |
| MCP R5 | `.venv-mcp/bin/python scripts/probe_mcp_failed_refresh.py --report /tmp/ext-mcp-r5.json` | `passed: true`, exit 0. |
| Full regression | `.venv/bin/python -m pytest -q tests` | **1432 passed, 19 skipped**, exit 0 after refreshing `SNAPSHOT.json`. |

What the extension checks prove, in behavioral terms:

* a manifest is bounded data; duplicate keys, unknown fields/capabilities/API
  generations, non-finite numbers and over-limit documents are refused before a
  factory is touched;
* planning is pure, and a failed multi-factory open closes the failing factory and
  every earlier one in reverse; the host registry is unchanged;
* a deployed tool keeps its real validator/schema/preview/effects and gets a version
  derived from the extension/binding digest; a revoked tool call is `denied` before
  validation, preview, approval or intent through both `core_tool` and a direct
  `ToolGateway.invoke`;
* a changed extension version/binding is an `arrangement_drift` refusal on a real
  SQLite harness, with zero tool effects and zero further model requests; the same
  logical deployment resumes in a real new process and reuses the settled receipt;
* A-settled/B-unknown/C-unstarted converges through the existing ledger barrier, runs
  C exactly once and never re-runs A or B;
* a child receives only its explicit tool subset; overreach and over-budget grants are
  refused before a relation is created;
* public reports/plans/persisted records do not contain binding resource values,
  factory `repr`s or copied factory exception messages.

An independent review then reproduced six gaps (EXT-R1–R6) on `6cd2b41`. They are fixed
and recorded in the [delivery report §8](extensions-delivery-report.zh-CN.md)
and [progress](extensions-progress.zh-CN.md); the reviewer's original reproduction is in
[the review handoff](extensions-independent-review.zh-CN.md). Repaired results:

| Check | Command | Observed |
| --- | --- | --- |
| Extension suite (base) | `.venv/bin/python -m pytest -q tests/extensions` | **122 passed, 7 skipped**, exit 0 |
| Extension + MCP | `.venv-mcp/bin/python -m pytest -q tests/extensions tests/mcp` | **221 passed, 1 skipped**, exit 0 |
| Independent review probe (base) | `.venv/bin/python scripts/probe_extensions_independent_review.py` | **6/6 passed**, exit 0 |
| Independent review probe (MCP) | `.venv-mcp/bin/python scripts/probe_extensions_independent_review.py --with-mcp` | **7/7 passed**, exit 0 |
| Full regression | `.venv/bin/python -m pytest -q tests` | **1445 passed, 20 skipped**, exit 0 |
| Out-of-tree gate | `.venv/bin/python scripts/extensions_gate.py --workdir build/extensions-gate --report build/extensions-gate/report.json` | `ok: true`; base/sdist 122 passed/7 skipped, extra 128 passed/0 skipped plus 93 MCP passed/0 skipped; Python 3.10 BLOCKED |

The fixed behaviors are: a re-check after the approval store's await, deployment
namespace/authorization-scope enforcement in the same guard (including direct gateway
and MCP calls), revocation on published `local_tools`, host `config` as a composed input
rather than an override, the failed factory's close result merged into the one public
`CloseReport`, and close failures reduced to a bounded id plus exception type/stable code.

A second independent review closed R1–R6 and found EXT-R7 (an adapter path bypassed the
borrowed-resource namespace/scope/revision check). The repair validates every MCP resource
before returning a contribution and adds a real MCP regression. Repaired results:

| Check | Command | Observed |
| --- | --- | --- |
| Borrowed-adapter probe | `.venv-mcp/bin/python scripts/probe_extensions_borrowed_adapter.py` | **5/5 passed**, exit 0 |
| Extension suite (base) | `.venv/bin/python -m pytest -q tests/extensions` | **122 passed, 8 skipped**, exit 0 |
| Extension + MCP | `.venv-mcp/bin/python -m pytest -q tests/extensions tests/mcp` | **222 passed, 1 skipped**, exit 0 |
| Full regression | `.venv/bin/python -m pytest -q tests` | **1445 passed, 21 skipped**, exit 0 |
| Out-of-tree gate | `.venv/bin/python scripts/extensions_gate.py` | `ok: true`; base/sdist 122/8, extra 129/0 + 93 MCP/0; Python 3.10 BLOCKED |

The third independent review closed R7 and rechecked R1–R6 on `ccd5543`, including
wheel/sdist × base/extra installs; see [review §12](extensions-independent-review.zh-CN.md).
The earlier repair evidence and original first-round evidence remain above.

Not verified here: Python 3.10, Linux/Windows reruns of the extension gate, a real paid
model, or a host-product adoption. Those remain outside this delivery.

## Public-source CI after repository opening (2026-10-20)

Revision `15c4a5bfde212ecfe6454b893730e075b66ebcdf` passed the complete six-step
gate on Linux Python 3.10/3.11/3.12 and macOS Python 3.12 in the
[push workflow](https://github.com/SZWzz/yanxu-harness/actions/runs/39358744179).
These are new source builds, not replacements for the original local release artifacts.
The [support record](../SUPPORT.md) links each successful job and also records the
same-revision PR job's intermittent 50ms summary-evaluation failure and the first
Windows failures. The [public-source audit](public-source-audit.zh-CN.md) preserves
the initial scheduler-test failure, its event-based synchronization fix, and the
scope of credential/log scanning. No all-platform or all-workflow success is claimed
*for that revision*.

## Windows gate after the fixture and deadline fixes (PR #2, `b06c6b2`)

The same six-step gate now passes on `windows-latest` / Python 3.12 as well: push run
[39384654039](https://github.com/SZWzz/yanxu-harness/actions/runs/39384654039) and PR run
[39384659647](https://github.com/SZWzz/yanxu-harness/actions/runs/39384659647) both finished
with all seven jobs successful (Windows jobs
[118501497695](https://github.com/SZWzz/yanxu-harness/actions/runs/39384654039/job/118501497695) and
[118501515924](https://github.com/SZWzz/yanxu-harness/actions/runs/39384659647/job/118501515924)),
covering the source suite, the wheel/sdist installed outside the tree and the offline examples.
Two defects were fixed rather than retried: the fault-injection child used the crash exit code on
every path (so a child that never reached its probe was recorded as a crash), and both deadline
cases gave the entire recovery 50 ms (so the *preparation* had to beat a machine speed).
The root-cause table, measured stage timings, the 10×-per-path repeat sample and the remaining
risks are in the [public-source audit](public-source-audit.zh-CN.md#7-windows-ci-修复收尾根因证据与回归pr-2b06c6b2).
The version-1 deadline cases are frozen as history; their results are not comparable with the
version-2 cases the suite now runs.

## 0.3.0a1 local release (2026-10-20)

The MCP client and all five independent-review fixes have passed local review.
The package version is now `0.3.0a1`; the earlier records below keep the version
actually tested. Fresh artifact gates and Yanxu adoption are tracked in the
[release record](release-0.3.0a1.zh-CN.md), including the source commit and remaining
Python/platform verification limits.

## MCP client adapter, still 0.2.0a1 (2026-10-19)

Branch `codex/mcp-client` (base `6ff45ba`) adds the optional MCP client adapter without
moving the version. Recorded runs on Python 3.12.13 / macOS arm64:

| What | Command | Result |
| --- | --- | --- |
| Base suite (no extra) | `.venv/bin/python -m pytest -q tests` | 1304 passed, 7–9 skipped (checkout-only plus the explicit MCP skip) |
| Fence and floor | `.venv/bin/python -m pytest -q tests/test_import_fence.py tests/test_python_floor.py` | 16 passed |
| MCP suite (pinned extra) | `.venv-mcp/bin/python -m pytest -q tests/mcp` | 77 passed, 0 skipped |
| Independent probe | `.venv-mcp/bin/python scripts/probe_mcp_acceptance.py --report /tmp/mcp-probe.json` | exit 0, 8 scenarios ok (four cells, unknown window, import isolation, protocol refusal, SDK facts) |
| Examples | `.venv-mcp/bin/python examples/11_mcp_stdio.py` and `12_mcp_http_recovery.py` | exit 0 |
| Install gate | `.venv/bin/python scripts/mcp_gate.py --workdir /tmp/mcp-gate --report /tmp/mcp-gate-report.json` | see `docs/mcp-client-delivery-report.zh-CN.md` §4 |

Not executed: Python 3.10 (no interpreter on this machine; the 3.10 dependency
resolution with sha256 hashes is in `constraints/mcp-lock-macos-arm64-py310.txt`),
Windows stdio process-group teardown, and any host-side wheel switch.

## 0.2.0a1 independent release acceptance (2026-10-16)

The source baseline is `e1ded61`. In a fresh, non-editable installation on Python
3.12.13/macOS arm64, the original five release probes and the three RF lifecycle
probes all passed; the baseline suite reported **1290 passed / 1 skipped**.

One additional deadline check exposed a missing connection in the new committed-state
recovery branch: a task whose absolute deadline had passed could still request the
model. `test_tasks_rf_lifecycle.py::test_recovered_result_honors_the_persisted_task_deadline`
failed with `completed` before the fix. That branch now uses the existing
`_invocation_runtime_limit` before driving the Runner; the regression asserts
`usage_limited` and zero additional provider calls. The focused lifecycle, release
regression and recovery-gap suites passed **40 tests** after the fix.

The first 0.2.0a1 artifact gate reproduced the already-recorded PTR-R2 test flake:
its 30ms budget expired before the recovered handler started. The test now gives
startup one second and blocks the handler on an event until cancellation, retaining
the status, zero-follow-up-request and ledger assertions and additionally asserting
that the handler actually receives cancellation. The failed gate is retained as a
failed attempt; the final artifacts require a new complete offline gate.

The final offline gate and installed wheel/sdist results are recorded beside the
local artifacts in `verification-report.md`, `acceptance-report.md` and `SHA256SUMS`.
Those files identify the actual release commit and artifact hashes. They are local
distribution evidence, not a package-index publication or a remote CI result.
Python 3.10/3.11 execution, Linux/Windows and real-model quality remain outside this
local run; the existing static Python-floor checks still apply.

What is verified, by which test, and from which kind of evidence. This file exists
because "the tests pass" is not the same claim as "this window was exercised with a
real process and a real store" — and the difference is the whole point of the
durability contract.

Update it whenever a window gains or loses a test. Every entry names a test that can
be run individually:

```bash
python -m pytest -q tests/test_runtime_recovery.py::test_a_second_process_resumes_and_the_write_happens_exactly_once
```

## How each class of claim is measured

| Claim | How it is measured |
| --- | --- |
| an external effect happened at most once | the handler appends one line per invocation to a file that outlives the process, plus the operation ledger's receipt count — never a mock's call counter alone |
| state survived a restart | a **new process** (a real child) reads it, or a new store instance opened on the same file |
| nothing was written before a decision | the business row's version, the operation ledger's rows, and the handler's own append-only log are all checked |
| a pause is durable | the run record, its batch and its events are read back from SQLite after the process exited |
| an uncertain outcome stays uncertain | the receipt state in the ledger, and the run's `pending_interaction.kind == "reconciliation"` |
| events are fenced | the dispatch/attempt identity in the envelope, and the fence's recorded refusal reason |
| a distribution works outside its tree | `scripts/verify_release.py`: build, install into a throwaway venv, assert the imported file is the installed one, then run the copied tests, the examples, and — since this round — the two new entry points: an offline eval case and a read-only diagnostics report, both against the installed artifact |

Failure windows are triggered with real child processes and explicit synchronisation
(`tests/fault_windows.py` kills a process with `os._exit` at a named point), not with
random sleeps or exception doubles. Every asynchronous or process-based test has a
timeout and reclaims its child.

## The matrix

| # | Window | Evidence |
| --- | --- | --- |
| T01 | normal dialogue, streaming tool round trip | `test_provider_core_bridge.py::test_a_tool_call_is_executed_once_by_the_gateway_and_its_result_reaches_the_model` (real loopback provider → adapter → the one loop → gateway), `::test_the_streamed_frames_and_the_final_message_agree`, `tests/core/test_core_loop_result.py::test_a_plain_answer_is_a_completed_run_with_its_text_and_usage` |
| T02 | turn budget reached | `tests/core/test_core_loop_result.py::test_hitting_the_turn_budget_is_usage_limited_and_not_completed`, `test_runtime_default_harness.py::test_a_turn_budget_stop_is_usage_limited_with_the_used_turn_count` |
| T03 | pause before approval: nothing written, no unapproved intent, readable from disk | `test_runtime_recovery.py::test_a_paused_run_survives_the_process_that_paused_it` (child process; asserts an **empty** operation ledger), `test_runtime_resume.py::test_a_write_pauses_before_the_next_model_request_and_is_persisted`, `::test_the_pause_is_committed_with_its_events` |
| T04 | approval drift (arguments, target version, tool version, policy, preview, expiry) | `tests/test_tools_gateway.py::test_an_approval_stops_applying_when_the_arguments_change`, `::test_an_approval_stops_applying_when_the_target_version_changes`, `::test_an_expired_approval_does_not_apply`, `::test_a_denied_call_stays_denied`, `::test_the_gateway_cannot_write_an_approval_itself`; `test_runtime_resume.py::test_an_expired_approval_goes_back_to_the_author_instead_of_running`, `::test_a_changed_tool_set_refuses_the_resume_with_the_drift_named`; the end-to-end drift scenario (with the earlier decision kept as history) is asserted inside `examples/05_durable_approved_edit.py` |
| T05 | the target moved between the check and the write | the example's stale-approval and compare-and-set scenarios (`examples/05_durable_approved_edit.py`, asserted by `tests/test_examples_durable_edit.py::test_the_default_example_runs_its_whole_chain_and_exits_clean`): the newer text stands and the model is told why; `tests/test_tools_core_bridge.py::test_target_version_comes_from_the_host_not_from_the_arguments` |
| T06 | killed after the pause, resumed by a new process | `test_runtime_recovery.py::test_a_second_process_resumes_and_the_write_happens_exactly_once` (two child processes; the handler's append-only log names the attempt), `::test_the_operation_ledger_shows_one_receipt_for_the_resumed_call`, `::test_resuming_a_finished_run_is_refused_and_does_not_write_again`, `::test_an_unapproved_resume_asks_again_and_writes_nothing` |
| T07 | crash after the intent, before the effect | `tests/test_storage_sqlite.py::test_a_process_that_dies_after_the_intent_leaves_an_unsettled_operation` (real killed child); `test_runtime_recovery.py::test_an_orphaned_run_enters_reconciliation_instead_of_staying_stuck` (a run whose driver died before recording its position becomes a reconciliation wait and replays nothing), `::test_a_reconciliation_resume_settles_only_with_business_evidence` |
| T08 | crash after the effect, before the receipt | `tests/test_storage_sqlite.py::test_a_process_that_dies_after_the_effect_reports_an_unprovable_outcome`; `test_runtime_resume.py::test_an_unproven_operation_stays_unknown_and_asks_for_evidence`, `::test_business_evidence_settles_an_unproven_operation`, `::test_a_reconciler_claim_without_evidence_is_refused`; `tests/test_tools_gateway.py::test_an_unprovable_outcome_is_reported_as_unknown_and_never_rerun` |
| T09 | crash after the receipt, before the checkpoint | `tests/test_storage_sqlite.py::test_a_settled_operation_is_replayed_after_a_restart`; `test_runtime_resume.py::test_a_settled_call_is_reused_and_only_the_waiting_one_is_dispatched` (the settled call's recorded result is reused; the handler is not called again) |
| T10 | one batch with a done call, a waiting call and an unknown one | `test_runtime_resume.py::test_a_settled_call_is_reused_and_only_the_waiting_one_is_dispatched` (partition + declared order), `tests/test_tools_core_bridge.py::test_every_status_keeps_its_own_name_and_only_success_is_not_an_error`, `::test_only_the_three_pending_statuses_suspend_the_run`, `tests/test_runtime_checkpoint.py::test_the_partition_must_cover_the_declared_batch_exactly` |
| T11 | two processes resume the same run | `test_runtime_isolation.py::test_a_second_worker_cannot_drive_the_same_run`, `::test_a_stale_worker_cannot_commit_after_losing_its_lease`, `::test_a_live_driver_cannot_be_recovered_from_under`, `tests/test_storage_sqlite.py::test_a_second_process_cannot_take_a_live_lease`, `::test_an_expired_lease_is_reclaimable_and_the_old_fence_is_dead`, `::test_a_lease_claimed_by_a_dead_process_is_still_held`, `test_runtime_isolation.py::test_a_lease_is_released_when_a_run_finishes` |
| T12 | the same ids in two namespaces | `test_runtime_isolation.py::test_the_operation_key_includes_the_namespace` (two distinct operations), `::test_a_second_namespace_cannot_read_or_resume_the_first_runs_record`, `test_runtime_default_harness.py::test_a_different_namespace_cannot_touch_the_same_run_id`, `tests/test_tools_gateway.py::test_a_namespace_mismatch_is_a_bug_not_a_denial` |
| T13 | duplicate approval, duplicate start, duplicate resume | `test_runtime_default_harness.py::test_a_duplicate_start_reuses_the_stored_state_instead_of_running_again`, `::test_starting_a_run_with_different_input_is_refused_and_changes_nothing`, `::test_a_second_invocation_while_running_is_busy`; `tests/test_tools_gateway.py::test_an_approved_call_executes_exactly_once`; `test_runtime_recovery.py::test_resuming_a_finished_run_is_refused_and_does_not_write_again` |
| T14 | denied or expired approval | `test_runtime_recovery.py::test_a_denied_decision_reaches_the_model_without_running_the_tool`, `tests/test_tools_gateway.py::test_a_denied_call_stays_denied`, `test_runtime_resume.py::test_an_expired_approval_goes_back_to_the_author_instead_of_running` |
| T15 | cancellation while waiting for the provider, and while a tool runs | `test_runtime_isolation.py::test_cancelling_from_another_thread_stops_a_blocked_provider` (a real other thread), `::test_a_cancelled_run_leaves_no_dangling_task_and_the_loop_stays_responsive`, `::test_cancellation_after_a_write_leaves_the_receipt_alone`, `test_provider_core_bridge.py::test_cancelling_a_slow_stream_is_bounded_and_reported_as_aborted`; final state: `test_runtime_default_harness.py::test_cancelling_an_active_run_records_a_cancelled_outcome`, `tests/core/test_core_loop_result.py::test_cancellation_between_turns_is_reported_as_cancelled` |
| T16 | a late event from an old attempt | `test_runtime_isolation.py::test_an_event_from_an_older_attempt_is_refused_with_a_reason`, `::test_a_stale_event_never_reaches_the_listener_or_the_transcript`, `::test_an_out_of_order_event_is_not_applied_twice`, `::test_an_event_from_another_namespace_or_run_is_refused` |
| T17 | the transaction committed, the consumer failed | `test_runtime_resume.py::test_a_listener_failure_does_not_roll_back_or_lose_the_events` (state intact, replay from the cursor delivers what was missed), `tests/test_storage_sqlite.py::test_state_and_events_are_visible_after_a_crash_at_fanout` |
| T18 | provider error, illegal frame, bad tool arguments | `test_provider_core_bridge.py::test_an_http_failure_is_an_error_terminal_with_a_machine_readable_kind`, `::test_a_stream_without_a_terminal_frame_is_refused_rather_than_reported_as_stop`, `::test_unparseable_tool_arguments_become_an_error_terminal_not_a_tool_call`, `::test_an_unrecognised_finish_reason_is_not_a_finished_answer`, `::test_missing_usage_fields_stay_missing`; `tests/test_provider_wire.py::test_an_unparseable_frame_names_the_json_error`; `test_runtime_default_harness.py::test_a_model_failure_is_failed_with_the_provider_kind` |
| T19 | future schema, corrupt checkpoint, missing batch | `tests/test_runtime_checkpoint.py::test_a_future_schema_version_is_refused`, `::test_a_corrupt_partition_in_a_record_is_refused_on_load`, `::test_a_missing_schema_version_is_refused_with_a_reason`; `tests/test_storage_sqlite.py::test_a_newer_schema_is_refused_not_guessed`; `test_runtime_isolation.py::test_a_future_envelope_version_is_refused`; `test_runtime_resume.py::test_a_suspended_record_without_a_batch_is_refused` |
| T20 | public events and run records leave no private material | `test_runtime_isolation.py::test_published_events_never_carry_host_secrets` (real provider with a key and a host header; the envelopes carry neither), `test_provider_core_bridge.py::test_a_thinking_signature_stays_on_the_block_and_out_of_public_payloads`, `::test_a_second_credential_path_is_refused`, `tests/core/test_core_events.py::test_message_update_rejects_raw_provider_event_in_public_payload`, `tests/test_events_and_versions.py`, `tests/test_provider_wire.py::test_the_api_key_travels_as_a_header_only`, `::test_a_credential_in_an_error_body_is_redacted` |

| T21 | one runner drives every entry point; explicit state and bounded tool concurrency | `tests/core/test_core_single_runner.py::test_the_compatibility_module_reexports_the_same_objects` (the old module and the runner are the same objects, and the harness drives the same kernel), `::test_the_old_loop_body_is_gone`, `::test_every_entry_point_calls_the_runner`, `::test_a_concurrency_limit_is_observed_and_does_not_reorder_results` (measured peak, unchanged result order), `tests/core/test_core_execution_state.py::test_a_recorded_event_stream_rebuilds_the_same_state_and_actions`, `::test_replaying_the_same_event_twice_changes_nothing`, `::test_a_repeated_event_is_ignored_with_a_reason_and_creates_no_second_action`, `::test_the_same_event_id_with_different_content_is_refused` |

| T22 | the commit port: the model's response is durable before its tool calls dispatch | `tests/core/test_core_execution_durable.py::test_the_state_is_committed_before_the_tool_batch_is_dispatched` (ordering asserted on the port itself), `tests/test_core_commit_port_crash.py::test_a_crash_inside_a_tool_leaves_the_declared_call_committed_and_the_effect_unproven` (**real child process** killed inside the handler with `os._exit`; the fsynced commit log shows `phase=running_batch`, the declared call and no result, while the effect log proves the handler ran), `::test_a_failing_commit_port_ends_the_run_instead_of_being_ignored`, `::test_a_commit_failure_at_the_batch_boundary_stops_the_dispatch`, `tests/test_runtime_execution_snapshot.py::test_a_pause_commits_the_explicit_state_alongside_the_batch`, `::test_the_outcome_reports_the_pending_work_projection`, `::test_a_snapshot_that_disagrees_with_the_batch_is_refused_on_resume`, `::test_a_record_without_a_snapshot_is_still_readable`, `::test_a_tampered_projection_cannot_make_the_snapshot_disagree`, `tests/core/test_core_execution_durable.py::test_a_future_or_missing_schema_version_is_refused`, `::test_an_unknown_phase_or_status_is_refused_not_guessed` |

| T24 | a `prepare_next_turn` hook replaces the context and its tool set | `tests/core/test_core_prepare_turn_tools.py::test_a_tool_revoked_by_prepare_next_turn_cannot_be_called` (handler never runs, result is "not found"), `::test_a_tool_granted_by_prepare_next_turn_can_be_called`, `::test_an_empty_replaced_tool_set_revokes_everything`, `::test_a_snapshot_with_messages_only_keeps_the_current_tool_set`, `::test_the_declarations_and_the_executable_set_cannot_drift_apart`. These exist because an independent audit reproduced the opposite behaviour in the first S3 implementation: a revoked tool still ran and a granted one could not be found |
| T23 | cancellation and isolation of a stale execution | `tests/core/test_core_cancellation_isolation.py::test_a_cancelled_run_executes_no_tool_handler` (handler counter stays empty), `::test_a_cancellation_does_not_discard_a_real_receipt`, `::test_the_first_cancellation_reason_wins`, `::test_a_settled_batch_from_an_old_turn_is_refused`, `::test_two_results_for_one_call_are_refused`, `::test_a_late_event_after_a_run_ended_cannot_start_a_new_turn`, `::test_a_settled_batch_in_a_newer_phase_is_refused_not_applied`, `::test_two_agents_on_one_loop_do_not_block_each_other`, `::test_the_event_stream_buffer_is_bounded_and_says_so_when_full`, `::test_a_cancelled_agent_run_leaves_no_dangling_task`; `tests/test_runtime_execution_snapshot.py::test_a_cancellation_while_suspended_is_recorded_and_recognized_before_resume` (nothing dispatched, refused afterwards), `::test_the_cancellation_record_keeps_the_first_reason`, `::test_cancelling_a_finished_run_does_nothing` |
| T25 | the wired commit boundaries of the real `DefaultHarness + SqlitePersistence` (F01–F10) | `tests/test_runtime_commit_boundaries.py`: **F01** `::test_f01_a_dying_handler_finds_its_call_declared_and_its_outcome_unclaimed` (real child, `os._exit` inside the handler; another process reads the `running_batch` snapshot, the assistant message, the declared `call-1` and the turn count while the ledger holds only an unsettled intent), **F02** `::test_f02_a_failed_boundary_commit_dispatches_nothing` (a controlled `commit_transition` failure at the dispatch port; an fsynced handshake records that the port was reached and asserts the effect file is still absent there, then handler calls = 0, no ledger row, no further model request, `storage_conflict` preserved), **F03** `::test_f03_the_request_phase_is_persisted_before_the_provider_sees_the_request` (the provider bridge reads the store from its own connection), **F04** `::test_f04_a_handler_that_dies_before_its_effect_leaves_the_call_declared_and_unproven` (child; the snapshot claims nothing, recovery asks the ledger for evidence, and the batch-less suspension is refused rather than guessed), **F05** `::test_f05_a_settled_call_stays_settled_and_is_not_dispatched_again` (child; one ledger row, receipt kept, handler not re-run), **F06** `::test_f06_a_pause_committed_before_the_driver_finishes_is_already_consistent` (child dies in the pause fanout; a second child resumes after the bounded lease wait and writes exactly once), **F07** `::test_f07_a_normal_multi_turn_run_writes_each_message_once`, `::test_f07_a_resume_replaces_the_placeholder_instead_of_appending_a_second_result`, `::test_f07_a_run_may_pause_more_than_once_and_finishes_once`, `::test_f07_a_pause_does_not_refresh_the_turn_budget`, `::test_f07_results_are_assembled_in_declaration_order_when_handlers_finish_out_of_order` (handshake-forced completion order `[c3, c1, c2]`; the stored transcript **and** the next real provider request both carry `[c1, c2, c3]`, each result checked against its own content), `::test_f07_a_partly_settled_batch_is_assembled_in_declaration_order_after_a_resume`, **F08** `::test_f08_an_expired_lease_before_the_boundary_commit_dispatches_nothing`, `::test_f08_a_concurrent_cancellation_survives_and_stops_the_dispatch` (real time and a real concurrent `cancel()`; the newer fact wins, the neighbouring run is untouched, the next entry commits `cancelled`), **F09** `::test_f09_a_failed_terminal_notification_leaves_one_committed_terminal_fact`, `::test_f09_an_interrupted_run_keeps_the_committed_history_exactly_once` (the context is not re-appended), `::test_f09_a_second_entry_does_not_revive_or_rewrite_a_finished_run`, **F10** `::test_f10_a_record_without_a_snapshot_is_read_on_its_batch_alone`, `::test_f10_an_unknown_execution_schema_is_refused_instead_of_guessed`, `::test_f10_a_run_record_without_a_schema_version_is_refused` |
| T26 | C1: a complete request is measured, and the budget verdict is honest (E01–E03) | `tests/test_context_measurement.py`: `::test_e02_the_tool_schemas_are_counted_even_when_the_chat_text_is_tiny` (a 4000-character tool schema outweighs a one-line chat, so a chat-only measure is a lie), `::test_e02_the_estimate_covers_every_part_and_says_how_it_was_measured` (`system`/`tools`/`messages`/`protocol`, total is their sum), `::test_e02_the_output_reserve_is_deducted_once` (1000 − max(200, 300) − 50 = 650, explicitly not 450), `::test_e02_the_capacity_uses_the_one_existing_formula`, `::test_e02_an_unknown_output_reserve_is_reported_instead_of_assumed_zero` (`fits is None`, and `UnknownPolicy.REFUSE` refuses), `::test_e02_a_policy_without_a_declared_window_reserve_is_explicit_about_it`, `::test_e02_thinking_material_that_is_re_sent_is_counted`, `::test_e03_an_unknown_window_reports_unknown_and_invents_no_percentage`, `::test_e03_an_image_makes_the_estimate_unknown_rather_than_zero`, `::test_e03_the_default_estimator_never_claims_exactness_and_is_replaceable`, `::test_e03_a_partly_measurable_request_must_not_report_a_total`, `::test_e01_a_zero_capacity_request_never_reaches_the_wire` (real loopback provider; zero transport calls), `::test_e01_the_byte_limit_is_checked_independently_of_the_token_estimate`, `::test_the_gate_measures_the_same_request_and_the_same_bytes_that_are_sent` (the measured request and the wire body are the same values), `::test_a_request_with_no_measurable_limit_still_reports_what_it_measured`, `::test_an_invalid_budget_is_refused_before_anything_is_measured` |
| T27 | C2: dependency-complete, deterministic projections (E04–E07) | `tests/test_context_projection.py`: `::test_e04_a_tool_round_trip_is_one_fragment_that_is_never_cut`, `::test_e04_parallel_results_stay_correlated_and_in_source_order`, `::test_e04_an_unanswered_call_is_reported_and_never_answered_for_the_model` (no caller is invented for an orphan result, no answer for an open call), `::test_e05_dropped_tool_declarations_are_replayed_into_the_baseline`, `::test_e05_a_revoked_tool_does_not_come_back_in_the_baseline`, `::test_e05_sections_and_prompt_survive_the_window`, `::test_e05_a_projection_that_would_change_the_effective_state_is_refused` (the equivalence guard fires when the baseline is broken), `::test_e06_the_current_turn_is_kept_or_the_projection_refuses`, `::test_e06_a_host_mandated_constraint_is_kept_or_the_projection_refuses`, `::test_e07_the_same_inputs_produce_the_same_projection`, `::test_e07_the_transcript_is_never_touched` (the same objects, and an unchanged `message_to_json`), `::test_e07_identical_messages_are_not_deduplicated`, `::test_e07_the_projection_carries_its_provenance`, `::test_the_callers_conversion_is_what_gets_measured_and_the_cache_is_bounded`, `::test_an_unknown_capacity_keeps_everything_and_reports_unknown`, `::test_an_empty_transcript_projects_to_nothing`, `::test_a_projector_refuses_an_unusable_configuration`, `::test_a_measured_projection_reports_the_parts_of_the_real_request`, `::test_the_fragment_kinds_are_the_ones_the_reasons_name`; the four former xfail cases are now plain regression tests: `tests/test_context_boundaries.py::test_boundary_1_a_declared_system_entry_is_not_silently_dropped`, `::test_boundary_2_a_message_over_the_whole_budget_is_refused`, `::test_boundary_3_a_zero_capacity_yields_nothing_to_send`, `::test_boundary_4_a_tool_call_and_its_result_are_never_split` |
| T28 | C3: the managed context path through the real harness, over a real wire (E09/E10) | `tests/test_context_wiring.py`: `::test_e09_the_projection_facts_are_durable_before_the_bytes_are_sent` (the provider's gate reads SQLite from its own connection and compares the committed request view with the body it is about to allow), `::test_e09_a_single_turn_run_prepares_once_and_keeps_the_transcript`, `::test_e09_each_turn_prepares_once_and_the_round_trip_travels_intact`, `::test_e09_a_compacted_view_goes_to_the_wire_while_the_transcript_stays_whole`, `::test_e10_a_preparation_refusal_sends_nothing_and_is_a_budget_stop`, `::test_e10_the_final_byte_gate_refuses_after_preparation_and_sends_nothing`, `::test_e10_a_failed_preparation_commit_dispatches_nothing` (a real store whose prepared-commit fails, with an fsynced handshake), `::test_e20_an_ambiguous_configuration_is_refused_before_dispatch`, `::test_e20_a_harness_controller_must_expose_prepare`, `::test_a_resumed_attempt_prepares_again_and_never_duplicates_the_transcript`; the two former wiring cases are now plain regression tests: `tests/test_context_boundaries.py::test_boundary_5_a_managed_projection_does_not_delete_the_conversation`, `::test_boundary_6_the_dead_budget_hook_is_replaced_by_a_real_port` |
| T29 | C4: bounded tool-output views, artifact references, sourced task notes (E11/E12) | `tests/test_context_artifacts.py`: `::test_e11_the_store_is_content_addressed_immutable_and_refuses_rather_than_evicting`, `::test_e11_a_reference_must_be_a_content_id` (a path, a URL and a bare handle are all refused), `::test_e11_a_bounded_view_names_the_original_and_the_omission`, `::test_e11_a_store_that_cannot_hold_the_original_stops_the_projection`, `::test_e11_the_projection_substitutes_content_only` (id, name, error flag, details, timestamp and the arguments are unchanged; the transcript is not touched), `::test_e11_the_bounded_view_still_has_to_fit_and_only_one_substitution_per_call`, `::test_e11_a_projector_needs_both_a_policy_and_a_store`, `::test_e11_the_controller_records_the_references_it_produced`, `::test_e11_the_read_tool_goes_through_the_gateway_and_declares_a_read_effect` (real gateway, real receipt, a second offset read, an unknown reference refused as an error result, `/etc/passwd` refused by the validator), `::test_e12_a_note_carries_its_source_and_a_model_suggestion_is_not_a_fact`, `::test_e12_an_evidence_note_must_name_its_evidence`, `::test_e12_an_entry_whose_evidence_is_gone_stops_being_a_fact`, `::test_e12_a_new_user_instruction_replaces_the_goal`, `::test_e12_the_rendered_view_is_bounded`, `::test_e12_the_notes_are_derived_data_a_host_can_keep_as_a_required_message` |
| T30 | C5: bounded summaries, strict publication, a durable budget (E13/E14) | `tests/test_context_summary.py`: `::test_e13_with_no_summarizer_the_deterministic_projection_answers`, `::test_e13_a_projection_that_keeps_everything_never_calls_the_summarizer`, `::test_e13_the_summary_replaces_a_stable_prefix_and_keeps_the_tail_verbatim` (the newest turn is the same object, the round trip bis its side, and the summary never enters the system prompt), `::test_e13_the_summary_retains_more_history_than_dropping_alone`, `::test_e13_usage_is_recorded_separately_and_missing_cost_is_unknown`, `::test_e13_the_call_budget_is_absolute_and_the_cache_prevents_a_second_bill`, `::test_e13_an_input_over_the_character_limit_is_refused_before_the_call`, `::test_e13_a_summary_longer_than_the_output_limit_is_not_used`, `::test_e13_a_failed_or_timed_out_summary_keeps_the_original_data`, `::test_e13_a_real_timeout_is_bounded`, `::test_e13_an_empty_answer_is_refused`, `::test_e13_a_summarizer_must_return_a_summary_result`, `::test_e13_an_invalid_budget_or_configuration_is_refused`, `::test_e14_a_summary_for_a_moved_head_is_refused`, `::test_e14_a_publication_is_refused_when_the_transcript_moved_under_it`, `::test_e14_the_summary_records_its_source_range_and_the_budget_it_used`, `::test_e14_a_resume_continues_the_recorded_budget_instead_of_refreshing_it`, `::test_e14_an_unconfirmed_cost_survives_a_restore`, `::test_e14_a_record_without_summary_fields_reads_as_nothing_spent`, `::test_e14_the_controller_needs_a_summarizer_to_summarize_and_a_strict_window_can_refuse`; the harness-level case is `tests/test_context_wiring.py::test_a_resume_does_not_refresh_the_summary_allowance` (a real pause, a second harness, a real summarizer count of 0) |
| T31 | C6: the managed context across process boundaries, schemas and scopes | `tests/test_context_durability.py`: `::test_c6_a_crash_inside_a_prepared_request_leaves_the_view_and_its_facts` (**real child**, `os._exit(9)` inside the model request after the preparation commit; the parent reads `phase=requesting_model`, `execution.request_view`, the versioned facts and `pending_work.request_prepared` from SQLite), `::test_c6_a_committed_artifact_reference_is_resolvable_by_another_process` (**real child**, durable `SqliteArtifactStore`; the parent reads 14089 characters back byte-for-byte from the reference the dying process committed), `::test_c6_an_unknown_projection_schema_is_refused_not_guessed`, `::test_c6_a_record_written_before_this_round_still_reads`, `::test_c6_the_artifact_store_refuses_a_newer_schema`, `::test_c6_a_volatile_store_cannot_hold_a_reference_a_host_requires_to_survive`, `::test_c6_the_projector_refuses_to_bound_when_the_host_requires_durable_references`, `::test_c6_a_cache_never_crosses_a_scope`, `::test_c6_the_committed_facts_carry_no_message_text_or_secret`, `::test_c6_the_same_inputs_rebuild_the_same_projection_in_a_fresh_process_view`; `tests/test_context_long_conversation.py`: `::test_a_long_conversation_projects_legally_and_equivalently` (60 generated turns; every window is protocol-legal and state-equivalent, and the revoked tool never comes back), `::test_a_long_conversation_projects_deterministically_across_instances`, `::test_an_impossible_window_refuses_with_zero_transmissions`, `::test_a_long_conversation_runs_through_the_harness_and_keeps_its_transcript`, `::test_the_fixture_itself_is_stable` |

| T32 | per-call settlement: a finished call is durable while its sibling still runs | `tests/test_runtime_partial_settlement.py::test_t3_a_finished_call_is_durable_while_its_sibling_still_runs` (a real `DefaultHarness` over SQLite; a **separate `SqlitePersistence` connection** reads call A's committed observation, its result and its argument digest while B's handler is still blocked; the transcript is untouched), `::test_t3_the_ledger_records_both_operations_once`, `::test_t3_the_declaration_is_committed_before_any_dispatch` (the commit port sees `declared,declared` before any handler runs, then `observed,declared`). Baseline probe (same deployment, `src/` reverted): committed partition `[]`, "call A result in the store: False" |
| T33 | the bounded batch session and the sequential acknowledgement | `tests/core/test_core_tool_execution.py` (the whole existing suite: start order, end order, result-message source order, concurrency limit, cancellation between calls, terminate — unchanged through the one shared session), `tests/test_runtime_partial_settlement.py::test_t3_*` (the session's observations are committed one at a time) |
| T34 | the reducer's per-call rules | `tests/test_runtime_partial_settlement.py::test_two_turns_that_reuse_a_tool_call_id_are_two_calls` (end to end through the harness: turn 1 writes `call-1`, turn 2 reuses `call-1` with other text, both writes happen and the ledger holds `request:1:call-1` and `request:2:call-1`), `::test_t2_an_observation_updates_only_its_own_call`, `::test_t2_a_repeated_observation_is_ignored_and_a_conflict_is_refused`, `::test_t2_an_observation_from_another_batch_or_attempt_is_refused`, `::test_t2_a_settled_observation_must_carry_its_result` |
| T35 | the ledger's read capability and atomic admission | `tests/test_tools_ledger_recovery.py::test_observe_distinguishes_absent_open_receipt_and_unavailable` (four answers, none collapsed), `::test_admit_distinguishes_the_four_decisions`, `::test_two_connections_racing_the_same_operation_admit_exactly_once`, `::test_two_model_actions_reusing_a_call_id_get_their_own_receipts` (**through `gateway.invoke`**: one run, one tool-call id, two batches → two operations, handler twice, and re-issuing the same logical call still replays), `::test_a_logical_call_reused_with_different_arguments_is_refused` (the same logical call with different arguments is a contract violation, refused, handler not run), `::test_a_different_model_action_with_the_same_call_id_is_refused` (the port-level rule), `::test_settle_is_idempotent_and_refuses_to_overwrite`, `::test_promote_only_moves_unknown_and_keeps_its_evidence`, `::test_the_gateway_replays_an_existing_receipt_instead_of_running_twice`, `::test_the_gateway_reports_an_open_operation_as_unproven_without_running_it`, `::test_the_gateway_calls_begin_only_when_the_ledger_lacks_the_capability`, `::test_the_logical_reference_binds_the_model_action` |
| T36 | recovering a batch the process died in the middle of | `tests/test_runtime_partial_recovery.py::test_t4_the_crash_window_leaves_a_readable_prefix` (**real child**, `os._exit(9)` inside call B: A's result and the ledger receipt are durable, B's intent is open, C has no row), `::test_t4_recovery_barriers_on_the_unproven_call` (A reused, B uncertain, **C not dispatched**, a recorded batch that names all three and a well-formed transcript), `::test_t4_evidence_converges_the_call_and_the_rest_runs_once` (handler trace `a1:A, a1:B, a3:C` — each exactly once), `::test_t6_a_settled_receipt_is_filled_in_without_running_the_handler` (**real child** dies after `settle`, before the run records the observation; the parent reads the receipt back and the handler count stays 1), `::test_t6_a_fully_observed_batch_is_assembled_without_running_anything` (**real child** dies on the settle commit after every call was observed: recovery assembles the single transcript turn in declaration order and dispatches nothing) |
| T37 | `unknown -> succeeded/failed` convergence with business evidence | `tests/test_runtime_partial_recovery.py::test_t4_failed_evidence_is_a_result_not_a_retry` (a confirmed failure is recorded, the operation is not repeated, the batch continues), `::test_t4_a_ledger_convergence_recorded_before_the_run_commit_is_read` (the ledger is promoted first; a crash between the two does not re-ask), `tests/test_tools_ledger_recovery.py::test_promote_only_moves_unknown_and_keeps_its_evidence` (only an unproven row, only `succeeded`/`failed`, evidence must name its source, a confirmed success is never rewritten) |
| T38 | compatibility of the new records | `tests/test_runtime_recovery_compat.py::test_a_version_one_snapshot_is_read_conservatively`, `::test_an_unknown_execution_state_version_is_refused`, `::test_an_operations_table_without_the_model_action_column_migrates_in_place`, `::test_a_legacy_snapshot_without_a_declaration_keeps_the_conservative_orphan_path`, `::test_the_run_turn_budget_survives_recovery` |
| T39 | the cross-process demonstration of the whole chain | `examples/07_partial_batch_recovery.py` (A settled, the barrier on B, evidence converging B, C run exactly once; asserted by `tests/test_examples_partial_recovery.py`) |

## What is *not* verified here

Recorded honestly, because a missing row is not a passing row:

| Area | State |
| --- | --- |
| `unknown -> executed/failed` convergence | **implemented and verified for the built-in ledger.** A host-supplied reconciler returns evidence that names its source, the ledger owner promotes the row (only an *unproven* row, only `succeeded`/`failed`, evidence recorded with the receipt) and the run is then updated, so a crash between the two is re-read rather than re-asked. The still-open part is a *generic* rule for a host-owned ledger that does not implement the capability, and an operator-facing audit entry: a host without it keeps the previous conservative behaviour, and the promotion is not a public API contract yet. |
| the measurement port inside a real run | **wired and crashed against.** `DefaultHarness(context_controller=...)` prepares and commits the request view before every dispatch, over loopback HTTP; a preparation or byte-gate refusal reaches the wire zero times; a child that dies inside the prepared request leaves the view, its facts and the phase readable; and a durable artifact reference is resolved byte-for-byte by the parent process. What is still *not* verified is the semantic question only: whether a model answers better with this projection (a real model + a fixed task), and any platform other than this one. |
| semantic context quality (plan section 12) | **not evaluated.** The deterministic gates all hold on the 60-turn fixture (protocol legality, state equivalence, determinism, zero transmissions on refusal), but "fewer dropped constraints / better task success than no projection" needs a real model, a fixed repository and a fixed budget. No number is reported, and none is implied. |
| `DefaultHarness` without a controller | unchanged and still the default: with no `context_controller` the transcript *is* the request view, and the measurement port is not consulted at all. Every row above that mentions projection facts is about a configured controller. |
| Python 3.10 | **executed in the alpha round** (CPython 3.10.14); **not executed after S0–S6**, because no 3.10 interpreter is installed on this machine any more. The static gates in `tests/test_python_floor.py` (`ast.parse(feature_version=(3, 10))` plus a scan for 3.11+/3.12+/3.13+ APIs) still hold and are what keeps the floor from drifting meanwhile — they complement a run, they do not replace it. |
| Linux / Windows | **not executed**. They are in the CI matrix, but the first CI run never started (account billing/limit, an external blocker). Path handling, encoding and SQLite are the places where a "works on macOS" claim usually breaks. |
| GitHub Actions | **never ran**. The workflow is a plan with a local equivalent: `scripts/ci_check.py --offline` runs the same steps on a workstation, and that is what is reported. |
| a real model provider | **not called** by any automated check. The provider tests use a loopback HTTP server; `examples/optional/real_model_edit.py` is the manual path and is outside the gate. |
| exactly-once for arbitrary external effects | **not claimed**. The package makes an unprovable outcome visible (`unknown`) instead of promising it cannot happen. |
| cross-database atomicity | **not claimed**. The run store, the operation ledger and the approval ledger may be three files (as in `examples/05_durable_approved_edit.py`); recovery works from references and receipts. |
| the core state-machine restructure (S2+) from `core-state-machine-implementation-plan.zh-CN.md` | **implemented: S0-S6**. The explicit state, the pure reducer and the single runner are in place (`core/execution.py`, `core/transitions.py`, `core/runner.py`) and every entry point goes through them. The migration table records each stage's status, including what each stage deliberately left undone. |
| a RUNNING orphan's configuration and policy drift | **verifiable since the R1 fix, for records written from schema 3 on.** The deployment a batch was declared under is committed *before* the first dispatch (`ExecutionState.arrangement`), and recovery rebuilds the batch from that recorded baseline and compares it with the deployment that is resuming, so an orphan refuses instructions/config/tools/policy drift before dispatching. A record that carries **no** baseline (schema 1/2) is refused rather than filled in with current values: a check that cannot be filled in is not a check. `tests/test_runtime_recovery_gaps.py` covers both entry points across all four dimensions. |
| the ledger's own view inside a report | **verified as read-only and scoped, with limits stated.** Rows are read through a read-only connection and scoped by namespace *and* run; a backend without the read capability makes every operation reference `unsupported` rather than "absent". What is not verified: a host backend that implements the read capability incorrectly (its own integration to test), and multi-host reads while another process writes (the report marks such a view `non_atomic` instead of claiming one moment). |
| a model's coding ability | **not measured at all.** The evaluation line is offline: the scripted adapter answers, so the cases measure the harness's protocol (recovery reuse, atomic admission, budget enforcement, drift refusal, exactly-once effects), never model quality. A real-model run needs a configured adapter, a model, repeats and a budget, and without one the cases are reported `not_run`. |
| admission under production concurrency | **not verified.** The atomic-admission claim is measured with two real SQLite connections racing in one process and with single-process fault windows. A multi-host race (many writers, real network filesystems, SQLite on NFS) has not been exercised. |
| per-tool settlement under a host-owned ledger | **not verified end to end.** `ownership == "host"` is covered on the normal path, and a ledger that offers no read capability is *refused* by recovery rather than guessed at; whether a real host gateway implements `RecoverableLedger` correctly is the host's integration to test. |

## Release record for this alpha

Two record blocks, because the state-machine round (S0–S6 of
`docs/core-state-machine-implementation-plan.zh-CN.md`) changed the suite and was measured
separately from the round that produced the alpha itself. Both are the same version
(`0.1.0a2`, local candidate, nothing uploaded).

### The context-engineering round (C0–C6, 2026-10-15): what was executed

| Item | Value |
| --- | --- |
| suite, Python 3.12.13 (macOS arm64, this checkout, `.venv` with all extras) | **897 passed, 1 skipped** in 40.4s (793 before this round: +16 measurement tests, +19 projection tests, +10 wiring tests, +15 artifact/notes tests, +21 summary tests, +15 durability/long-conversation tests, one example trial test, and six characterization cases that were marked `xfail(strict=True)` until their phase landed — all six are released) |
| `scripts/ci_check.py --offline --wheelhouse build-wheelhouse` | **all six steps ok** (offline install, package tests, cold-import fence, build wheel+sdist and run the examples outside the source tree, markdown targets, provenance files) |
| C0 target commands | `pytest -q tests/test_context.py tests/test_context_archive.py` → **20 passed** (the plan's baseline, unchanged); the four section 2.2 probes reproduced with `TranscriptEntry` + `WindowedProjector` (measured output in `docs/context-preparation-baseline.zh-CN.md`) |
| C0 characterization | `pytest -q tests/test_context_boundaries.py` → **6 xfailed**; the same file with `--runxfail` → **6 failed**, each for the stated reason (a live defect is a marker, not a green test) |
| C1 target command | `pytest -q tests/test_context_measurement.py` → **16 passed**; with the other context files → **34 passed, 6 xfailed** |
| what C1 changed | a new measurement port (`context/measurement.py`): the *whole* request is measured (system, every tool schema, the messages, protocol overhead); the default estimator is labelled a heuristic and never claims exactness; the output reserve is the larger of the policy reserve and the request's own cap, deducted once through the existing `ContextWindow.request_capacity`; an unknown window, estimate or reserve yields `fits is None` (never a fabricated percentage, never `True`); `UnknownPolicy.REFUSE` refuses; the final byte limit is checked on the serialized body through the provider's existing `PayloadGate`, so a refusal is zero transport calls |
| what C1 did **not** do | no harness wiring (C3): the gate is usable by any host that builds the provider, but `DefaultHarness` still configures no budget, and the measurement is not yet part of a run's committed state |
| C2 target command | `pytest -q tests/test_context_projection.py` → **19 passed**; the five context files together → **59 passed, 2 xfailed** |
| what C2 changed | `context/projection.py`: the transcript is grouped into complete fragments (an assistant turn plus the results answering the calls it declared; an orphan result stays an orphan), the window is always a suffix, the dropped fragments' system/tool updates are replayed into one baseline message, and the effective prompt/sections/tool set are re-verified against the full transcript before the result is returned. The current turn and any host-mandated message are required: keeping them or refusing, never quietly sending something else. The projection is a pure function with a bounded measurement cache, never edits the transcript, never de-duplicates identical text, and reports its own provenance. The four C0 probe markers were released (they are plain regression tests now), and `WindowedProjector` was fixed and documented as the legacy character view |
| what C2 did **not** do | no harness wiring (C3), no bounded tool-output view or artifact reference, no summary (C4/C5): a mandatory set that still does not fit refuses instead of truncating a tool result or its arguments |
| C3 target command | `pytest -q tests/test_context_wiring.py` → **10 passed**; `pytest -q tests/test_context_boundaries.py` → **6 passed** (no `xfail` left) |
| what C3 changed | the model request is now two explicit steps: `PrepareRequest` (no network) produces the view and its versioned facts, the reducer records them as `RequestPrepared`, the existing commit port commits them, and only then `SendModelRequest` dispatches. `context/controller.py` composes the C2 projector with the C1 budget and returns a *refusal* instead of raising when the minimum required context does not fit, so the run records `usage_limited` + `context_budget_exceeded` without asking a model or spending a turn. `DefaultHarness(context_controller=...)` wires it for `start` and `resume` alike, scope bound to the run identity, and `RunRecord.context_state`/`execution.request_view` are written in the same transaction as the state they describe. The dead `project_context` seam was removed, and combining `prepare_context` with `transform_context`/`persist_transformed_context` is refused before dispatch |
| first-delivery trial (run again with the full gate below) | `python examples/06_managed_context_edit.py` → **exit 0**, offline, scripted provider: a three-turn coding task where the third request no longer fits, so the controller drops four older messages (`kept [3]`, `baseline_synthesized=True`), while the transcript keeps all seven messages and the model echoes the bytes the tool really wrote. Also run by `tests/test_example_managed_context.py` and by the release verifier's `examples/*.py` sweep |
| what C3 did **not** do at the time | C4–C6. All three landed in the same round: bounded tool-output views with durable artifact references and a READ-effect reader, a sourced task view, a budgeted summary with strict publication, process-level crash windows for the new fields, and a long-conversation fixture |
| C4 target command | `pytest -q tests/test_context_artifacts.py` → **15 passed** |
| what C4 changed | `context/artifacts.py` (immutable content-addressed store, `bounded_tool_output`, `read_artifact`), `context/notes.py` (sourced task notes), `tools/artifact_read.py` (the READ-effect reader) and `storage/artifacts.py` (the durable store). The projector stores the original *before* it writes a reference, rewrites content only, and refuses to produce any view when the store cannot hold it. `ToolOutputPolicy.require_durable` refuses a volatile store outright |
| C5 target command | `pytest -q tests/test_context_summary.py` → **21 passed**; the harness case in `tests/test_context_wiring.py` → **11 passed** |
| what C5 changed | `context/compaction.py`: a `SummaryCompactor` that calls nothing unless the deterministic projection dropped something and a host injected a summarizer; the tail is never summarized; the summary travels as a user message; publication must still match the source head; failures and timeouts keep the original and record why; the budget and usage are committed with the facts, so a resume continues the recorded spend |
| C6 target commands | `pytest -q tests/test_context_durability.py` → **10 passed**; `pytest -q tests/test_context_long_conversation.py` → **5 passed** |
| tree-outside release verification (public API and persisted shapes changed) | `scripts/verify_release.py --offline --wheelhouse build-wheelhouse --out build/release`, run at `6f63d17` with a **clean** tree: wheel **873 passed / 25 skipped**, sdist **873 passed / 25 skipped**, and **all six examples exit 0** from the installed artifacts (including the new managed-context trial); artifacts `yanxu_harness-0.1.0a2-py3-none-any.whl` (74 files) and `.tar.gz` (170 files). The digests stay out of this file for the reason the alpha round recorded — this document is part of the sdist — and travel in `build/release/SHA256SUMS` next to `verification-report.md`, which names the commit and the clean tree |
| what C6 changed | two real child-process crash windows (a prepared request, and a durable artifact reference read back by the parent), the unknown-schema refusals for both new versioned shapes, the scope-isolated summary cache, a check that committed facts carry no message text or secret, a generated 60-turn fixture with the deterministic gates (protocol legality, state equivalence, determinism, zero transmissions on refusal), and the first-delivery trial |
| what the first delivery still does not claim | better answers with a projection: that needs a real model and a fixed task, and is recorded as not executed (section 12 of the context plan). A projected-away completed round trip cannot be quoted by the model — the trial's example says so in its own output |
| still not executed in this round | remote CI; Python 3.10/3.11 (no matching interpreter or wheelhouse here); Linux/Windows; a real model provider; vector search, repo-wide indexing, cross-session memory, automatic permission decisions and subagents (all out of scope by the plan). The 25 release-verification skips are the usual checkout-only gates (packaging metadata, build scripts, documents) plus the interpreter-specific `yaml` extra |

### The recovery-fix, diagnostics and evaluation round (R0–R3, D0–D3, E0–E2, 2026-10-16): what was executed

Baseline for this round: `2c8a324`. The review that opened it
(`docs/per-tool-settlement-recovery-acceptance-review.zh-CN.md`) is kept as written, with the
fixes recorded in its §7.

| Item | Value |
| --- | --- |
| suite, Python 3.12.13 (macOS arm64, this checkout, `.venv` with all extras) | **1059 passed, 1 skipped** in 58.5s (952 before the round) |
| `scripts/ci_check.py --offline --wheelhouse build-wheelhouse` | **all six steps ok**, package tests **1059 passed / 1 skipped**; the outside-the-tree step now also runs the offline eval case and the read-only diagnostics CLI against the installed wheel |
| red first, then fixed | `tests/test_runtime_recovery_gaps.py` was committed **before** the fixes and failed on the unfixed tree: the drifted deployment dispatched C and asked the model (`['notes.a', …, 'notes.c']` where `['notes.a', 'notes.b']` was required); the 0.03s budget only started after the 3s handler had been awaited (`completed`, not `usage_limited`); and a receipt the ledger confirmed as `failed` was ignored, leaving the run `suspended` where `completed` was required |
| R1 target evidence | `pytest -q tests/test_runtime_recovery_gaps.py` → the orphan and the suspended entry point each refuse instructions/config/tools/policy drift **before** dispatching, and a snapshot with no baseline is refused with "no recorded arrangement baseline" (`tests/test_runtime_recovery_compat.py::test_a_version_two_snapshot_without_a_baseline_is_refused_by_recovery`) |
| R2 target evidence | one bounded cancellable drive per invocation: a blocking recovered handler under `max_runtime_seconds=0.03` ends `usage_limited` / `max_runtime_exceeded` with no model request and the admitted call still in the ledger; `Harness.cancel` reaches a handler the recovery redispatched; and a **second SQLite connection** reads a recovered call's committed observation while the next call blocks |
| R3 target evidence | a confirmed `failed` receipt converges with no reconciler (the model sees the failure, the call after it runs once, the run completes); `unknown` and `deferred` rows still stop the batch with the question left with the host, and dispatch nothing behind it |
| two further real defects found while fixing | (1) `ToolBatchSession` blocked forever in `queue.put(None)` when the consumer had already stopped, so a deadline or a cancellation inside a sequential batch deadlocked the close — the run could not stop; fixed by offering the end-of-batch marker non-blockingly once `aclose` has marked the session closed. (2) core dropped a tool's own `is_error` verdict (`_execute_prepared` always returned `False`), so a denied call reached the model as a success; fixed by `result_is_error` |
| D0/D1 target evidence | `pytest -q tests/test_diagnostics_types.py tests/test_diagnostics_measurements.py` → **28 passed**: unknown measurements carry no amount, estimated ones name their estimator, a duration needs two recorded endpoints on one monotonic clock, an entry without a recorded attempt does not borrow the reader's, per-request usage is de-duplicated by *real request instance*, dispatch is durable before the response, an interrupted request keeps a start and no duration, per-call spans are their own events, and timing is excluded from the observation digest |
| D1 gap inventory | `docs/diagnostics-facts.zh-CN.md`: what was already committed, the four facts this round added (dispatch window, request completion, per-call span, the partition's timing copy), and what is deliberately not recorded with the reason |
| D2/D3 target evidence | `pytest -q tests/test_diagnostics_reader.py` → **19 passed**: a real run explained from its own records; the reader changes no byte of the store or the ledger and runs no handler; ledger rows are scoped by namespace *and* run; a run is not readable under another tenant's identity; a ledger without the capability reports `unsupported` (not "absent"); a page without this run's events still advances the global cursor; the scan bound and `next_cursor` are explicit; a suspended run shows what it waits for; a stage with no record is *missing*, not instant; Markdown escapes a record's free text; a committed payload's unvetted fields are summarised with the count of what was omitted |
| D3 sample | `docs/samples/partial-recovery-report.json` / `.md`: a real partial-batch recovery (A settled, B's intent open, C never dispatched) read back by the read-only inspector — cross-attempt attribution, receipt sources, the reconciliation wait and an unknown measurement; generating commands in `docs/samples/README.md` |
| E0–E2 target evidence | `pytest -q tests/test_evals_offline.py` → **40 passed** (the plan's §8.3 first batch, one case per category: locate a defect, fix an implementation, run the tests and review a diff, approval pause and resume, partial batch with evidence, drift refusal, deadline during recovery, long context whose auxiliary call is cancelled): all five frozen cases pass on the real harness, plus the negative controls (an answer that claims success but is wrong **fails**; editing the fixture's own tests fails; a changed verifier is `infra_error`; a premise that does not hold is `invalid_result`; a real-model case with no adapter is `not_run`; repeats are isolated; a comparison keeps a baseline failure a failure, refuses different questions, keeps quality/reliability/cost apart, and flags a small real-model sample) |
| E-line negative controls | an answer that says it is done without naming the recorded defect fails; naming the wrong function fails; "fixing" the file in a location-only task fails; a review that claims the tests pass while the command exits non-zero fails; a review that never runs them fails; and the summary case's verifier rejects a completed run with an unaccounted auxiliary call while accepting `usage_limited` with exactly one unknown-cost call |
| E1 fault handling | the crash cases spawn a real child (`python -m yanxu_harness.evals.child`) that exits `os._exit(9)` inside the second probe; the result records `fault: "process-exit"` and the exit code, and the recovery continues the *same* logical run (the run's lease is waited out, never bypassed) |
| E2 samples | `docs/samples/evals/results.json` + `summary.md` (the whole suite at this commit) and `comparison.json` + `comparison.md` (the same frozen case with a wrong answer versus the right one: `failed → passed`, `changed: yes`, and no cost total that hides the unknown entries) |
| usage honesty | the report's cost section never produces a total: measurements are grouped by unit, and each group states how many are actual/estimated/unknown and whether it is complete. A scripted provider that reports nothing yields `unknown` with the reason, never `0` |
| compatibility and formats | `EXECUTION_STATE_SCHEMA_VERSION` 3 → 4 (1–3 still read; a v1/v2 record has no arrangement baseline and is refused by a recovery, which `tests/test_runtime_recovery_compat.py` pins); `DIAGNOSTIC_SCHEMA_VERSION` 1 and `EVAL_SCHEMA_VERSION` 1, both refusing an unknown version |
| tree-outside release verification (public API, persisted formats and entry points all changed) | `scripts/verify_release.py --offline --wheelhouse build-wheelhouse --keep`, last run at `4d155dc` in a **clean worktree of that commit**: wheel **1035 passed / 25 skipped**, sdist **1035 passed / 25 skipped**; all **seven** examples exit 0 from the installed artifacts; the **offline eval case** and the **read-only diagnostics report** both run from the installed wheel (the report prints 19 `OK:` lines because each artifact runs the same set). Artifacts of that run: `yanxu_harness-0.1.0a2-py3-none-any.whl` (sha256 `4bba81c0…`) and `.tar.gz` (sha256 `031e6e98…`), with the same digests in that run's `SHA256SUMS` beside `verification-report.md`, which names the commit and states the tree was clean. (Two earlier runs in the same round: `8f574d9` → 1025/1025, and `0068d93` → 1034/1034, both clean; the wheel digest changes between runs because the build embeds its own timestamp, which is why each run's `SHA256SUMS` is the copy to check.) |
| phase commits | `e684cef` (R0 red tests) · `dccf06b` (R1) · `e652656` (R2) · `1ee55c9` (R3) · `e1b9fbc` (review record) · `0a0d99f` (D0) · `4e861f4` (D1) · `b96b8ea` (D2–D3) · `07683d2` (E0–E2) · `b8813fd` (the flake the gate found) · `cce8aa5` (V: docs + host-path sanitising) · `90cc7cb` (intervention count from the store) · `8f574d9` (budgets/arrangement/spans in a result) |
| flake found by the gate, and fixed | `tests/test_context_summary_isolation.py::test_t10_one_run_with_two_sources_starts_at_most_one_call` failed once in the offline gate although the behaviour was correct: it asserted that exactly one of two concurrent preparations reports `used=True`, which holds only if the second reaches its admission before the first call is released. When it instead *joins* the in-flight call (the single-flight path), one external call is made and both views use its text. Reproduced deterministically (10 of 60 repetitions took the join branch); the test now asserts the invariant that holds in both branches, and a second test forces the refusal path without racing anything |
| recorded limits, not relaxed | `SqliteExecutionBackend.promote` still only accepts an *unproven* row (open or unknown), so evidence produced for a `deferred` receipt is refused: a deferred call needs the human decision the gateway asked for. The verification record states this rather than widening the promotion rule to make a test pass |
| the plan's target command (§14, plus this round's new files) | `pytest -q tests/test_runtime_partial_settlement.py tests/test_runtime_partial_recovery.py tests/test_runtime_recovery_compat.py tests/test_tools_ledger_recovery.py tests/test_runtime_resume.py tests/test_runtime_isolation.py tests/test_runtime_commit_boundaries.py tests/test_context_summary_isolation.py tests/test_events_and_versions.py tests/test_storage_sqlite.py tests/test_runtime_recovery_gaps.py tests/test_diagnostics_types.py tests/test_diagnostics_measurements.py tests/test_diagnostics_reader.py tests/test_evals_offline.py tests/core` → **534 passed** |
| two host-path leaks the snapshot exporter caught, and fixed | `docs/samples/evals/comparison.json` carried a verifier's raw pytest tail (the interpreter prefix and the evaluation's own workspace path), and the fixture's baseline command stored `sys.executable`, so every committed result file carried this machine's virtualenv. The verifier's evidence is now a bounded, path-free summary that still states *why* something failed, and the interpreter is the `PYTHON` placeholder resolved at run time and part of the fixture digest. `tests/test_evals_offline.py` asserts both, including on a real failing run's recorded evidence |
| still not executed in this round | remote CI (never ran here); Python 3.10/3.11 (no matching interpreter/wheelhouse on this machine); Linux and Windows; a **real model provider** (the whole eval suite runs offline, so it measures the harness and not a model); and a historical `2c8a324` checkout comparison of the eval cases (the read-only diagnostics layer these entry points use is itself part of this round, so the new runner cannot execute against the pre-round source — the pre-fix behaviour is recorded from the review's own probes on that tree instead) |

### The durable-input-orchestration round (F0–F4, Q0–Q5, 2026-10-16): what was executed

| Item | Value |
| --- | --- |
| suite, Python 3.12.13 (macOS arm64, this checkout; the package is not pip-installed here, so `PYTHONPATH=src` lets the child-process tests import it) | **1232 passed, 1 skipped** in 76.6s |
| the plan's §14 regression command | `pytest -q tests/test_runtime_recovery_gaps.py tests/test_diagnostics_types.py tests/test_diagnostics_measurements.py tests/test_diagnostics_reader.py tests/test_evals_offline.py tests/test_runtime_partial_settlement.py tests/test_runtime_partial_recovery.py tests/test_runtime_recovery_compat.py tests/test_tools_ledger_recovery.py tests/test_runtime_resume.py tests/test_runtime_isolation.py tests/test_runtime_commit_boundaries.py tests/test_context_summary_isolation.py tests/test_events_and_versions.py tests/test_storage_sqlite.py` → **248 passed** (the acceptance review's 248 preserved) |
| the plan's §14 core command | `pytest -q tests/core/test_core_agent.py` → **43 passed** |
| the Q0–Q5 task suite | `pytest -q tests/test_tasks_contract.py tests/test_tasks_inbox.py tests/test_tasks_input_flow.py tests/test_tasks_scheduler.py tests/test_tasks_budgets.py tests/test_tasks_children.py` → **121 passed** |
| the four F-line reproductions | RDE-D1 (pagination), RDE-E1 (identity/摘要), RDE-E2 (sample matching), RDE-E3 (bounded command output) are red-then-green tests in `tests/test_evals_offline.py` / the diagnostics suite, with the original PTR-R1/R2/R3 regressions kept |
| the four Q5 acceptance cases with real SQLite | C-01 spawn identity across the missing Gateway receipt (`test_a_spawn_is_registered_once_and_converges_after_a_missing_receipt`), C-02 completion notice survives and is applied once (`test_duplicate_delivery_admits_the_parent_input_once`, `test_applying_a_result_is_idempotent_and_reads_the_committed_fact`), C-03 parent cancel vs child completion (`test_a_parent_cancel_committed_first_refuses_the_spawn`, `test_a_spawn_committed_first_is_carried_into_the_cancellation`, `test_a_late_child_result_is_archived_and_never_revives_the_parent`), C-04 authority/depth/workspace/tenant (`test_a_prompt_that_claims_permission_grants_nothing`, `test_a_child_cannot_widen_its_parents_scope`, `test_depth_workspace_and_tenant_bounds_are_refused`) |
| concurrency 1, end to end (real worker + real harness) | `test_the_concurrency_one_join_pauses_the_parent_then_resumes_it`: the parent releases its slot on `waiting`, the child runs to completion on the same `LocalWorker`, the notice is delivered, the parent returns to `queued` and resumes to `completed`; `test_the_worker_barrier_holds_a_completing_parent_with_a_live_child` pins the terminal barrier |
| what is a real process here, and what is simulated | the SQLite stores, the harness, the worker, the tool gateway and the child run are real; the “crash between admit and deliver” and the “crash before the Gateway receipt” are **simulated by driving the two-record gap directly** (the notice is left pending, or the relation is read without a receipt), not with a killed process. A killed-process run of the whole tree is left to the Q6/V release verification |
| the plan's §14 commands | `python scripts/export_public_snapshot.py --refresh-manifest` → manifest refreshed (243 files); `python -m pytest -q tests` → **1253 passed, 1 skipped**; `python scripts/ci_check.py --offline --wheelhouse build-wheelhouse` → **all six steps ok** |
| release verification, re-run after the run-level barrier and the sample (final) | `python scripts/verify_release.py --offline --wheelhouse build-wheelhouse`: wheel **1229 passed / 25 skipped** in 66.5s, sdist **1229 passed / 25 skipped** in 66.5s; **all ten examples exit 0** from the installed artifacts, including the three task examples; the offline eval case and the read-only diagnostics report both run from the installed wheel; wheel 99 files, sdist 241 files. The artifact names are `yanxu_harness-0.1.0a2-py3-none-any.whl` and `.tar.gz`; their digests travel in that run's `SHA256SUMS`, not copied here (this file is itself in the sdist) |
| the Q6 offline scenarios | `tests/test_tasks_acceptance_matrix.py` (3 passed): seven §11.2 scenarios, each decided by an independent verifier re-reading the committed control records, plus the F2 digest rule and the four F-line test locations (`tests/test_acceptance_review_gaps.py::test_rde_*`) |
| the three new examples, independently | `tests/test_examples_tasks.py` (4 passed): each example is run as a real child process and its `step:`/`OK:` output asserted, and the cleanup check proves no temporary state is left |
| the review's seven defects, fixed with regressions | `tests/test_tasks_runner_recovery.py` (4 passed): a finished run whose task was not settled is settled on recovery; a new input is visible after 250 inputs of history; a follow-up is not read at the opening steering site; a parent settles after its child completes **using the real `DefaultHarness` for both**. Plus `tests/test_tasks_scheduler.py::test_the_namespace_cap_counts_tasks_not_harness_objects` (a real in-flight drive occupies a namespace slot) and `tests/test_tasks_children.py::test_a_retry_that_changes_the_authorization_is_refused` |
| the run-level terminal barrier | `DefaultHarness(finish_barrier=…)` runs **before** the run's terminal commit: a parent whose work is done while its child still runs is committed `suspended` on `{kind: child_result, child_task_id}` instead of finished. `resume` continues a no-batch `child_result` suspension from the child's committed notice, appending it as untrusted task data and re-running the same Runner. `tests/test_tasks_runner_recovery.py::test_a_parent_settles_after_its_child_completes_using_the_real_runner` asserts the run is `suspended` (not `completed`) while the child runs, then `completed` after the resume. The task-level `child_barrier` remains as a second line for the terminal-run recovery path |
| still not executed in this round | remote CI; Python 3.10/3.11 (no matching interpreter/wheelhouse here); Linux/Windows; and a real model provider (every eval and example is offline by design) |
| the release-blocking fixes (RF0–RF5, 2026-10-16) | `scripts/probe_orchestration_release_review.py` was **0 passed / 5 failed** at `42a4ee8` and is now **5 passed / 0 failed** (`DIO2-I1/R1/R2/B1/C1`). Fixes: pending inputs read by state (`poll_pending_inputs`), the terminal `require_no_pending_inputs` barrier, the shared child-result arrangement guard plus `read_child_result` readiness, `ExternalWaitRequested`/`ExternalResultResolved` with `Runner.resume_external` and continuous budget, and the in-transaction `SpawnSpec` comparison. With the RF-A补漏: two probes (release 5/5, RF acceptance 3/3) plus `tests/test_tasks_release_regressions.py` (18), `tests/test_tasks_release_recovery.py` (3, real killed-process windows) and `tests/test_tasks_rf_lifecycle.py` (4). Full suite **1290 passed / 1 skipped**; `ci_check.py --offline --wheelhouse build-wheelhouse` six steps ok; `verify_release.py` wheel/sdist each **1265 passed / 26 skipped**, all ten examples exit 0, wheel 99 files / sdist 250 files. See [the RF delivery report](durable-input-orchestration-release-fix-report.zh-CN.md) |

### The per-tool settlement round (T0–T6, 2026-10-16): what was executed

| Item | Value |
| --- | --- |
| suite, Python 3.12.13 (macOS arm64, this checkout, `.venv` with all extras) | **952 passed, 1 skipped** in 42.8s (916 before the round: +36 tests across `tests/test_runtime_partial_settlement.py`, `tests/test_runtime_partial_recovery.py`, `tests/test_tools_ledger_recovery.py`, `tests/test_runtime_recovery_compat.py`, `tests/test_examples_partial_recovery.py`) |
| `scripts/ci_check.py --offline --wheelhouse build-wheelhouse` | **all six steps ok**, package tests **952 passed / 1 skipped** (offline install, package tests, cold-import fence, build wheel+sdist and run the examples from the installed artifacts, markdown targets, provenance files) |
| the plan's target command | `pytest -q tests/core tests/test_runtime_resume.py tests/test_runtime_recovery.py tests/test_runtime_commit_boundaries.py tests/test_runtime_execution_snapshot.py tests/test_runtime_isolation.py tests/test_tools_gateway.py tests/test_tools_execution.py tests/test_storage_sqlite.py tests/test_context_durability.py` → **451 passed** (with the five new files included) |
| red first, green after | against the unfixed tree the same probe reports `committed batch partition: []` and "call A result in the store: False" while call B's handler is still blocked; `tests/test_runtime_partial_settlement.py` did not even import (`CallProgress` did not exist). After the change the partition reads `[('c-read','settled'), ('c-gate','unstarted')]` with A's result committed |
| what one observation commits (T3, real harness + SQLite) | `status=running`, `execution.phase=running_batch`, `execution.batch=[{call_id: c-read, progress: observed, outcome: settled, result: …}, {call_id: c-gate, progress: declared, result: null}]`, `pending_work.unobserved=[c-gate]`, `messages` still ending in the assistant turn — read from a **second connection** while B is blocked |
| crash windows exercised with real processes | `partial-batch-then-die` (A settles and is committed, B dies inside its handler with its intent open, C is never dispatched; the ledger holds one `succeeded` and one `running` row), `receipt-then-die` (the gateway settles the receipt and the process dies before the run records the observation), and `observed-then-die` (every call is observed and committed; the process dies on the settle commit, so the window is "results durable, the turn that carries them is not") |
| what recovery does with each call | A: result reused, handler not called again (trace `a1:A, a1:B, a3:C`); B (open): a reconciliation interaction, **nothing dispatched** while it is open; B (evidence): promoted in the ledger to `succeeded`/`failed` and then recorded in the run; C: admitted atomically and run exactly once |
| capability that is absent | a ledger without `RecoverableLedger` blocks with an explicit reason ("the ledger behind this tool cannot be queried without running the call") and dispatches nothing; the normal execution path is unchanged |
| compatibility | a version-1 execution snapshot reads conservatively; an unknown version is refused; an operations table written without the `model-action` column migrates in place and keeps its rows readable; a legacy declaration-less RUNNING snapshot keeps the old conservative orphan suspension; the turn budget is not refreshed by a recovery |
| phase commits | `5cd274f` (T0–T3 per-call settlement) · `efb4ae9` (T1 ledger read/admission) · `2f0608a` (T4 recovery) · `8b60eed` (T5 compatibility) · the delivery commit (T6 fault windows, example, docs) |
| deliberate behaviour changes recorded in this round | (1) the declaration partition is committed before a batch is dispatched (`tests/test_core_commit_port_crash.py`, `tests/core/test_core_execution_durable.py`); (2) recovering a RUNNING_BATCH orphan now records a batch and can be resumed again instead of refusing the record as unidentifiable (`tests/test_runtime_commit_boundaries.py` F04); (3) a reconciled failure carries its evidence text |
| defect found by an independent audit of this round, and fixed | the logical call identity was **not** wired into the real execution path: `ToolGateway.invoke` built its `ToolIntent` without `model_action_id`, and `ToolInvocation.operation_key()` derived `namespace:session:run:call_id`, so two turns of one run that reused a tool-call id mapped to one operation and the second turn silently read the first one's receipt (and, with different arguments, died in `record_batch` on a status-less result). Fixed by putting the model action into the derived operation id and into the intent, and by carrying it through the recorded batch so a resume re-derives the same id. The audit's own reproduction is now a test: `tests/test_runtime_partial_settlement.py::test_two_turns_that_reuse_a_tool_call_id_are_two_calls` and `tests/test_tools_ledger_recovery.py::test_two_model_actions_reusing_a_call_id_get_their_own_receipts`. The audit also noted that the earlier "identity" test only exercised `admit()` directly and `logical_ref()` (which nothing calls); that is recorded here rather than quietly replaced |
| still not executed in this round | remote CI (never ran), Python 3.10/3.11 (no matching interpreter/wheelhouse here), Linux/Windows, a real model provider, and `scripts/verify_release.py` — this round *does* change persisted formats (`EXECUTION_STATE_SCHEMA_VERSION` 1 → 2, a new operations column), so the release verification should be re-run before publishing an artifact |

### The durable-commit round (2026-10-15): what was executed

| Item | Value |
| --- | --- |
| suite, Python 3.12.13 (macOS arm64, this checkout, `.venv` with all extras) | **793 passed, 1 skipped** in 32.4s (773 before this round, so +20 commit-boundary tests) |
| `scripts/ci_check.py --offline --wheelhouse build-wheelhouse` | **all six steps ok** (offline install, package tests, cold-import fence, build wheel+sdist and run the examples outside the source tree, markdown targets, provenance files) |
| the plan's target commands | `pytest -q tests/test_runtime_commit_boundaries.py` → **20 passed**; `pytest -q tests/test_runtime_execution_snapshot.py tests/test_runtime_resume.py tests/test_runtime_recovery.py tests/test_runtime_isolation.py` → **59 passed** |
| red first, green after | F01/F02 ran against the unfixed tree before any production change: F01 read `stored_execution = None` from the run store (the snapshot existed only in the child's memory), F02 raised nothing because the dispatch boundary was never committed at all. The same two tests pass after the wiring change; the other 18 were then added on the fixed tree. |
| what the fixed path persists before a tool dispatch (F01, real child) | `status=running`, `execution.phase=running_batch`, `execution.pending_work.declared=[call-1]`, `messages=[system, user, assistant(toolCall call-1)]`, `turns_used=1`, `batch=null`; the operations ledger holds one unsettled intent, and the effect file proves the handler ran |
| what a failed boundary commit does (F02) | `StorageConflict` propagates with its own `code`; handler calls 0, no effect file, no ledger row, no second model request; the record stays at `requesting_model` and declares no call |
| which calls may reuse a result (F05/F07) | a call with a gateway receipt is reused from its recorded result and never re-dispatched (one ledger row, handler count unchanged). A call the snapshot only *declared* while the batch outcome is unknown is never described as replayable: that answer needs the ledger. |
| whether a normal or resumed completion saves messages once | yes: one system message, one prompt, one result per `tool_call_id`, and results in declaration order — asserted on the store **and** on the next real provider request |
| the pause is self-consistent before the driver finishes (F06) | the status, snapshot, batch partition, interaction, transcript and events are written in one transaction, so a child killed in the pause fanout already leaves a state a second process resumes correctly (writes 0 before the decision, 1 after) |
| still not executed in this round | remote CI, Python 3.10/3.11 (no matching interpreter/wheelhouse here), Linux/Windows, a real model provider, and `scripts/verify_release.py` (no public type, persisted format or release claim changed: `RunRecord.schema_version` stays 1 and no new public API was added — only the missing wiring). |

### The state-machine round (S0–S6): what was executed

| Item | Value |
| --- | --- |
| suite, Python 3.12.13 (macOS arm64, this checkout, `.venv` with all extras) | **773 passed, 1 skipped** in 28.8s |
| suite, Python 3.11.15 (macOS arm64, throwaway venv outside the tree, base + pytest only) | **763 passed, 11 skipped** in 27.4s |
| the 11 skips on 3.11 | all `tests/test_skills_local.py` "needs the optional 'yaml' extra": the offline wheelhouse here carries a `cp312` PyYAML wheel, so the extra cannot be installed for a 3.11 interpreter without network. Recorded as a wheelhouse limitation, not as a passing row. |
| Python 3.10 | **not executed in this round**: no 3.10 interpreter is installed on this machine any more. The static floor gates still run (`tests/test_python_floor.py`: `ast.parse(feature_version=(3, 10))` plus a scan for 3.11+/3.12+/3.13+ APIs), and the per-interpreter 3.10 run recorded below belongs to the *previous* round of the same version — it did not include S0–S6. |
| `python -m pytest -q tests` (the local gate) | 773 passed, 1 skipped |
| `scripts/ci_check.py --offline --wheelhouse build-wheelhouse` | **all six steps ok** (offline install, package tests, cold-import fence, build wheel+sdist and run the examples outside the source tree, markdown targets, provenance files) |
| `scripts/verify_release.py --offline --wheelhouse build-wheelhouse --out build/release` | wheel **749 passed / 25 skipped**, sdist **749 passed / 25 skipped**; **all five examples exit 0** from the installed artifacts (including the end-to-end child-process chain); wheel 66 files, sdist 144 files |
| artifacts (this round) | built from `0793ed5` with a clean tree: `yanxu_harness-0.1.0a2-py3-none-any.whl` (66 files) and `yanxu_harness-0.1.0a2.tar.gz` (144 files). Their digests are **not** copied into this file on purpose (see below) — they travel in `build/release/SHA256SUMS`, which that run wrote. |
| report | `build/release/verification-report.md` + `SHA256SUMS`: the commit the artifacts were built from, whether the tree was clean at that moment, the per-file digests, and what was out of scope |
| phase commits | `e3599cf` (S0 characterization) · `2839ecf` (S1 outcomes) · `6a68b06` (S2 transitions) · `1e90fb4` (S3 single runner) · `ef7bf67` (S4 durable boundaries) · `1b98b18` (S5 cancellation/isolation) · `dee80ef` (S6 docs) · `ec3ecdf` (budget across a resume) · `08bb307` (acceptance matrix) · `78bf84e` (plan banner) · `d80620e` (the audit's tool-set regression and its two secondary notes) · `0793ed5` (before/after probe) |
| still not executed | remote CI (never ran: the first run was blocked externally), a real model provider (all provider tests use a loopback server), Linux and Windows (the CI matrix names them; no run has happened) |

### The alpha round (unchanged, for the same version)

| Item | Value |
| --- | --- |
| suite, Python 3.10.14 / 3.11.15 / 3.12.13 (macOS arm64, all extras) | 655 passed, 1 skipped on each; all five examples exit 0; `scripts/ci_check.py --offline` all six steps ok |
| release verification | wheel 633 passed / 23 skipped; sdist 633 passed / 23 skipped, on 3.10.14 and on 3.12.13 |
| artifacts | same two artifact names; digests were recorded in the `SHA256SUMS` of that run, and are superseded by the block above |
| phase commits | `9b16841` (standalone checks) · `6d38b47`, `8c4b142` (bridges) · `1be9e51` (harness lifecycle) · `23121ec` (durable resume) · `21db5d7` (fencing, cancellation, isolation) · `7e9388c` (end-to-end example) · `a2c352f` (adversarial windows) · `bfb2aba` (docs) · `6bd5772` (alpha prep) |

Digests stay out of this file by the same rule the alpha round used: this document is
itself part of the sdist, so copying an artifact's digest into it changes the digest of
the artifact it describes. The run's own `SHA256SUMS`, written next to the artifacts and
naming the commit, is the copy that can be checked.

The generated report speaks only for the run that produced it: it names the
interpreter and platform it ran on and states explicitly that any other Python
version or platform is outside its scope, pointing here for the per-interpreter
record. A report that claimed more than the run observed — for example "Python 3.10
was not executed because no interpreter is installed", which was hardcoded in the
first version of this generator and false on the machine that produced it — is a
defect, and `tests/test_build_scripts.py` now fails such a claim.

The extra skips under release verification are the checkout-only gates: packaging
metadata, the build scripts and the documents are not part of an installed artifact,
and those tests say so with a reason instead of passing silently.

Python 3.10 is in the alpha-round table on purpose: the declared minimum *was* executed
then, not inferred. This round could not repeat it (no 3.10 interpreter here), and says
so instead of quietly carrying the old number forward as if it still described the
current suite. The `yaml`-extra skips on the 3.11 run are the same kind of statement: a
wheelhouse built for one interpreter is not a 3.11 wheelhouse.

## Reproducing the evidence

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev,yaml,pydantic]'
python -m pytest -q tests                     # the suite, including the process tests
python examples/05_durable_approved_edit.py   # the end-to-end chain, in child processes
python scripts/ci_check.py --prepare-wheelhouse build-wheelhouse
python scripts/ci_check.py --offline --wheelhouse build-wheelhouse
python scripts/verify_release.py --offline --wheelhouse build-wheelhouse --keep
```

## 0.7.0a1 — multi-agent message and view foundation

Focused verification mapped to the new `0.7.0a1` primitives:

| Surface | Tests |
| --- | --- |
| Causal event envelope v2, v1 backward read, `EventVisibility`, `assert_public_event`, `EventEnvelope` | `tests/test_events_and_versions.py` |
| Compartments, `BlackboardStore` (memory + SQLite CAS/read-only/version refusal), `PrivateScratchpad`, `ActorViewProjector`, `assert_no_scope_leak` | `tests/test_context_compartments.py` |
| `GroupRecord`, `ActorSpec`, `TaskStatus.WAITING_MESSAGE` / `PAUSED`, `PeerMessagingStore` (memory + SQLite), idempotency, visibility, `LocalWorker` wake-up, schema refusal | `tests/test_tasks_peer_mailbox.py` |
| Task transition table including `waiting_message` and `paused` | `tests/test_tasks_contract.py` |
| Curated public surface, snapshot whitelist, import fence, extension version compatibility | `tests/test_public_api.py`, `tests/test_public_snapshot_whitelist.py`, `tests/test_import_fence.py`, `tests/extensions/test_e3_compat.py` |

## 0.7.0a2 — multi-agent hardening (P0–P2)

| Fix | Tests |
| --- | --- |
| P0-1 cross-namespace `task_id` refusal in `register_actor` / `post_peer_message` | `tests/test_tasks_peer_mailbox.py` |
| P0-2 claim release on parking (`WAITING` / `WAITING_MESSAGE` / `PAUSED`) with monotonic fencing preserved | `tests/test_tasks_peer_mailbox.py` |
| P0-3 `Event` v2 causal metadata persisted in `StoredEvent`, `InMemoryPersistence`, `SqlitePersistence` (legacy 5-column read-only safe) and `MemoryControlStore` | `tests/test_events_and_versions.py` |
| P1-4 composition-based `SqliteBlackboardStore.attach(control)` + atomic `put_and_post_peer_message` (rollback + unattached refusal) | `tests/test_context_compartments.py` |
| P1-5 `CompartmentVisibilityPolicy` rename (with `VisibilityPolicy` compatibility alias) distinct from `tools.VisibilityPolicy` | `tests/test_context_compartments.py`, `tests/test_public_api.py` |
| P1-6 `assert_no_scope_leak` scans `to_record()` / `as_dict()` objects (`PeerMessage`, `EventEnvelope`, etc.) with cycle guard | `tests/test_context_compartments.py` |
| P1-7 strict sender registration & `COORDINATOR_ONLY` recipient validation in `peer_store.py` | `tests/test_tasks_peer_mailbox.py` |
| P1-8 strict `_require_version` in `tasks/types.py` (refuses `None`, `bool`, non-int) | `tests/test_tasks_contract.py` |
| P2-12 `ActorViewProjector` refuses dropping system/instructions fragments unless `allow_drop_instructions=True`; example regression test | `tests/test_context_compartments.py`, `tests/test_examples_peer_mailbox.py` |

## 0.8.0a1 — dynamic groups, ACTOR budgets, multi-depth trees and multi-agent evals

| Area | Tests |
| --- | --- |
| `ActorProfile`, `TurnCircuitBreaker`, `RoundRobin`, `Router`, `FanoutGather` (stale-round rejection), `Handoff` | `tests/test_groups_topologies.py` |
| `GroupStore` (memory + attached SQLite), `GroupDriver`, `GroupController` (`pause/resume/inject/rewind`), unattached/version refusal | `tests/test_groups_store_and_driver.py` |
| `BudgetOwnerKind.ACTOR` & multi-depth (`max_depth=3`) cycle, tool/budget ceiling, deadline tightening, recursive cancellation | `tests/test_groups_store_and_driver.py`, `tests/test_tasks_children.py`, `tests/test_tasks_budgets.py` |
| Multi-agent offline eval probes (leak rate, handoff integrity, deadlock/ping-pong, replay) | `tests/test_evals_multi_agent.py` |
| Offline end-to-end example | `tests/test_examples_groups.py` |

