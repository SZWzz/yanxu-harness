"""Contract tests for GroupRecord, ActorSpec, WAITING_MESSAGE/PAUSED, and PeerMailbox."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest

from yanxu_harness.errors import ContractError, VersionRefused
from yanxu_harness.runtime import DefaultHarness, RunStatus
from yanxu_harness.storage.ports import Durability
from yanxu_harness.tasks import (
    OUTBOX_PEER_MESSAGE,
    PEER_SCHEMA_VERSION,
    PEER_STORE_SCHEMA_VERSION,
    REASON_AWAITING_MESSAGE,
    REASON_MESSAGE_RECEIVED,
    REASON_PAUSED,
    REASON_UNPAUSED,
    ActorSpec,
    GroupRecord,
    GroupStatus,
    InputContent,
    InputKind,
    LocalWorker,
    MemoryControlStore,
    MessageVisibility,
    PeerMessage,
    SqliteControlStore,
    TaskAdmission,
    TaskRecord,
    TaskStatus,
    assert_transition,
    can_transition,
    require_peer_messaging,
)
from yanxu_harness.testing import ScriptedProvider, assert_no_scope_leak


def run(coro):
    return asyncio.run(coro)


def _make_store(kind: str, tmp_path: Path):
    if kind == "memory":
        return MemoryControlStore(enable_peer_messaging=True)
    return SqliteControlStore(tmp_path / "control.db", enable_peer_messaging=True)


def test_task_status_waiting_message_and_paused_transitions() -> None:
    assert not TaskStatus.WAITING_MESSAGE.is_terminal
    assert not TaskStatus.PAUSED.is_terminal
    assert not TaskStatus.WAITING_MESSAGE.holds_execution_slot
    assert not TaskStatus.PAUSED.holds_execution_slot

    assert can_transition(TaskStatus.RUNNING, TaskStatus.WAITING_MESSAGE, REASON_AWAITING_MESSAGE)
    assert can_transition(TaskStatus.WAITING_MESSAGE, TaskStatus.QUEUED, REASON_MESSAGE_RECEIVED)
    assert can_transition(TaskStatus.RUNNING, TaskStatus.PAUSED, REASON_PAUSED)
    assert can_transition(TaskStatus.WAITING_MESSAGE, TaskStatus.PAUSED, REASON_PAUSED)
    assert can_transition(TaskStatus.PAUSED, TaskStatus.QUEUED, REASON_UNPAUSED)

    # Terminal tasks remain non-revivable
    for terminal in (
        TaskStatus.COMPLETED,
        TaskStatus.FAILED,
        TaskStatus.CANCELLED,
        TaskStatus.USAGE_LIMITED,
    ):
        with pytest.raises(ContractError):
            assert_transition(terminal, TaskStatus.WAITING_MESSAGE, REASON_AWAITING_MESSAGE)
        with pytest.raises(ContractError):
            assert_transition(terminal, TaskStatus.PAUSED, REASON_PAUSED)

    task = TaskRecord(
        namespace="ns",
        session_id="s1",
        task_id="t1",
        run_id="r1",
        status=TaskStatus.RUNNING,
        current_attempt_id="a1",
    )
    waiting = task.transition(
        TaskStatus.WAITING_MESSAGE, reason=REASON_AWAITING_MESSAGE, at=1.0
    )
    assert waiting.status is TaskStatus.WAITING_MESSAGE
    assert waiting.waiting_for == "peer_message"
    woken = waiting.transition(TaskStatus.QUEUED, reason=REASON_MESSAGE_RECEIVED, at=2.0)
    assert woken.status is TaskStatus.QUEUED
    assert woken.waiting_for == ""


def test_group_actor_and_peer_message_validation() -> None:
    group = GroupRecord(
        group_id="g1",
        namespace="ns",
        topology_kind="manual",
        status=GroupStatus.ACTIVE,
        coordinator_actor_id="lead",
    )
    assert GroupRecord.from_record(group.to_record()) == group
    with pytest.raises(VersionRefused):
        GroupRecord.from_record({**group.to_record(), "schema_version": PEER_SCHEMA_VERSION + 1})

    actor = ActorSpec(
        group_id="g1",
        actor_id="alice",
        role="planner",
        profile="fast",
        task_id="t-alice",
        namespace="ns",
    )
    assert ActorSpec.from_record(actor.to_record()) == actor

    # Private broadcast is forbidden
    with pytest.raises(ContractError):
        PeerMessage(
            message_id="m1",
            namespace="ns",
            group_id="g1",
            from_actor_id="alice",
            to_actor_ids=("*",),
            payload={"text": "nope"},
            visibility=MessageVisibility.PRIVATE,
        )

    # Secrets refused even on private peer messages
    with pytest.raises(ContractError, match="private material"):
        PeerMessage(
            message_id="m2",
            namespace="ns",
            group_id="g1",
            from_actor_id="alice",
            to_actor_ids=("bob",),
            payload={"api_key": "sk-secret"},
            visibility=MessageVisibility.PRIVATE,
        )


@pytest.mark.parametrize("kind", ["memory", "sqlite"])
def test_peer_mailbox_routing_idempotency_and_visibility(kind: str, tmp_path: Path) -> None:
    store = _make_store(kind, tmp_path)

    async def scenario():
        try:
            require_peer_messaging(store)
            group = await store.create_group(
                GroupRecord(
                    group_id="g1",
                    namespace="ns",
                    coordinator_actor_id="lead",
                )
            )
            assert group.group_id == "g1"
            await store.register_actor(
                ActorSpec(group_id="g1", actor_id="lead", role="coordinator", task_id="t-lead", namespace="ns")
            )
            await store.register_actor(
                ActorSpec(group_id="g1", actor_id="alice", role="writer", task_id="t-alice", namespace="ns")
            )
            await store.register_actor(
                ActorSpec(group_id="g1", actor_id="bob", role="reviewer", task_id="t-bob", namespace="ns")
            )
            await store.register_actor(
                ActorSpec(group_id="g1", actor_id="carol", role="editor", task_id="t-carol", namespace="ns")
            )

            # Create tasks for actors; put bob into WAITING_MESSAGE, carol into COMPLETED
            for tid in ("t-lead", "t-alice", "t-bob", "t-carol"):
                await store.admit_task(
                    TaskAdmission(
                        namespace="ns",
                        session_id="s1",
                        task_id=tid,
                        run_id=f"run-{tid}",
                        initial_input=InputContent(kind=InputKind.INITIAL, text=f"start {tid}"),
                    )
                )
            claim_bob = await store.claim_task("t-bob", holder="w1", ttl_seconds=60, now=1.0)
            assert claim_bob is not None
            bob_running = await store.read_task("t-bob")
            assert bob_running is not None
            await store.save_task(
                bob_running.transition(
                    TaskStatus.WAITING_MESSAGE, reason=REASON_AWAITING_MESSAGE, at=2.0
                ),
                expected_status=TaskStatus.RUNNING,
            )

            claim_carol = await store.claim_task("t-carol", holder="w1", ttl_seconds=60, now=1.0)
            assert claim_carol is not None
            carol_running = await store.read_task("t-carol")
            assert carol_running is not None
            await store.save_task(
                carol_running.transition(
                    TaskStatus.COMPLETED, reason="work_completed", at=2.0
                ),
                expected_status=TaskStatus.RUNNING,
            )

            # 1) Broadcast wakes WAITING_MESSAGE bob, does NOT revive COMPLETED carol
            post1 = await store.post_peer_message(
                namespace="ns",
                group_id="g1",
                from_actor_id="alice",
                to_actor_ids=("*",),
                payload={"text": "BROADCAST_HELLO"},
                visibility=MessageVisibility.PUBLIC,
                idempotency_key="idem-bcast-1",
                causation_event_id="evt-10",
                now=3.0,
            )
            assert post1.duplicate is False
            assert post1.message.sequence == 1
            assert "t-bob" in post1.woken_task_ids
            assert "t-carol" not in post1.woken_task_ids

            bob_after = await store.read_task("t-bob")
            assert bob_after is not None and bob_after.status is TaskStatus.QUEUED
            carol_after = await store.read_task("t-carol")
            assert carol_after is not None and carol_after.status is TaskStatus.COMPLETED

            # Outbox carries peer_message notifications
            outbox = await store.read_outbox(task_id="t-bob")
            assert any(entry.kind == OUTBOX_PEER_MESSAGE for entry in outbox)

            # 2) Idempotency: same key + same payload returns duplicate=True
            post1_dup = await store.post_peer_message(
                namespace="ns",
                group_id="g1",
                from_actor_id="alice",
                to_actor_ids=("*",),
                payload={"text": "BROADCAST_HELLO"},
                visibility=MessageVisibility.PUBLIC,
                idempotency_key="idem-bcast-1",
                causation_event_id="evt-10",
                now=4.0,
            )
            assert post1_dup.duplicate is True
            assert post1_dup.message.message_id == post1.message.message_id
            assert post1_dup.message.sequence == 1

            # Same key + different payload is refused
            with pytest.raises(ContractError):
                await store.post_peer_message(
                    namespace="ns",
                    group_id="g1",
                    from_actor_id="alice",
                    to_actor_ids=("*",),
                    payload={"text": "TAMPERED"},
                    visibility=MessageVisibility.PUBLIC,
                    idempotency_key="idem-bcast-1",
                    now=5.0,
                )

            # 3) Private message from alice -> bob is invisible to carol & lead
            post2 = await store.post_peer_message(
                namespace="ns",
                group_id="g1",
                from_actor_id="alice",
                to_actor_ids=("bob",),
                payload={"text": "PRIVATE_FOR_BOB"},
                visibility=MessageVisibility.PRIVATE,
                now=6.0,
            )
            assert post2.message.sequence == 2

            # 4) Coordinator-only message is visible only to lead
            post3 = await store.post_peer_message(
                namespace="ns",
                group_id="g1",
                from_actor_id="alice",
                to_actor_ids=("lead",),
                payload={"text": "COORD_ONLY_SIGNAL"},
                visibility=MessageVisibility.COORDINATOR_ONLY,
                now=7.0,
            )
            assert post3.message.sequence == 3

            # Consume for Bob: gets broadcast + private, NOT coordinator_only
            bob_msgs = await store.consume_peer_messages("ns", "g1", "bob", now=8.0)
            assert [m.sequence for m in bob_msgs] == [1, 2]
            assert "bob" in bob_msgs[0].consumed_by
            # Re-consuming yields nothing for Bob
            assert await store.consume_peer_messages("ns", "g1", "bob", now=9.0) == ()

            # Carol still has her own unconsumed copy of the broadcast, and no leaks
            carol_msgs = await store.consume_peer_messages("ns", "g1", "carol", now=9.0)
            assert [m.sequence for m in carol_msgs] == [1]
            assert_no_scope_leak(
                [m.to_record() for m in carol_msgs],
                reader_actor_id="carol",
                sentinels={
                    "PRIVATE_FOR_BOB": {"owner": "alice", "allowed_actors": ("bob",), "visibility": "private"},
                    "COORD_ONLY_SIGNAL": {"owner": "lead", "visibility": "coordinator_only"},
                },
            )

            # Read-only query visibility check for lead (coordinator)
            lead_view = await store.read_peer_messages(
                "ns", "g1", reader_actor_id="lead", is_coordinator=True
            )
            assert [m.sequence for m in lead_view] == [1, 3]
            assert_no_scope_leak(
                [m.to_record() for m in lead_view],
                reader_actor_id="lead",
                is_coordinator=True,
                sentinels={
                    "PRIVATE_FOR_BOB": {"owner": "alice", "allowed_actors": ("bob",), "visibility": "private"},
                },
            )
        finally:
            closer = getattr(store, "close", None)
            if callable(closer):
                closer()

    run(scenario())


@pytest.mark.parametrize("kind", ["memory", "sqlite"])
def test_local_worker_runs_actor_woken_by_peer_message(kind: str, tmp_path: Path) -> None:
    store = _make_store(kind, tmp_path)

    async def scenario():
        try:
            await store.create_group(GroupRecord(group_id="g1", namespace="ns"))
            await store.register_actor(
                ActorSpec(group_id="g1", actor_id="alice", role="sender", task_id="t-alice", namespace="ns")
            )
            await store.register_actor(
                ActorSpec(group_id="g1", actor_id="bob", role="worker", task_id="t-bob", namespace="ns")
            )
            await store.admit_task(
                TaskAdmission(
                    namespace="ns",
                    session_id="s1",
                    task_id="t-bob",
                    run_id="r-bob",
                    initial_input=InputContent(kind=InputKind.INITIAL, text="wait for message"),
                )
            )
            # Simulate Bob entering WAITING_MESSAGE then releasing claim
            claim = await store.claim_task("t-bob", holder="w0", ttl_seconds=1.0, now=1.0)
            assert claim is not None
            task = await store.read_task("t-bob")
            assert task is not None
            await store.save_task(
                task.transition(TaskStatus.WAITING_MESSAGE, reason=REASON_AWAITING_MESSAGE, at=1.5),
                expected_status=TaskStatus.RUNNING,
            )

            # Before message, worker finds nothing to run
            from yanxu_harness.providers import (
                CoreStreamBridge,
                ProviderEvent,
                ProviderEventKind,
            )

            def harness_for(task_record: TaskRecord, attempt_id: str) -> DefaultHarness:
                provider = ScriptedProvider(
                    [
                        ProviderEvent(kind=ProviderEventKind.TEXT_DELTA, text="woken-done"),
                        ProviderEvent(kind=ProviderEventKind.TERMINAL, stop_reason="stop"),
                    ]
                )
                return DefaultHarness(
                    stream_fn=CoreStreamBridge(provider),
                    persistence=store,
                    system_prompt="be brief",
                )

            worker = LocalWorker(store, harness_for, clock=lambda: 10.0)
            assert await worker.run_once(now=10.0) is None

            # Post message -> atomically wakes Bob back into QUEUED
            res = await store.post_peer_message(
                namespace="ns",
                group_id="g1",
                from_actor_id="alice",
                to_actor_ids=("bob",),
                payload={"text": "ping"},
                now=10.0,
            )
            assert res.woken_task_ids == ("t-bob",)

            # Worker immediately claims and completes Bob
            work = await worker.run_once(now=10.0)
            assert work is not None
            assert work.task_id == "t-bob"
            assert work.task_status is TaskStatus.COMPLETED
        finally:
            closer = getattr(store, "close", None)
            if callable(closer):
                closer()

    run(scenario())


def test_peer_messaging_refuses_when_disabled_and_refuses_future_schema(tmp_path: Path) -> None:
    disabled = MemoryControlStore()
    with pytest.raises(ContractError):
        require_peer_messaging(disabled)

    db = tmp_path / "peer.db"
    store = SqliteControlStore(db, enable_peer_messaging=True)
    assert store.durability is Durability.DURABLE
    store.close()

    conn = sqlite3.connect(str(db))
    conn.execute(
        "UPDATE peer_meta SET value = ? WHERE key = 'peer_schema_version'",
        (str(PEER_STORE_SCHEMA_VERSION + 1),),
    )
    conn.commit()
    conn.close()

    with pytest.raises(VersionRefused):
        SqliteControlStore(db, read_only=True)
    with pytest.raises(VersionRefused):
        SqliteControlStore(db, enable_peer_messaging=True)


@pytest.mark.parametrize("kind", ["memory", "sqlite"])
def test_peer_mailbox_blocks_cross_namespace_task_and_releases_claim_on_park(
    kind: str, tmp_path: Path
) -> None:
    store = _make_store(kind, tmp_path)

    async def scenario():
        try:
            await store.create_group(
                GroupRecord(group_id="g1", namespace="tenant-a", coordinator_actor_id="lead")
            )
            await store.admit_task(
                TaskAdmission(
                    namespace="tenant-b",
                    session_id="s-b",
                    task_id="t-other-tenant",
                    run_id="r-other",
                    initial_input=InputContent(kind=InputKind.INITIAL, text="other tenant"),
                )
            )
            # P0-1: cannot bind a task owned by another namespace
            with pytest.raises(ContractError, match="namespace"):
                await store.register_actor(
                    ActorSpec(
                        group_id="g1",
                        actor_id="evil",
                        role="worker",
                        task_id="t-other-tenant",
                        namespace="tenant-a",
                    )
                )

            # Register valid actors in tenant-a
            await store.register_actor(
                ActorSpec(group_id="g1", actor_id="lead", role="coordinator", task_id="t-lead", namespace="tenant-a")
            )
            await store.register_actor(
                ActorSpec(group_id="g1", actor_id="bob", role="worker", task_id="t-bob", namespace="tenant-a")
            )
            await store.admit_task(
                TaskAdmission(
                    namespace="tenant-a",
                    session_id="s-a",
                    task_id="t-bob",
                    run_id="r-bob",
                    initial_input=InputContent(kind=InputKind.INITIAL, text="bob"),
                )
            )

            # P1-7: unregistered sender refused
            with pytest.raises(ContractError, match="sender"):
                await store.post_peer_message(
                    namespace="tenant-a",
                    group_id="g1",
                    from_actor_id="ghost",
                    to_actor_ids=("bob",),
                    payload={"text": "hi"},
                )

            # P1-7: coordinator_only refuses explicit non-coordinator recipient
            with pytest.raises(ContractError, match="coordinator"):
                await store.post_peer_message(
                    namespace="tenant-a",
                    group_id="g1",
                    from_actor_id="bob",
                    to_actor_ids=("bob",),
                    payload={"text": "wrong target"},
                    visibility=MessageVisibility.COORDINATOR_ONLY,
                )

            # P0-2: parking in WAITING_MESSAGE releases live claim so wake runs BEFORE TTL expires
            claim = await store.claim_task("t-bob", holder="w0", ttl_seconds=60.0, now=1.0)
            assert claim is not None
            task = await store.read_task("t-bob")
            assert task is not None
            await store.save_task(
                task.transition(TaskStatus.WAITING_MESSAGE, reason=REASON_AWAITING_MESSAGE, at=1.5),
                expected_status=TaskStatus.RUNNING,
            )
            assert await store.read_claim("t-bob") is None

            await store.post_peer_message(
                namespace="tenant-a",
                group_id="g1",
                from_actor_id="lead",
                to_actor_ids=("bob",),
                payload={"text": "wake now"},
                now=2.0,
            )

            from yanxu_harness.providers import CoreStreamBridge, ProviderEvent, ProviderEventKind

            def harness_for(_t: TaskRecord, _a: str) -> DefaultHarness:
                return DefaultHarness(
                    stream_fn=CoreStreamBridge(
                        ScriptedProvider(
                            [
                                ProviderEvent(kind=ProviderEventKind.TEXT_DELTA, text="ok"),
                                ProviderEvent(kind=ProviderEventKind.TERMINAL, stop_reason="stop"),
                            ]
                        )
                    ),
                    persistence=store,
                    system_prompt="brief",
                )

            worker = LocalWorker(store, harness_for, clock=lambda: 2.0)
            work = await worker.run_once(now=2.0)
            assert work is not None
            assert work.outcome == "settled:completed"
        finally:
            closer = getattr(store, "close", None)
            if callable(closer):
                closer()

    run(scenario())
