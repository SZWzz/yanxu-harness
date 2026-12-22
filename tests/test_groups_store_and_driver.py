"""Integration tests for GroupStore, GroupDriver, GroupController, ACTOR budgets, and multi-depth."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest

from yanxu_harness.errors import ContractError, VersionRefused
from yanxu_harness.groups import (
    GROUP_STORE_SCHEMA_VERSION,
    ActorProfile,
    GroupController,
    GroupDriver,
    HandoffTopology,
    MemoryGroupStore,
    RoundRobinTopology,
    SqliteGroupStore,
    TurnCircuitBreaker,
    TurnOutcome,
    require_group_store,
)
from yanxu_harness.providers import CoreStreamBridge, ProviderEvent, ProviderEventKind
from yanxu_harness.runtime import DefaultHarness
from yanxu_harness.storage.ports import StorageConflict
from yanxu_harness.tasks import (
    REASON_AWAITING_MESSAGE,
    ActorSpec,
    BudgetOwnerKind,
    BudgetUnit,
    ChildCoordinator,
    ChildPolicy,
    ChildRefused,
    ChildSpawnRequest,
    GroupRecord,
    GroupStatus,
    InputContent,
    InputKind,
    LocalWorker,
    MemoryControlStore,
    SpawnRefusal,
    SqliteControlStore,
    TaskAdmission,
    TaskRecord,
    TaskStatus,
    TaskTreeLimits,
    actor_budget_owner,
)
from yanxu_harness.testing import ScriptedProvider


def run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize("kind", ["memory", "sqlite"])
def test_group_driver_and_controller_end_to_end(kind: str, tmp_path: Path) -> None:
    if kind == "memory":
        control = MemoryControlStore(enable_peer_messaging=True)
        gstore = MemoryGroupStore()
    else:
        control = SqliteControlStore(tmp_path / "control.db", enable_peer_messaging=True)
        gstore = SqliteGroupStore.attach(control)

    async def scenario():
        try:
            require_group_store(gstore)
            await control.create_group(
                GroupRecord(group_id="g1", namespace="ns", coordinator_actor_id="lead")
            )
            for aid, task_id in (("lead", "t-lead"), ("worker", "t-worker")):
                await control.register_actor(
                    ActorSpec(group_id="g1", actor_id=aid, role="member", task_id=task_id, namespace="ns")
                )
                await control.admit_task(
                    TaskAdmission(
                        namespace="ns",
                        session_id="s1",
                        task_id=task_id,
                        run_id=f"r-{task_id}",
                        initial_input=InputContent(kind=InputKind.INITIAL, text=f"init {aid}"),
                    )
                )
            # Park worker in WAITING_MESSAGE (claim released immediately on park)
            c = await control.claim_task("t-worker", holder="w0", ttl_seconds=60.0, now=1.0)
            assert c is not None
            t = await control.read_task("t-worker")
            await control.save_task(
                t.transition(TaskStatus.WAITING_MESSAGE, reason=REASON_AWAITING_MESSAGE, at=1.5),
                expected_status=TaskStatus.RUNNING,
            )

            await gstore.put_profile("ns", "g1", ActorProfile(profile_id="lead-p", allowed_tools=frozenset({"read"})))
            assert (await gstore.read_profile("ns", "g1", "lead-p")).profile_id == "lead-p"

            driver = GroupDriver(gstore, control, HandoffTopology(entry_actor_id="lead", max_handoffs=3))
            snap0 = await driver.initialize(
                "ns", "g1", breaker=TurnCircuitBreaker(max_total_turns=4), now=2.0
            )
            assert snap0.control_version == 1

            # Step 1: enter lead
            step1 = await driver.step("ns", "g1", from_actor_id="lead", now=2.1)
            assert step1.step.next_actor_ids == ("lead",)
            assert step1.snapshot.control_version == 2

            # Step 2: handoff lead -> worker atomically writes HandoffReceipt + wakes worker!
            step2 = await driver.step(
                "ns",
                "g1",
                from_actor_id="lead",
                outcomes=(TurnOutcome(actor_id="lead", handoff_to="worker", context_digest="sha256:ctx1"),),
                now=2.2,
            )
            assert step2.handoff is not None
            assert step2.handoff.to_actor_id == "worker"
            assert step2.woken_task_ids == ("t-worker",)

            # LocalWorker picks up whichever actor is QUEUED (t-lead was admitted first), so pause
            # t-lead explicitly first -> then run_once MUST pick up woken t-worker!
            controller = GroupController(gstore, control)
            paused_task, _ins, dup = await controller.pause_actor(
                "ns", "g1", "lead", reason="hold", actor="operator", idempotency_key="p-1", now=2.25
            )
            assert not dup and paused_task is not None and paused_task.status is TaskStatus.PAUSED
            # Idempotent retry
            _t2, _ins2, dup2 = await controller.pause_actor(
                "ns", "g1", "lead", reason="hold", actor="operator", idempotency_key="p-1", now=2.26
            )
            assert dup2 is True

            # LocalWorker immediately picks up woken worker before TTL expires
            def harness_for(_t: TaskRecord, _a: str) -> DefaultHarness:
                return DefaultHarness(
                    stream_fn=CoreStreamBridge(
                        ScriptedProvider(
                            [
                                ProviderEvent(kind=ProviderEventKind.TEXT_DELTA, text="worker-ok"),
                                ProviderEvent(kind=ProviderEventKind.TERMINAL, stop_reason="stop"),
                            ]
                        )
                    ),
                    persistence=control,
                    system_prompt="brief",
                )

            work = await LocalWorker(control, harness_for, clock=lambda: 2.3).run_once(now=2.3)
            assert work is not None and work.task_id == "t-worker" and work.outcome == "settled:completed"

            resumed_task, _ins3, _dup3 = await controller.resume_actor(
                "ns", "g1", "lead", reason="go", actor="operator", idempotency_key="r-1", now=3.2
            )
            assert resumed_task is not None and resumed_task.status is TaskStatus.QUEUED

            posted, _mod = await controller.inject_moderator_message(
                "ns",
                "g1",
                from_actor_id="lead",
                to_actor_ids=("worker",),
                payload={"text": "moderator note"},
                reason="nudge",
                actor="operator",
                idempotency_key="m-1",
                now=3.3,
            )
            assert posted.message.sequence >= 1

            # Rewind explicitly reports external_effects_not_reverted=True
            rewound = await controller.rewind_to_turn(
                "ns",
                "g1",
                target_turn_seq=1,
                restored_topology_state=step1.snapshot.topology_state,
                reason="retry handoff",
                actor="operator",
                idempotency_key="rw-1",
                now=3.4,
            )
            assert rewound.external_effects_not_reverted is True
            assert rewound.skipped_turn_seqs == (2,)
            assert rewound.snapshot.branch_epoch == 1
            assert rewound.snapshot.turn_seq == 1
        finally:
            gstore_close = getattr(gstore, "close", None)
            if callable(gstore_close):
                gstore_close()
            close = getattr(control, "close", None)
            if callable(close):
                close()

    run(scenario())


def test_sqlite_group_store_refuses_unattached_driver_and_future_schema(tmp_path: Path) -> None:
    control = SqliteControlStore(tmp_path / "control.db", enable_peer_messaging=True)
    separate = SqliteGroupStore(tmp_path / "groups.db")
    try:
        with pytest.raises(ContractError, match="attach"):
            GroupDriver(separate, control, RoundRobinTopology())
    finally:
        separate.close()
        control.close()

    # Bump stored group schema version -> must refuse
    db = tmp_path / "groups.db"
    conn = sqlite3.connect(str(db))
    conn.execute(
        "UPDATE group_meta SET value = ? WHERE key = 'group_schema_version'",
        (str(GROUP_STORE_SCHEMA_VERSION + 1),),
    )
    conn.commit()
    conn.close()
    with pytest.raises(VersionRefused):
        SqliteGroupStore(db, read_only=True)


def test_actor_budget_owner_ref_and_multidepth_child_governance(tmp_path: Path) -> None:
    owner = actor_budget_owner("ns", "g1", "alice")
    assert owner.kind is BudgetOwnerKind.ACTOR
    assert owner.owner_id == "g1:alice"

    store = SqliteControlStore(tmp_path / "tree.db", tree=TaskTreeLimits(max_depth=3))

    async def scenario():
        try:
            policy = ChildPolicy(
                max_depth=3,
                max_children_per_parent=4,
                profiles=frozenset({"lead", "worker", "helper"}),
                tools=frozenset({"read", "search", "write"}),
                budget_units={"model_requests": 10},
            )
            coord = ChildCoordinator(store, policy=policy)
            await store.admit_task(
                TaskAdmission(
                    namespace="ns",
                    session_id="s1",
                    task_id="root",
                    run_id="r-root",
                    profile="lead",
                    deadline_at=100.0,
                    initial_input=InputContent(kind=InputKind.INITIAL, text="root"),
                )
            )
            # Depth 0 -> Depth 1 with restricted tool set {"read", "search"} and budget 5
            out1 = await coord.spawn(
                ChildSpawnRequest(
                    namespace="ns",
                    session_id="s1",
                    parent_task_id="root",
                    child_task_id="c1",
                    child_run_id="r-c1",
                    spawn_identity="sp-1",
                    profile="worker",
                    tools=("read", "search"),
                    budget_unit=BudgetUnit.MODEL_REQUESTS,
                    budget_amount=5,
                    deadline_at=200.0,  # looser than root -> must be tightened to 100.0
                    initial_input=InputContent(kind=InputKind.INITIAL, text="c1"),
                )
            )
            c1 = await store.read_task(out1.child_task_id)
            assert c1 is not None and c1.depth == 1 and c1.deadline_at == 100.0

            # Grandchild cannot widen tools beyond c1's grant
            with pytest.raises(ChildRefused) as exc_tool:
                await coord.spawn(
                    ChildSpawnRequest(
                        namespace="ns",
                        session_id="s1",
                        parent_task_id="c1",
                        child_task_id="gc-bad-tool",
                        child_run_id="r-gc-bad",
                        spawn_identity="sp-bad-tool",
                        profile="helper",
                        tools=("read", "write"),
                        budget_unit=BudgetUnit.MODEL_REQUESTS,
                        budget_amount=2,
                        initial_input=InputContent(kind=InputKind.INITIAL, text="bad"),
                    )
                )
            assert exc_tool.value.refusal == SpawnRefusal.NOT_PERMITTED.value

            # Grandchild cannot exceed c1's budget grant
            with pytest.raises(ChildRefused) as exc_budget:
                await coord.spawn(
                    ChildSpawnRequest(
                        namespace="ns",
                        session_id="s1",
                        parent_task_id="c1",
                        child_task_id="gc-bad-budget",
                        child_run_id="r-gc-b",
                        spawn_identity="sp-bad-b",
                        profile="helper",
                        tools=("read",),
                        budget_unit=BudgetUnit.MODEL_REQUESTS,
                        budget_amount=6,
                        initial_input=InputContent(kind=InputKind.INITIAL, text="bad"),
                    )
                )
            assert exc_budget.value.refusal == SpawnRefusal.BUDGET_REFUSED.value

            # Spawn cycle refused
            with pytest.raises(ChildRefused) as exc_cycle:
                await coord.spawn(
                    ChildSpawnRequest(
                        namespace="ns",
                        session_id="s1",
                        parent_task_id="c1",
                        child_task_id="root",
                        child_run_id="r-cycle",
                        spawn_identity="sp-cycle",
                        profile="helper",
                        tools=("read",),
                        initial_input=InputContent(kind=InputKind.INITIAL, text="cycle"),
                    )
                )
            assert exc_cycle.value.refusal == SpawnRefusal.IDENTITY_MISMATCH.value

            # Valid grandchild at depth 2 inherits tightened deadline 100.0
            await coord.spawn(
                ChildSpawnRequest(
                    namespace="ns",
                    session_id="s1",
                    parent_task_id="c1",
                    child_task_id="gc1",
                    child_run_id="r-gc1",
                    spawn_identity="sp-gc1",
                    profile="helper",
                    tools=("read",),
                    budget_unit=BudgetUnit.MODEL_REQUESTS,
                    budget_amount=2,
                    deadline_at=500.0,
                    initial_input=InputContent(kind=InputKind.INITIAL, text="gc1"),
                )
            )
            gc1 = await store.read_task("gc1")
            assert gc1 is not None and gc1.depth == 2 and gc1.deadline_at == 100.0

            # Recursive cancel_subtree cancels and settles root, c1, AND grandchild gc1
            await coord.cancel_subtree("root", reason="abort tree")
            assert (await store.read_task("root")).status is TaskStatus.CANCELLED
            assert (await store.read_task("c1")).status is TaskStatus.CANCELLED
            assert (await store.read_task("gc1")).status is TaskStatus.CANCELLED
        finally:
            store.close()

    run(scenario())
