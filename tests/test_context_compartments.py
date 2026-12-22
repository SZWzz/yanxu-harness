"""Contract and isolation tests for compartments, blackboard, scratchpad, and view projection."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

import pytest

from yanxu_harness.context import (
    BLACKBOARD_SCHEMA_VERSION,
    COMPARTMENT_SCHEMA_VERSION,
    ActorViewProjector,
    BlackboardEntry,
    CompartmentScope,
    InMemoryBlackboardStore,
    NoteSource,
    PrivateScratchpad,
    SqliteBlackboardStore,
    VisibilityPolicy,
    VisibilityScope,
)
from yanxu_harness.errors import ContractError, VersionRefused
from yanxu_harness.events import Event, EventKind, EventVisibility
from yanxu_harness.storage.ports import Durability, StorageConflict
from yanxu_harness.testing import assert_no_scope_leak, check_blackboard_contract


def run(coro):
    return asyncio.run(coro)


def test_blackboard_contract_memory() -> None:
    run(check_blackboard_contract(InMemoryBlackboardStore))


def test_blackboard_contract_sqlite(tmp_path: Path) -> None:
    counter = 0

    def factory() -> SqliteBlackboardStore:
        nonlocal counter
        counter += 1
        return SqliteBlackboardStore(tmp_path / f"bb-{counter}.db")

    run(check_blackboard_contract(factory))


def test_sqlite_blackboard_read_only_and_version_refusal(tmp_path: Path) -> None:
    missing = tmp_path / "missing.db"
    with pytest.raises(ContractError):
        SqliteBlackboardStore(missing, read_only=True)
    assert not missing.exists()

    db = tmp_path / "bb.db"
    store = SqliteBlackboardStore(db)
    entry = run(
        store.put(
            "brief",
            {"topic": "release"},
            namespace="ns",
            group_id="g1",
            author_actor_id="lead",
        )
    )
    assert entry.revision == 1
    assert store.durability is Durability.DURABLE
    store.close()

    # Reopen read-only: reads work, writes fail
    reader = SqliteBlackboardStore(db, read_only=True)
    loaded = run(
        reader.get("brief", namespace="ns", group_id="g1", reader_actor_id="peer")
    )
    assert loaded is not None and loaded.value == {"topic": "release"}
    with pytest.raises(ContractError):
        run(
            reader.put(
                "brief",
                {"topic": "tamper"},
                namespace="ns",
                group_id="g1",
                author_actor_id="peer",
                expected_revision=1,
            )
        )
    reader.close()

    # Bump stored schema version -> must refuse rather than guess
    conn = sqlite3.connect(str(db))
    conn.execute(
        "UPDATE blackboard_meta SET value = ? WHERE key = 'blackboard_schema_version'",
        (str(BLACKBOARD_SCHEMA_VERSION + 1),),
    )
    conn.commit()
    conn.close()

    with pytest.raises(VersionRefused):
        SqliteBlackboardStore(db, read_only=True)
    with pytest.raises(VersionRefused):
        SqliteBlackboardStore(db)


def test_compartment_scope_and_entry_version_guards() -> None:
    private = CompartmentScope(
        namespace="ns", group_id="g1", actor_id="alice", scope_kind="private"
    )
    assert private.allows_actor("alice") is True
    assert private.allows_actor("bob") is False
    assert private.allows_actor("lead", is_coordinator=True) is False
    assert CompartmentScope.from_record(private.to_record()) == private

    with pytest.raises(ContractError):
        CompartmentScope(namespace="ns", group_id="g1", scope_kind="private")
    with pytest.raises(VersionRefused):
        CompartmentScope.from_record(
            {**private.to_record(), "schema_version": COMPARTMENT_SCHEMA_VERSION + 1}
        )

    coord = CompartmentScope(namespace="ns", group_id="g1", scope_kind="coordinator")
    assert coord.allows_actor("alice") is False
    assert coord.allows_actor("lead", is_coordinator=True) is True

    # Secrets refused even on private blackboard entries
    with pytest.raises(ContractError, match="private material"):
        BlackboardEntry(
            namespace="ns",
            group_id="g1",
            key="k",
            revision=1,
            value={"api_key": "sk-test"},
            author_actor_id="alice",
            visibility=VisibilityScope.PRIVATE,
        )


def test_private_scratchpad_enforces_owner_isolation() -> None:
    scope = CompartmentScope(
        namespace="ns", group_id="g1", actor_id="alice", scope_kind="private"
    )
    pad = PrivateScratchpad(scope)
    pad.goal("Draft outline", actor_id="alice", source=NoteSource.USER)
    pad.record(
        "next_steps",
        "Check ALICE_SECRET_DRAFT",
        actor_id="alice",
        source=NoteSource.MODEL,
    )
    assert "ALICE_SECRET_DRAFT" in pad.view(actor_id="alice")
    with pytest.raises(ContractError):
        pad.view(actor_id="bob")
    with pytest.raises(ContractError):
        pad.record("done", "hijack", actor_id="bob", source=NoteSource.USER)
    # Even coordinator cannot read a private scratchpad through the owner-only gate
    with pytest.raises(ContractError):
        pad.view(actor_id="lead")


def test_actor_view_projector_drops_hidden_tool_fragments_atomically() -> None:
    messages = [
        {"role": "user", "content": "Shared prompt"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"id": "c1", "name": "secret_lookup", "arguments": {}}],
            "metadata": {
                "namespace": "ns",
                "group_id": "g1",
                "actor_id": "alice",
                "visibility": "private",
            },
        },
        {
            "role": "toolResult",
            "tool_call_id": "c1",
            "content": [{"type": "text", "text": "ALICE_ONLY_RESULT"}],
        },
        {
            "role": "assistant",
            "content": "COORD_NOTE",
            "metadata": {
                "namespace": "ns",
                "group_id": "g1",
                "actor_id": "lead",
                "visibility": "coordinator_only",
            },
        },
        {
            "role": "assistant",
            "content": "OTHER_GROUP",
            "metadata": {
                "namespace": "ns",
                "group_id": "g2",
                "actor_id": "bob",
                "visibility": "public",
            },
        },
        {"role": "assistant", "content": "PUBLIC_SUMMARY"},
    ]
    projector = ActorViewProjector(VisibilityPolicy())

    bob_view = projector.project_messages(
        messages, namespace="ns", group_id="g1", reader_actor_id="bob"
    )
    assert [m.get("content") for m in bob_view.messages] == ["Shared prompt", "PUBLIC_SUMMARY"]
    assert bob_view.dropped_count == 4
    # Crucially, no orphan toolResult survives for Bob
    assert not any(m.get("role") == "toolResult" for m in bob_view.messages)
    assert_no_scope_leak(
        bob_view,
        reader_actor_id="bob",
        sentinels={
            "ALICE_ONLY_RESULT": {"owner": "alice", "visibility": "private"},
            "COORD_NOTE": {"owner": "lead", "visibility": "coordinator_only"},
            "OTHER_GROUP": {"owner": "bob", "group_id": "g2", "visibility": "public"},
        },
    )

    # Alice sees her own private tool roundtrip intact
    alice_view = projector.project_messages(
        messages, namespace="ns", group_id="g1", reader_actor_id="alice"
    )
    assert any(m.get("role") == "toolResult" for m in alice_view.messages)
    assert not any(m.get("content") == "COORD_NOTE" for m in alice_view.messages)

    # Coordinator sees coordinator_only, not Alice's private tool roundtrip
    coord_view = projector.project_messages(
        messages,
        namespace="ns",
        group_id="g1",
        reader_actor_id="lead",
        is_coordinator=True,
    )
    assert any(m.get("content") == "COORD_NOTE" for m in coord_view.messages)
    assert not any(m.get("role") == "toolResult" for m in coord_view.messages)

    # Leak fixture fails loudly when a sentinel is present
    with pytest.raises(AssertionError, match="ALICE_ONLY_RESULT"):
        assert_no_scope_leak(
            alice_view,
            reader_actor_id="bob",
            sentinels={"ALICE_ONLY_RESULT": {"owner": "alice", "visibility": "private"}},
        )


def test_leak_fixture_checks_events_and_blackboard_entries() -> None:
    private_event = Event(
        kind=EventKind.TEXT_DELTA,
        payload={"text": "PRIVATE_TOKEN"},
        group_id="g1",
        actor_id="alice",
        visibility=EventVisibility.PRIVATE,
    )
    with pytest.raises(AssertionError, match="PRIVATE_TOKEN"):
        assert_no_scope_leak(
            [private_event],
            reader_actor_id="bob",
            sentinels={"PRIVATE_TOKEN": {"owner": "alice", "visibility": "private"}},
        )
    # Owner can see own sentinel
    report = assert_no_scope_leak(
        [private_event],
        reader_actor_id="alice",
        sentinels={"PRIVATE_TOKEN": {"owner": "alice", "visibility": "private"}},
    )
    assert report.clean is True


def test_leak_fixture_scans_peer_message_and_event_envelope_objects() -> None:
    from yanxu_harness.runtime.envelope import EventEnvelope
    from yanxu_harness.tasks import MessageVisibility, PeerMessage

    msg = PeerMessage(
        message_id="m-1",
        namespace="ns",
        group_id="g1",
        from_actor_id="alice",
        to_actor_ids=("bob",),
        payload={"text": "LEAKED_PEER_BODY"},
        visibility=MessageVisibility.PRIVATE,
    )
    with pytest.raises(AssertionError, match="LEAKED_PEER_BODY"):
        assert_no_scope_leak(
            [msg],
            reader_actor_id="carol",
            sentinels={"LEAKED_PEER_BODY": {"owner": "alice", "visibility": "private"}},
        )

    env = EventEnvelope(
        namespace="ns",
        run_id="r1",
        attempt_id="a1",
        kind="text_delta",
        payload={"text": "LEAKED_ENVELOPE_BODY"},
        visibility="private",
    )
    with pytest.raises(AssertionError, match="LEAKED_ENVELOPE_BODY"):
        assert_no_scope_leak(
            env,
            reader_actor_id="carol",
            sentinels={"LEAKED_ENVELOPE_BODY": {"owner": "alice", "visibility": "private"}},
        )


def test_actor_view_projector_refuses_to_drop_instructions_without_opt_in() -> None:
    from yanxu_harness.context import CompartmentVisibilityPolicy
    from yanxu_harness.tools import VisibilityPolicy as ToolVisibilityPolicy

    assert CompartmentVisibilityPolicy is not ToolVisibilityPolicy
    projector = ActorViewProjector(CompartmentVisibilityPolicy())
    messages = [
        {
            "role": "system",
            "content": "BASE_POLICY",
            "metadata": {
                "namespace": "ns",
                "group_id": "g1",
                "actor_id": "lead",
                "visibility": "coordinator_only",
            },
        },
        {"role": "user", "content": "hello"},
    ]
    with pytest.raises(ContractError, match="instructions"):
        projector.project_messages(
            messages, namespace="ns", group_id="g1", reader_actor_id="alice"
        )
    allowed = projector.project_messages(
        messages,
        namespace="ns",
        group_id="g1",
        reader_actor_id="alice",
        allow_drop_instructions=True,
    )
    assert [m["content"] for m in allowed.messages] == ["hello"]


def test_attached_blackboard_commits_and_rolls_back_with_peer_message(tmp_path: Path) -> None:
    from yanxu_harness.context import put_and_post_peer_message
    from yanxu_harness.tasks import (
        REASON_AWAITING_MESSAGE,
        ActorSpec,
        GroupRecord,
        InputContent,
        InputKind,
        SqliteControlStore,
        TaskAdmission,
        TaskStatus,
    )

    control = SqliteControlStore(tmp_path / "control.db", enable_peer_messaging=True)
    separate_bb = SqliteBlackboardStore(tmp_path / "separate.db")
    attached_bb = SqliteBlackboardStore.attach(control)

    async def scenario():
        try:
            await control.create_group(GroupRecord(group_id="g1", namespace="ns"))
            await control.register_actor(
                ActorSpec(group_id="g1", actor_id="lead", role="coordinator", task_id="t-lead", namespace="ns")
            )
            await control.register_actor(
                ActorSpec(group_id="g1", actor_id="bob", role="worker", task_id="t-bob", namespace="ns")
            )
            await control.admit_task(
                TaskAdmission(
                    namespace="ns",
                    session_id="s1",
                    task_id="t-bob",
                    run_id="r-bob",
                    initial_input=InputContent(kind=InputKind.INITIAL, text="wait"),
                )
            )
            claim = await control.claim_task("t-bob", holder="w0", ttl_seconds=60.0, now=1.0)
            assert claim is not None
            task = await control.read_task("t-bob")
            assert task is not None
            await control.save_task(
                task.transition(TaskStatus.WAITING_MESSAGE, reason=REASON_AWAITING_MESSAGE, at=1.5),
                expected_status=TaskStatus.RUNNING,
            )

            # Separate SQLite DB is loudly refused
            with pytest.raises(ContractError, match="attach"):
                await put_and_post_peer_message(
                    separate_bb,
                    control,
                    namespace="ns",
                    group_id="g1",
                    key="draft",
                    value={"v": 1},
                    from_actor_id="lead",
                    to_actor_ids=("bob",),
                    payload={"text": "bad split"},
                )

            # Attached DB commits blackboard + peer message + wake atomically
            entry, posted = await put_and_post_peer_message(
                attached_bb,
                control,
                namespace="ns",
                group_id="g1",
                key="draft",
                value={"v": 1},
                from_actor_id="lead",
                to_actor_ids=("bob",),
                payload={"text": "ready"},
                now=2.0,
            )
            assert entry.revision == 1
            assert posted.woken_task_ids == ("t-bob",)
            assert (await control.read_task("t-bob")).status is TaskStatus.QUEUED

            # Failure in peer message rolls back the blackboard write in the SAME transaction
            with pytest.raises(ContractError, match="sender"):
                await put_and_post_peer_message(
                    attached_bb,
                    control,
                    namespace="ns",
                    group_id="g1",
                    key="draft",
                    value={"v": 2},
                    expected_revision=1,
                    from_actor_id="unregistered",
                    to_actor_ids=("bob",),
                    payload={"text": "should rollback"},
                    now=3.0,
                )
            still = await attached_bb.get(
                "draft", namespace="ns", group_id="g1", reader_actor_id="lead"
            )
            assert still is not None and still.revision == 1 and still.value == {"v": 1}

            # Closing the attached adapter does NOT close the owning control store
            attached_bb.close()
            assert await control.read_group("ns", "g1") is not None
        finally:
            separate_bb.close()
            control.close()

    run(scenario())
