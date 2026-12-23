<h1 align="center">Yanxu Harness</h1>
<p align="center"><strong>An embeddable Python agent runtime with durable execution, tool approvals, and recovery backed by operation evidence</strong></p>
<p align="center">Keep the agent loop inside your own application while you keep control of permissions, data, and business operations. Yanxu tracks execution progress, settles tool calls one by one, and keeps the full transcript separate from the context sent to the model.</p>
<p align="center"><sub>An embeddable Python agent runtime · 可嵌入 Python 应用的 Agent 执行框架</sub></p>

<p align="center">English | <a href="README.zh-CN.md">简体中文</a></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-17556b?style=flat-square" alt="MIT" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Source-0.8.0a1%20%28alpha%29-7C3AED?style=flat-square" alt="Source 0.8.0a1 alpha" />
  <img src="https://img.shields.io/badge/Runtime-zero%20third--party%20dependencies-0EA5E9?style=flat-square" alt="Zero runtime dependencies" />
  <a href="https://pypi.org/project/yanxu-harness/"><img src="https://img.shields.io/badge/PyPI-0.6.0a1-003B57?style=flat-square&logo=pypi&logoColor=white" alt="PyPI 0.6.0a1" /></a>
  <img src="https://img.shields.io/badge/Storage-SQLite%20reference-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite reference stores" />
  <img src="https://img.shields.io/badge/Telemetry-none-17556b?style=flat-square" alt="No telemetry" />
</p>

<p align="center">
  <a href="#quickstart"><strong>Quickstart</strong></a> ·
  <a href="#status">Status</a> ·
  <a href="#what-it-can-do">What it can do</a> ·
  <a href="#the-host-stays-in-control">The host stays in control</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#feature-preview">Feature preview</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#contributing">Contributing</a> ·
  <a href="https://github.com/SZWzz/yanxu-harness">GitHub</a>
</p>

---

Yanxu Harness is built for Python applications that run agents which do real work. A model can plan, call a tool, or ask for approval, and the process can crash, suspend, or be cancelled between those steps. The harness makes those execution boundaries explicit so a new process can tell what actually happened, reuse proved results, and refuse to guess about anything it cannot prove.

**The base install is standard-library only, Python 3.10+, MIT licensed.** Optional adapters (MCP, YAML, Pydantic) live in explicit extras and never load on a base import. The source-tree candidate is `0.8.0a1`; the latest published PyPI release is `0.6.0a1`.

[Status](#status) · [What it can do](#what-it-can-do) · [The host stays in control](#the-host-stays-in-control) · [How it works](#how-it-works) · [Quickstart](#quickstart) · [Feature preview](#feature-preview) · [Documentation](#documentation) · [Contributing](#contributing)

## Status

The current source-tree version is **`0.8.0a1`** (dynamic multi-agent groups and evals, in development, not yet on PyPI). The latest published release is **`0.6.0a1`** on [PyPI](https://pypi.org/project/yanxu-harness/0.6.0a1/); its [release record](docs/release-0.6.0a1.zh-CN.md) retains the artifacts, hashes and verification results. APIs and persisted formats may change between alphas; unknown versions and older states that lack evidence needed for safe recovery are refused rather than guessed at. See the [public contract](docs/contract.md) and [verification record](docs/verification.md).

Recent progress:

- **Dynamic multi-agent groups** (`0.8.0a1`, 2026-12-22): pure, deterministic coordination topologies (round-robin, router, fan-out/gather, handoff with a durable receipt); `ActorProfile` with per-actor tool/budget ceilings that never widen the host deployment; `TurnCircuitBreaker`; a composition-based `GroupStore` (`MemoryGroupStore` / `SqliteGroupStore.attach(control)`); `GroupDriver`; and `GroupController` interventions (`pause_actor`, `resume_actor`, `inject_moderator_message`, `rewind_to_turn`). Multi-depth child trees gain ancestor-cycle detection, monotonic tool/budget/deadline checks and recursive cancellation. Offline multi-agent eval probes cover scope leaks, handoff context integrity, deadlock/ping-pong and deterministic replay.
- **Multi-agent message and view foundation** (`0.7.0a2`, 2026-12-22): causal Event schema v2 persisted and replayed across SQLite; cross-namespace isolation for actor registration and peer wake-ups; parked tasks release their claim immediately without waiting for the old TTL; blackboard write plus peer wake commit in one SQLite transaction; `CompartmentVisibilityPolicy`; recursive scope-leak scanning.
- **Session goals** (`0.6.0a1`, 2026-12-14, published): one durable objective per session with bounded rounds driven by the existing `Harness.start` — no second model loop, no background daemon, no second operation ledger.
- **Earlier releases**: `0.5.0a1` added governed Plans/DAGs, execution bindings, typed shared budgets and Step context; `0.4.0a1` added extension packs; `0.3.0a1` added the optional MCP client. The full history is in [CHANGELOG.md](CHANGELOG.md).

## What it can do

| What you want to do | How the harness helps | Learn more |
| --- | --- | --- |
| Run an agent loop | A neutral core: one model loop, message types, streaming events, cancellation and queue semantics | [Public contract](docs/contract.md) |
| Call tools safely | Tool definition → registry → deployment visibility → policy/approval → `ToolGateway` → a single operation ledger; unknown outcomes stay blocked | [Recovery semantics](docs/recovery.md) · [Approved data edit](examples/02_approved_data_edit.py) |
| Pause for human approval and resume | Preview and approvals bound to arguments, target version, policy and expiry; the pause survives process exit and only the unfinished call runs on resume | [Durable approved edit](examples/05_durable_approved_edit.py) · [Recovery semantics](docs/recovery.md) |
| Recover after a crash | A pure state reducer and one Runner; versioned snapshots committed before model/tool dispatch; per-call settlement, receipt reuse and reconciliation barriers | [Partial-batch recovery](examples/07_partial_batch_recovery.py) · [Cross-process recovery](examples/03_cross_process_recovery.py) |
| Keep model context under control | Full transcript and request view are separate; dependency-aware history selection, request budgets, output references, optional bounded summaries and compartments | [Adapter guide](docs/adapters.md) · [Managed-context edit](examples/06_managed_context_edit.py) |
| Connect your model | Provider-neutral streaming protocol, OpenAI-compatible transport, cancellation, host-supplied credentials; adapt any other model behind the provider port | [Adapter guide](docs/adapters.md) · [Real-model edit example](examples/optional/real_model_edit.py) |
| Route to skills and decisions | On-demand skill metadata, body and resources; optional rule or model routers for choosing among declared tools/skills | [Skills and decisions example](examples/04_nonfiction_tools_skills_decisions.py) · [Adapter guide](docs/adapters.md) |
| Run durable tasks and child work | Persistent inboxes and inputs, bounded local scheduling, deadlines, shared typed budgets, recoverable parent/child tasks and multi-depth trees | [Task contract](docs/tasks-contract.zh-CN.md) · [Parent/child recovery](examples/10_parent_child_recovery.py) |
| Approve Plans and DAGs | Revision-bound approvals, atomic Step/Task admission, evidence-based acceptance, execution bindings, cancellation and replan recovery | [Plan contract](docs/plans-contract.zh-CN.md) · [Integration guide](docs/plans-integration.zh-CN.md) · [Plan/DAG example](examples/15_plan_dag.py) |
| Track budgets and Step context | Typed reservations across Plan, Task, child-grant and Actor scopes; real dispatch accounting; bounded, versioned Step materials with provenance rechecks | [Budget reservation](docs/budget-reservation-contract.zh-CN.md) · [Dispatch budget](docs/budget-dispatch-contract.zh-CN.md) |
| Advance a session objective | One durable goal per session, a bounded round driver reusing `Harness.start`, reference control tools and policy; no daemon and no second loop | [Goal contract](docs/goals-contract.zh-CN.md) · [Goal rounds example](examples/21_goal_rounds.py) |
| Coordinate multiple agents | Peer mailbox with transactional wake-ups, compartments, shared blackboard, private scratchpad and view projection; dynamic groups, handoff receipts, turn breaker and moderator interventions | [Peer mailbox and compartments](examples/22_peer_mailbox_compartments.py) · [Group topologies](examples/23_group_topologies.py) · [Multi-agent roadmap](docs/multi-agent-roadmap.zh-CN.md) |
| Assemble extensions | Explicitly bound packs of tools, skills and optional MCP tools assembled atomically into one frozen deployment, with revocation and recovery drift refusal | [Extensions guide](docs/extensions.zh-CN.md) · [Extension example](examples/13_extension_tools_skills.py) |
| Call MCP tools | Optional stdio and Streamable HTTP MCP Tools clients that run through the same gateway and operation ledger | [MCP client guide](docs/mcp-client.zh-CN.md) · [MCP stdio example](examples/11_mcp_stdio.py) |
| Inspect and evaluate | Read-only JSON/Markdown run, task, plan, budget and timeline diagnostics; offline task evaluation with frozen cases, independent verifiers, fault injection and replay comparison | [Diagnostic sample](docs/samples/partial-recovery-report.md) · [Evaluation samples](docs/samples/evals/README.md) |

## The host stays in control

> The harness owns mechanism. Your application owns authority, business data and side effects.

- **Authority comes from the host.** `RunContext.principal` must be established by trusted host ingress. A model reply, a skill body, a tool argument or a plan document cannot grant a permission or create an approval.
- **A write needs its approval.** Approvals bind namespace, call, argument hash, target version, tool contract, policy version and expiry. If any of those drift — for example the target note changed — the approval no longer applies and the write is refused instead of overwriting newer data.
- **Unknown is never success.** The operation ledger records the intent before a handler runs. If a crash or connection loss leaves the outcome unproven, the call is `unknown`: it is not retried automatically, not reported as succeeded, and waits for business evidence from the host's reconciler.
- **No silent model edits.** Tools, skills, context preparation, budgets, persistence and policy are injected by the host through explicit interfaces. The base package makes no implicit network calls; a real request goes out only through a provider or MCP client you configure and supply credentials for.
- **Drift refuses resume.** Recovery compares the stored configuration baseline (instructions, tools, policy, extension deployment binding). A changed fingerprint refuses further model or tool dispatch this run.
- **Read-only means read-only.** Diagnostics open the stores read-only, never create a missing database, and never resume, cancel or run a tool.

## How it works

One loop, one Runner, one operation ledger; your application supplies the rest:

```mermaid
flowchart LR
    subgraph Host[Your Python application]
        H[Host policy and tools]
        R[DefaultHarness]
    end

    subgraph Engine[yanxu_harness]
        RED[Pure reducer]
        RUN[Single Runner]
        GW[ToolGateway]
        CTX[Context preparation]
        DIAG[Read-only diagnostics]
        TASK[Tasks / Plans / Goals / Groups]
    end

    subgraph Stores[Versioned stores]
        RUNS[(Run state and transcript)]
        OPS[(Operation ledger)]
        APPROVALS[(Approval store)]
        CTRL[(Task / Plan / Goal / Group control)]
    end

    P[Model provider] --> R
    H --> R
    R --> RED
    RED --> RUN
    RUN -->|commit progress first| RUNS
    RUN --> CTX
    RUN --> P
    RUN --> GW
    GW -->|intent then receipt| OPS
    GW --> APPROVALS
    GW -->|policy-checked handler| H
    TASK --> CTRL
    DIAG -->|read only| RUNS
    DIAG --> OPS
```

- **Core**: a pure state reducer (`state + event → transition`) and one `Runner` that performs the next action. `DefaultHarness` commits progress before dispatching external work.
- **Tools**: layers for definition, deployment visibility, declaration/discovery, and authorization/approval/execution. Only `ToolGateway` invokes a handler; the operation ledger records intent before the effect and the receipt after it.
- **Context**: the archive/transcript, the model's request view and operation receipts have distinct roles. A saved conversation or a model's claim of completion cannot substitute for operation evidence.
- **Orchestration**: Tasks, Plans, Goals and Groups are optional layers over the same Run, Gateway and stores. They add no second model loop, scheduler or side-effect ledger.
- **Stores**: ports are public; reference implementations are in memory and SQLite (`sqlite3`, standard library). Persisted formats carry independent schema versions; read-only paths never migrate or create a store.
- **Evidence**: scripted-provider tests and offline examples prove harness behavior (settlement, recovery barriers, approvals, drift refusal). They do not establish real-model task quality; see [SUPPORT.md](SUPPORT.md) for what is declared and what was executed.

## Quickstart

### Requirements

| Item | Requirement |
| --- | --- |
| Python | 3.10+ (declared floor; CI covers 3.10–3.12; development uses 3.12) |
| Runtime dependencies | None in the base package (standard library only) |
| Persistence | Optional: SQLite reference stores via bundled `sqlite3`, or inject your own `Persistence` / `ToolExecutionBackend` / `ApprovalStore` ports |
| Model | Optional for offline examples; a real run requires a provider you configure (OpenAI-compatible transport included) |

### Install from PyPI

```bash
python -m pip install 'yanxu-harness==0.6.0a1'
```

`0.6.0a1` is the latest published alpha pre-release; specify the version or use `--pre`. Install optional adapters only when you use them:

```bash
python -m pip install 'yanxu-harness[yaml,pydantic,mcp]==0.6.0a1'
```

### Install from source

```bash
git clone https://github.com/SZWzz/yanxu-harness.git
cd yanxu-harness
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

On Windows PowerShell activate with `.venv\Scripts\Activate.ps1`. Add `yaml,pydantic` for local `SKILL.md` front-matter parsing and Pydantic tool-argument models, and `mcp` for the optional MCP client adapter. For the `0.8.0a1` source-tree candidate (dynamic multi-agent groups, budgets and evals) install the checkout itself; it is not on PyPI yet.

### See recovery work — no API key needed

```bash
python examples/01_basic_dialogue.py
python examples/07_partial_batch_recovery.py
```

The recovery example starts a real child process: tool A settles and is committed, the process dies inside tool B, and tool C never starts. A fresh harness reads the saved state and operation ledger, pauses because B is unproven, and finishes C only after a host reconciler supplies business evidence for B.

Output, abridged:

```text
step: crash
  A settled and was committed; B is open; C never ran
step: recover-barrier
  resumed, then stopped: B is unproven, so A was not re-run and C was not started
step: evidence
step: finish
  A replayed, B proven by evidence, C run exactly once; the model saw all three
OK: a partially settled batch was recovered call by call
```

Model replies and the reconciler's sample evidence are scripted. The harness, tools, SQLite stores, child-process exit and recovery are real implementations; this demonstrates execution behavior, not model quality. In an application the reconciler must obtain evidence from the business system. Temporary state is removed when the example finishes.

### Optional capabilities

- **MCP client adapter** — MCP Tools over stdio and Streamable HTTP live in the `mcp` extra and are never imported by a base install. It pins protocol revisions `2025-11-25` and `2026-07-28` and SDK `mcp==2.3.0`; MCP tools run through the existing `ToolDefinition` → `core_tool` → `ToolGateway` → single operation ledger, and one admission sends at most one remote `tools/call`. See the [MCP client guide](docs/mcp-client.zh-CN.md) (Chinese), the [SDK baseline ADR](docs/mcp-client-sdk-baseline.zh-CN.md) and the [delivery report](docs/mcp-client-delivery-report.zh-CN.md).
- **Extension packs** — the host can assemble an explicitly bound pack of tools, skills and optional MCP tools without adding a second loop, gateway or ledger. Manifests are bounded data, not authority: they cannot name a Python path, grant a tool or contain a credential; factories and bindings are trusted host code. Assembly validates every contribution, publishes one frozen registry/skill view atomically and rolls back a failed batch; revocation or version/binding drift refuses further work. See the [extension guide](docs/extensions.zh-CN.md) (Chinese) and the [E0–E3 delivery report](docs/extensions-delivery-report.zh-CN.md).
- **Session goals** — a host can bind one durable objective to a session and advance it in bounded rounds through `GoalService` and `GoalDriver`; each round is one existing `Harness.start` call. See the [goal contract](docs/goals-contract.zh-CN.md) (Chinese) and the offline [two-round example](examples/21_goal_rounds.py).
- **Multi-agent groups** (`0.8.0a1`, source candidate) — `yanxu_harness.groups` adds deterministic topologies, per-actor profiles and budgets, a turn circuit breaker, a composition-based group store, a driver and moderator interventions over the existing task control store. See the [roadmap](docs/multi-agent-roadmap.zh-CN.md) and the [offline group example](examples/23_group_topologies.py).

### Install a local release wheel

If you have a verified local artifact bundle, install its wheel and check the version:

```bash
python -m pip install /path/to/yanxu_harness-0.6.0a1-py3-none-any.whl
python -c "import yanxu_harness; print(yanxu_harness.__version__)"
```

The bundle includes `SHA256SUMS` and verification reports. The base wheel needs no third-party runtime dependencies; optional adapters need their corresponding extras.

### Connect your model

Set `YANXU_BASE_URL` to your OpenAI-compatible endpoint's base URL, `YANXU_MODEL` to its model name, and `YANXU_API_KEY` to your credential in your application's environment. This example makes a real network request:

```python
import asyncio
import os
import uuid

from yanxu_harness.providers import (
    CoreStreamBridge,
    OpenAICompatibleProvider,
    ProviderConfig,
    SecretReference,
)
from yanxu_harness.runtime import (
    DefaultHarness,
    Principal,
    RunContext,
    RunIdentity,
    RunRequest,
)
from yanxu_harness.storage import SqlitePersistence


async def main():
    provider = OpenAICompatibleProvider(
        ProviderConfig(
            model=os.environ["YANXU_MODEL"],
            base_url=os.environ["YANXU_BASE_URL"],
            api_key=SecretReference("model-key"),
        ),
        secrets={"model-key": os.environ["YANXU_API_KEY"]},
    )
    store = SqlitePersistence("runs.db")
    try:
        harness = DefaultHarness(
            stream_fn=CoreStreamBridge(provider),
            persistence=store,
            system_prompt="Be concise and explain the basis for your answer.",
            max_runtime_seconds=60,
        )
        context = RunContext(
            identity=RunIdentity(
                namespace="demo", session_id="s1",
                run_id=uuid.uuid4().hex, attempt_id="a1",
            ),
            principal=Principal(subject="local-user"),
        )
        outcome = await harness.start(
            RunRequest(prompt="What makes an agent recoverable?", max_turns=3),
            context,
        )
        print(outcome.status.value, outcome.stop_code)
        print(outcome.final_text)
    finally:
        store.close()


asyncio.run(main())
```

This minimal run has no tools. Add tools through `ToolDefinition` → `ToolRegistry` → `core_tool` → `ToolGateway`; the [approved-edit example](examples/05_durable_approved_edit.py) shows the complete wiring. The [real-model edit example](examples/optional/real_model_edit.py) uses the same deployment with a configured endpoint and reads its key from an environment variable you name.

## Feature preview

Yanxu Harness is a Python library, not a GUI: its "screens" are deterministic offline examples you can run from a fresh checkout. The outputs below are abridged from actual runs on the recorded environment (macOS arm64, Python 3.12) and may differ slightly in ids or timings.

**Recovery without an API key** — `python examples/07_partial_batch_recovery.py`

```text
step: crash
  A settled and was committed; B is open; C never ran
step: recover-barrier
  resumed, then stopped: B is unproven, so A was not re-run and C was not started
step: evidence
step: finish
  A replayed, B proven by evidence, C run exactly once; the model saw all three
OK: a partially settled batch was recovered call by call
```

**Approval survives process exit** — `python examples/05_durable_approved_edit.py`

```text
1. start   → suspended (run edit-1, attempt a1)
   preview  → version 1: '你好，世界。' → '你好，持久的世界。'
2. status  → suspended (attempt a1) — read by another process
3. approve → approved by local-operator
4. resume  → completed (attempt a2)
...
7. resume  → suspended (the approval no longer applies)
   reason   → target version changed after approval
8. resume  → completed (the write was refused, the newer text stands)
9. cas     → refused: notes/welcome.md: version 1 is no longer current (it is 2); the edit was not applied
10. receipts → {'succeeded': 1, 'rejected': 1}, unsettled: 0
```

**A goal advanced in two bounded rounds** — `python examples/21_goal_rounds.py`

```text
{"stage": "created", "goal_id": "example-goal", "status": "active"}
{"stage": "driven", "stop": "goal_completed", "status": "completed", "rounds_started": 2, "model_calls": 3, "rounds": ["completed", "completed"]}
OK: two bounded rounds completed one goal through the real gateway
```

**Multi-agent handoff, breaker and probes** — `python examples/23_group_topologies.py`

```json
{
  "actor_budget_owner": "demo-group:reviewer",
  "handoff_to": "reviewer",
  "woken_task_ids": [
    "t-reviewer"
  ],
  "worker_outcome": "settled:completed",
  "rewind_external_effects_not_reverted": true,
  "handoff_integrity_intact": true,
  "leak_rate": 0.0,
  "deadlocks": 0,
  "replay_matched": true
}
```

The model in these examples is a deterministic scripted provider; the harness, Runner, Gateway, SQLite stores and (where noted) real child processes are real. See [Examples and documentation](#examples-and-documentation) for the full list of offline demos, including MCP, extension packs, Plans, budgets and Step context.

## Data and privacy

- **No telemetry.** The repository has no telemetry, analytics, Sentry, PostHog or Mixpanel reporting. Data leaves the machine only when you configure and call an external model provider (for example the OpenAI-compatible transport), or an MCP server you supply and authorize.
- **The base package is standard library only.** Optional adapters (`yaml`, `pydantic`, `mcp`) are separate extras and import lazily; a base install neither imports nor depends on them.
- **Credentials stay out of state.** Provider credentials are injected by the host as `SecretReference` values. Public payload guards reject secrets and raw private provider frames at the boundary, so they do not reach events, the SQLite run/operation/approval stores, backups or tool environments.
- **Host-owned stores.** The reference SQLite stores are local files you choose the location of; a host can replace any of them by implementing the public ports. Diagnostics open them read-only and never migrate or create a store.
- **Namespaces isolate records.** Runs, tasks, approvals and operations are scoped by a host-assigned `namespace`; cross-namespace actor registration and peer wake-ups are refused.
- **No silent outbound traffic.** The harness itself opens no sockets; only the transports you explicitly configure (OpenAI-compatible HTTP, MCP stdio/HTTP, or your provider) make requests. The offline examples make no external network calls: the MCP ones use a loopback or stdio test server and require the `mcp` extra, and the real-model example runs only when you invoke it with an endpoint and key.

## Documentation

The full documentation index is [docs/README.md](docs/README.md). Most integration contracts (public API, adapters, recovery, verification) are in English; detailed architecture and optional-feature guides are currently in Chinese.

### User guide

| What you want to know | Start here |
| --- | --- |
| Public API, lifecycle and guarantees | [Public contract](docs/contract.md) |
| Wiring ports and writing your own adapters | [Adapter guide](docs/adapters.md) |
| Crash, approval, cancellation and unknown-outcome semantics | [Recovery semantics](docs/recovery.md) |
| Crash/reconciliation evidence | [Run report sample](docs/samples/partial-recovery-report.md) · [Task report sample](docs/samples/task-diagnostics.md) |
| Offline evaluation and result comparison | [Evaluation samples](docs/samples/evals/README.md) |
| Session goals (Chinese) | [Goal contract](docs/goals-contract.zh-CN.md) |
| MCP client (Chinese) | [MCP client guide](docs/mcp-client.zh-CN.md) |
| Extension packs (Chinese) | [Extension guide](docs/extensions.zh-CN.md) · [ADR](docs/extensions-adr.zh-CN.md) |
| Multi-agent runtime (Chinese) | [Roadmap](docs/multi-agent-roadmap.zh-CN.md) · [`0.8.0a1` plan](docs/groups-0.8-implementation-plan.zh-CN.md) |
| Installation, versions and support | [SUPPORT.md](SUPPORT.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) |

### Development and implementation

| What you want to know | Start here |
| --- | --- |
| Current architecture and execution path | [Current architecture (Chinese)](docs/current-harness-architecture.zh-CN.md) · [Agent Core skeleton (Chinese)](docs/core-execution-current.zh-CN.md) |
| Release evidence per version | [Verification record](docs/verification.md) · [0.6.0a1 release record](docs/release-0.6.0a1.zh-CN.md) · [PyPI publishing guide](docs/pypi-publishing.zh-CN.md) |
| Task orchestration contract | [Task contract (Chinese)](docs/tasks-contract.zh-CN.md) |
| Plans, DAGs, budgets and bindings | [Plan contract](docs/plans-contract.zh-CN.md) · [Integration and migration](docs/plans-integration.zh-CN.md) · [Execution binding](docs/execution-binding-contract.zh-CN.md) · [Budget policy](docs/budget-policy-contract.zh-CN.md) · [Budget reservation](docs/budget-reservation-contract.zh-CN.md) · [Dispatch budget](docs/budget-dispatch-contract.zh-CN.md) |
| Diagnostics | [Diagnostic facts](docs/diagnostics-facts.zh-CN.md) · [Correlated timeline](docs/diagnostics-timeline.zh-CN.md) |
| Design history and review records | [Documentation index: design history](docs/README.md) |
| Repository rules for contributors | [AGENTS.md](AGENTS.md) · [RTK.md](RTK.md) |

## Examples and documentation

All examples are runnable offline from the repository root unless noted, and use a scripted model so the harness behavior — not a provider — is what is being shown.

| Start here | Purpose |
| --- | --- |
| [Basic dialogue](examples/01_basic_dialogue.py) | One model turn, streaming events, and a transcript |
| [Approved data edit](examples/02_approved_data_edit.py) | Tool definitions, policy, and approval |
| [Cross-process recovery](examples/03_cross_process_recovery.py) | Reopen persisted execution in another process |
| [Tools, skills, and decisions](examples/04_nonfiction_tools_skills_decisions.py) | Combine the optional layers |
| [Durable approved edit](examples/05_durable_approved_edit.py) | Preview → pause → approve → resume |
| [Managed-context edit](examples/06_managed_context_edit.py) | Run a coding task with a bounded request view |
| [Partial-batch recovery](examples/07_partial_batch_recovery.py) | Crash → reconcile → finish the remaining work |
| [Durable input redelivery](examples/08_durable_input_redelivery.py) | Persist inputs and consume them once across recovery |
| [Fair task scheduling](examples/09_fair_task_scheduling.py) | Schedule bounded local work and release slots while waiting |
| [Parent/child recovery](examples/10_parent_child_recovery.py) | Recover child results and continue the parent across processes |
| [MCP over stdio](examples/11_mcp_stdio.py) | Discover and call a real local MCP server; requires the `mcp` extra |
| [MCP HTTP recovery](examples/12_mcp_http_recovery.py) | Reconcile an uncertain remote write; requires the `mcp` extra |
| [Extension tools and skills](examples/13_extension_tools_skills.py) | Assemble a standard-library pack and run one real tool call |
| [Extension MCP recovery](examples/14_extension_mcp_recovery.py) | Pause on an MCP write, restart and resume; requires the `mcp` extra |
| [Approved Plan/DAG](examples/15_plan_dag.py) | Propose, approve, execute and accept a two-step Plan |
| [Plan recovery](examples/16_plan_recovery.py) | Reopen the original Task/Run after process exit |
| [Execution binding](examples/17_execution_binding.py) | Persist approved scope and refuse deployment drift |
| [Typed budget scopes](examples/18_typed_budget_scopes.py) | Reserve atomically across Plan and Task scopes |
| [Typed dispatch budget](examples/19_typed_budget_dispatch.py) | Account for real model/tool dispatch and recovery |
| [Step context](examples/20_step_context.py) | Select versioned materials across a three-step recovery |
| [Goal rounds](examples/21_goal_rounds.py) | Drive one durable goal through two bounded rounds |
| [Peer mailbox and compartments](examples/22_peer_mailbox_compartments.py) | Wake an actor from a peer message, keep views scoped, and project only visible fragments |
| [Group topologies](examples/23_group_topologies.py) | Handoff receipts, circuit breaker, moderator rewind and multi-agent eval probes |
| [Real-model edit](examples/optional/real_model_edit.py) | Optional real-provider variant of the durable approved edit (not part of the offline gate) |

Use the [documentation index](docs/README.md) for integration guides, current architecture, release evidence, and historical implementation and review records. For integration work start with the [public API contract](docs/contract.md), [adapter guide](docs/adapters.md), and [recovery semantics](docs/recovery.md).

## Development and tests

```bash
# Install for development
python -m pip install -e '.[dev,yaml,pydantic]'

# Focused or full Python suite
python -m pytest -q tests
python -m pytest -q tests/mcp          # MCP adapter; requires the mcp extra

# Same gate as CI: the first step uses the network, the second verifies offline
python scripts/ci_check.py --prepare-wheelhouse build-wheelhouse
python scripts/ci_check.py --offline --wheelhouse build-wheelhouse

# Release-shaped verification (wheel + sdist installed outside the source tree, examples run)
python scripts/verify_release.py --offline --wheelhouse build-wheelhouse --out build/release

# Refresh the public snapshot manifest after changing a whitelisted file
python scripts/export_public_snapshot.py --refresh-manifest
```

The gate installs and verifies artifacts offline, checks the cold-import fence, runs the tests and all examples from installed artifacts, resolves relative markdown links, and checks provenance files. Tests use scripted providers and never call a real paid model; real-provider behavior is exercised only through examples you opt into with your own endpoint and credentials. See [CONTRIBUTING.md](CONTRIBUTING.md) for the full workflow and conventions.

## Related projects

- [Yanxu Story](https://github.com/SZWzz/yanxu-story) — the local-first long-form writing workspace that embeds this harness (`yanxu-harness==0.8.0a1` in its current source candidate). It is a host application; the harness contains no story-specific logic.
- **pi-agent-core** (`@earendil-works/pi-agent-core` 0.86.1) — upstream whose message types, streaming event vocabulary and parts of the loop behavior were re-implemented in Python for the core; attribution and the upstream MIT license are retained in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Contributing

Use [Issues](https://github.com/SZWzz/yanxu-harness/issues) for reproducible bugs and feature requests, and [Discussions](https://github.com/SZWzz/yanxu-harness/discussions) for integration questions. Include the package version, Python/OS, enabled extras, expected and actual behavior, and a minimal reproduction without credentials or private data. For security reports, follow [SECURITY.md](SECURITY.md) and report privately.

```bash
python -m pip install -e '.[dev,yaml,pydantic]'
python -m pytest -q tests
python scripts/ci_check.py --prepare-wheelhouse build-wheelhouse
python scripts/ci_check.py --offline --wheelhouse build-wheelhouse
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for scope rules (this package carries mechanism, not application policy), test conventions and the full gate. This is an alpha maintained as time permits; there is no guaranteed response time.

## License

Yanxu Harness is released under the **MIT License**. The full text is in [LICENSE](LICENSE).

Third-party components keep their own licenses. The core's message types, event vocabulary and parts of its loop behavior derive from **pi-agent-core**; the attribution and the upstream MIT license are retained in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [LICENSES/](LICENSES/).

## Known limitations

- This is an alpha (`0.8.0a1` in the source tree; `0.6.0a1` on PyPI). APIs and persisted formats may change between releases; backups and migrations are your responsibility, and unknown persisted versions are refused.
- Arbitrary tools and hooks do not get a blanket exactly-once guarantee. Reliable recovery needs durable receipts, idempotency, or host-provided business evidence; an uncertain outcome remains blocked (`unknown` is never retried automatically).
- The host owns authentication, permission grants, business transactions and sandboxing. A custom operation ledger must implement the recovery capabilities the harness needs.
- Durable inboxes, local scheduling, parent/child tasks, plans, goals and groups are libraries driven explicitly by the host. Distributed worker pools, a remote subagent protocol, production sandboxing and a plugin marketplace are not provided; extension packs are library-level and host-explicit.
- Scope-leak probes, handoff-integrity checks, deadlock detection and replay comparison are offline evaluation tools; they do not establish real-model task quality or production security.
- Python 3.13+ is not declared or tested; the declared floor is Python 3.10 and CI covers Linux 3.10–3.12 plus macOS/Windows 3.12. See [SUPPORT.md](SUPPORT.md) and the [verification record](docs/verification.md) for the execution evidence attached to each recorded version.
