"""Offline example: composed GroupStore, HandoffTopology, breaker, rewind, and eval probes.

Standard library only — no network, no API key, no background threads.
Run with:

    python examples/23_group_topologies.py
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from yanxu_harness.evals import (
    check_handoff_context_integrity,
    compare_multi_agent_replay,
    detect_deadlock_or_ping_pong,
    run_scope_leak_probe,
)
from yanxu_harness.groups import (
    ActorProfile,
    GroupController,
    GroupDriver,
    HandoffTopology,
    SqliteGroupStore,
    TurnCircuitBreaker,
    TurnOutcome,
)
from yanxu_harness.providers import CoreStreamBridge, ProviderEvent, ProviderEventKind
from yanxu_harness.runtime import DefaultHarness
from yanxu_harness.tasks import (
    REASON_AWAITING_MESSAGE,
    ActorSpec,
    GroupRecord,
    InputContent,
    InputKind,
    LocalWorker,
    SqliteControlStore,
    TaskAdmission,
    TaskRecord,
    TaskStatus,
    actor_budget_owner,
)
from yanxu_harness.testing import ScriptedProvider


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        control = SqliteControlStore(Path(tmp) / "control.db", enable_peer_messaging=True)
        groups = SqliteGroupStore.attach(control)
        try:
            await control.create_group(
                GroupRecord(
                    group_id="demo-group",
                    namespace="demo",
                    topology_kind="handoff",
                    coordinator_actor_id="planner",
                )
            )
            for aid, task_id in (("planner", "t-planner"), ("reviewer", "t-reviewer")):
                await control.register_actor(
                    ActorSpec(
                        group_id="demo-group",
                        actor_id=aid,
                        role=aid,
                        task_id=task_id,
                        namespace="demo",
                    )
                )
                await control.admit_task(
                    TaskAdmission(
                        namespace="demo",
                        session_id="s1",
                        task_id=task_id,
                        run_id=f"r-{aid}",
                        initial_input=InputContent(kind=InputKind.INITIAL, text=f"start {aid}"),
                    )
                )
            await groups.put_profile(
                "demo",
                "demo-group",
                ActorProfile(profile_id="reviewer", allowed_tools=frozenset({"read_only"})),
            )

            # Park reviewer so handoff wakes it immediately inside one SQLite transaction
            claim = await control.claim_task("t-reviewer", holder="init", ttl_seconds=60.0, now=1.0)
            assert claim is not None
            task = await control.read_task("t-reviewer")
            assert task is not None
            await control.save_task(
                task.transition(TaskStatus.WAITING_MESSAGE, reason=REASON_AWAITING_MESSAGE, at=1.5),
                expected_status=TaskStatus.RUNNING,
            )

            driver = GroupDriver(
                groups, control, HandoffTopology(entry_actor_id="planner", max_handoffs=4)
            )
            await driver.initialize(
                "demo", "demo-group", breaker=TurnCircuitBreaker(max_total_turns=6), now=2.0
            )
            step1 = await driver.step("demo", "demo-group", from_actor_id="planner", now=2.1)
            step2 = await driver.step(
                "demo",
                "demo-group",
                from_actor_id="planner",
                outcomes=(
                    TurnOutcome(
                        actor_id="planner",
                        handoff_to="reviewer",
                        context_digest="sha256:plan-v1",
                    ),
                ),
                now=2.2,
            )

            controller = GroupController(groups, control)
            await controller.pause_actor(
                "demo",
                "demo-group",
                "planner",
                reason="let reviewer run first",
                actor="operator",
                idempotency_key="pause-planner",
                now=2.25,
            )

            def harness_for(_t: TaskRecord, _a: str) -> DefaultHarness:
                return DefaultHarness(
                    stream_fn=CoreStreamBridge(
                        ScriptedProvider(
                            [
                                ProviderEvent(kind=ProviderEventKind.TEXT_DELTA, text="approved"),
                                ProviderEvent(kind=ProviderEventKind.TERMINAL, stop_reason="stop"),
                            ]
                        )
                    ),
                    persistence=control,
                    system_prompt="Review briefly.",
                )

            work = await LocalWorker(control, harness_for, clock=lambda: 2.3).run_once(now=2.3)
            rewound = await controller.rewind_to_turn(
                "demo",
                "demo-group",
                target_turn_seq=1,
                restored_topology_state=step1.snapshot.topology_state,
                reason="demo rewind",
                actor="operator",
                idempotency_key="rw-demo",
                now=3.0,
            )

            integrity = check_handoff_context_integrity(
                step2.handoff, expected_context_digest="sha256:plan-v1"
            )
            leak = run_scope_leak_probe(
                [("reviewer", {"text": "public brief"}, False)],
                sentinels={"PLANNER_PRIVATE": {"owner": "planner", "visibility": "private"}},
            )
            deadlocks = detect_deadlock_or_ping_pong(
                rewound.snapshot, registered_actor_ids=("planner", "reviewer")
            )
            replay = compare_multi_agent_replay(
                [{"turn": 1, "actor": "planner"}], [{"turn": 1, "actor": "planner"}]
            )

            print(
                json.dumps(
                    {
                        "actor_budget_owner": actor_budget_owner("demo", "demo-group", "reviewer").owner_id,
                        "handoff_to": None if step2.handoff is None else step2.handoff.to_actor_id,
                        "woken_task_ids": list(step2.woken_task_ids),
                        "worker_outcome": None if work is None else work.outcome,
                        "rewind_external_effects_not_reverted": rewound.external_effects_not_reverted,
                        "handoff_integrity_intact": integrity.intact,
                        "leak_rate": leak.leak_rate,
                        "deadlocks": len(deadlocks),
                        "replay_matched": replay.matched,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        finally:
            groups.close()
            control.close()


if __name__ == "__main__":
    asyncio.run(main())
