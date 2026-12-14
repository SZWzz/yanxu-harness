"""The goal store contract, exercised against both reference backends (G2)."""

from __future__ import annotations

import asyncio
import sqlite3

import pytest

from yanxu_harness.core.outcome import RunStatus
from yanxu_harness.errors import ContractError, VersionRefused
from yanxu_harness.goals import (
    GoalEventDraft,
    GoalRecord,
    GoalRefused,
    GoalRequest,
    GoalRound,
    GoalRoundOutcome,
    GoalRoundStatus,
    GoalStatus,
    MemoryGoalStore,
    SqliteGoalStore,
    abandon_round_record,
    begin_round_record,
    goal_request_digest,
    settle_round_record,
)


def make_goal(
    *,
    namespace: str = "project-a",
    session_id: str = "session-1",
    goal_id: str = "goal-1",
    status: GoalStatus = GoalStatus.ACTIVE,
    control_version: int = 1,
    rounds_started: int = 0,
    max_rounds: int = 10,
) -> GoalRecord:
    return GoalRecord(
        namespace=namespace,
        session_id=session_id,
        goal_id=goal_id,
        objective="finish the report",
        status=status,
        control_version=control_version,
        rounds_started=rounds_started,
        max_rounds=max_rounds,
        origin="host",
        created_by="author",
        created_at=1.0,
        updated_at=1.0,
    )


def make_request(
    request_id: str,
    action: str,
    *,
    goal_id: str = "goal-1",
    at: float = 1.0,
    principal: str = "author",
    **fields,
) -> GoalRequest:
    namespace = fields.pop("namespace", "project-a")
    session_id = fields.pop("session_id", "session-1")
    digest = goal_request_digest(
        action,
        namespace=namespace,
        session_id=session_id,
        goal_id=goal_id,
        **fields,
    )
    return GoalRequest(
        request_id=request_id,
        digest=digest,
        principal=principal,
        origin="host",
        at=at,
    )


def make_event(record: GoalRecord, kind: str = "goal_created", at: float = 1.0) -> GoalEventDraft:
    return GoalEventDraft(
        kind=kind,
        at=at,
        control_version=record.control_version,
        principal="author",
        origin="host",
        payload={"status": record.status.value},
    )


@pytest.fixture(params=["memory", "sqlite"])
def store(request, tmp_path):
    if request.param == "memory":
        yield MemoryGoalStore()
        return
    instance = SqliteGoalStore(tmp_path / "goals.sqlite3")
    yield instance
    instance.close()


async def test_create_read_and_one_live_goal(store) -> None:
    record = make_goal()
    created = await store.create_goal(
        record, event=make_event(record), request=make_request("req-create", "create")
    )
    assert created == record
    assert await store.read_goal("project-a", "session-1", "goal-1") == record
    assert await store.read_live_goal("project-a", "session-1") == record

    other = make_goal(goal_id="goal-2")
    with pytest.raises(GoalRefused) as conflict:
        await store.create_goal(
            other, event=make_event(other), request=make_request("req-create-2", "create")
        )
    assert conflict.value.reason_code == "goal_conflict"


async def test_create_is_idempotent_by_request_and_digest(store) -> None:
    record = make_goal()
    request = make_request("req-create", "create")
    first = await store.create_goal(record, event=make_event(record), request=request)
    again = await store.create_goal(record, event=make_event(record), request=request)
    assert again == first

    conflicting = make_request("req-create", "create", namespace="project-b")
    with pytest.raises(GoalRefused) as conflict:
        await store.create_goal(record, event=make_event(record), request=conflicting)
    assert conflict.value.reason_code == "request_id_conflict"


async def test_replace_uses_cas_and_replays_requests(store) -> None:
    record = make_goal()
    await store.create_goal(
        record, event=make_event(record), request=make_request("req-create", "create")
    )
    edited = GoalRecord.from_record(
        {**record.to_record(), "objective": "new", "control_version": 2}
    )
    request = make_request("req-edit", "update")
    stored = await store.replace_goal(
        record.control_version,
        edited,
        events=(make_event(edited, "goal_edited"),),
        round=None,
        request=request,
    )
    assert stored.objective == "new"

    # A stale CAS is a conflict, not a silent overwrite.
    with pytest.raises(GoalRefused) as stale:
        await store.replace_goal(
            record.control_version,
            GoalRecord.from_record({**edited.to_record(), "control_version": 3}),
            events=(),
            round=None,
            request=make_request("req-edit-2", "update"),
        )
    assert stale.value.reason_code == "version_conflict"

    # The same request replays even though the stored version has moved.
    replay = await store.replace_goal(
        record.control_version, edited, events=(), round=None, request=request
    )
    assert replay == stored


async def test_rounds_begin_settle_and_mismatch(store) -> None:
    record = make_goal()
    await store.create_goal(
        record, event=make_event(record), request=make_request("req-create", "create")
    )
    started, round_row = begin_round_record(record, at=2.0, run_id="run-1")
    stored = await store.replace_goal(
        record.control_version,
        started,
        events=(make_event(started, "round_started", at=2.0),),
        round=round_row,
        request=make_request("req-begin", "begin_round", run_id="run-1"),
    )
    assert stored.open_run_id == "run-1"
    rounds = await store.read_rounds("project-a", "session-1", "goal-1")
    assert rounds[0].status is GoalRoundStatus.STARTED

    settled, settled_row = settle_round_record(
        started,
        at=3.0,
        round=1,
        outcome=GoalRoundOutcome(
            run_id="run-1", status=RunStatus.COMPLETED, stop_code="assistant_final"
        ),
        started_at=2.0,
    )
    settle_request = make_request(
        "req-settle",
        "settle_round",
        round=1,
        run_id="run-1",
        status="completed",
        stop_code="assistant_final",
        error_code="",
    )
    await store.replace_goal(
        started.control_version,
        settled,
        events=(make_event(settled, "round_settled", at=3.0),),
        round=settled_row,
        request=settle_request,
    )
    rounds = await store.read_rounds("project-a", "session-1", "goal-1")
    assert rounds[0].status is GoalRoundStatus.COMPLETED
    assert rounds[0].settled_at == 3.0

    # A second outcome for the same round, under a different request, is refused.
    with pytest.raises(GoalRefused) as mismatch:
        await store.replace_goal(
            settled.control_version,
            GoalRecord.from_record({**settled.to_record(), "control_version": 4}),
            events=(),
            round=GoalRound(
                namespace="project-a",
                session_id="session-1",
                goal_id="goal-1",
                round=1,
                run_id="run-1",
                status=GoalRoundStatus.COMPLETED,
                started_at=2.0,
                settled_at=4.0,
            ),
            request=make_request(
                "req-settle-2",
                "settle_round",
                round=1,
                run_id="run-1",
                status="completed",
                stop_code="assistant_final",
                error_code="",
            ),
        )
    assert mismatch.value.reason_code == "round_mismatch"


async def test_abandon_round_requires_the_open_run(store) -> None:
    record = make_goal()
    await store.create_goal(
        record, event=make_event(record), request=make_request("req-create", "create")
    )
    started, round_row = begin_round_record(record, at=2.0, run_id="run-1")
    await store.replace_goal(
        record.control_version,
        started,
        events=(),
        round=round_row,
        request=make_request("req-begin", "begin_round", run_id="run-1"),
    )
    cleared, abandoned = abandon_round_record(
        started, at=3.0, round=1, run_id="run-1", reason="no run was created", started_at=2.0
    )
    await store.replace_goal(
        started.control_version,
        cleared,
        events=(),
        round=abandoned,
        request=make_request("req-abandon", "abandon_round", round=1, run_id="run-1"),
    )
    assert (await store.read_rounds("project-a", "session-1", "goal-1"))[0].status is (
        GoalRoundStatus.ABANDONED
    )


async def test_events_are_sequenced_and_audited(store) -> None:
    record = make_goal()
    await store.create_goal(
        record, event=make_event(record), request=make_request("req-create", "create")
    )
    edited = GoalRecord.from_record(
        {**record.to_record(), "objective": "new", "control_version": 2}
    )
    await store.replace_goal(
        record.control_version,
        edited,
        events=(make_event(edited, "goal_edited", at=2.0),),
        round=None,
        request=make_request("req-edit", "update"),
    )
    events = await store.read_events("project-a", "session-1", "goal-1")
    assert [item.sequence for item in events] == [1, 2]
    assert events[0].kind == "goal_created"
    assert events[1].kind == "goal_edited"
    assert events[1].control_version == 2
    assert events[1].principal == "author"
    assert events[1].origin == "host"


async def test_concurrent_creation_lets_exactly_one_live_goal_win(store) -> None:
    first = make_goal(goal_id="goal-a")
    second = make_goal(goal_id="goal-b")

    async def create(record: GoalRecord, request_id: str):
        try:
            return await store.create_goal(
                record,
                event=make_event(record),
                request=make_request(request_id, "create", goal_id=record.goal_id),
            )
        except GoalRefused as exc:
            return exc

    results = await asyncio.gather(
        create(first, "req-a"), create(second, "req-b")
    )
    winners = [item for item in results if isinstance(item, GoalRecord)]
    losers = [item for item in results if isinstance(item, GoalRefused)]
    assert len(winners) == 1
    assert len(losers) == 1
    assert losers[0].reason_code == "goal_conflict"


def test_sqlite_read_only_refuses_writes_and_does_not_create(tmp_path) -> None:
    path = tmp_path / "goals.sqlite3"
    with SqliteGoalStore(path) as writer:
        record = make_goal()
        asyncio.run(
            writer.create_goal(
                record,
                event=make_event(record),
                request=make_request("req-create", "create"),
            )
        )

    missing = tmp_path / "missing.sqlite3"
    with pytest.raises(ContractError):
        SqliteGoalStore(missing, read_only=True)
    assert not missing.exists()

    with SqliteGoalStore(path, read_only=True) as reader:
        assert asyncio.run(reader.read_goal("project-a", "session-1", "goal-1")) is not None
        with pytest.raises(ContractError):
            asyncio.run(
                reader.create_goal(
                    make_goal(goal_id="goal-2"),
                    event=make_event(make_goal(goal_id="goal-2")),
                    request=make_request("req-2", "create", goal_id="goal-2"),
                )
            )


def test_sqlite_unknown_schema_version_is_refused(tmp_path) -> None:
    path = tmp_path / "goals.sqlite3"
    SqliteGoalStore(path).close()
    connection = sqlite3.connect(path)
    connection.execute("UPDATE goal_meta SET value = '99' WHERE key = 'schema_version'")
    connection.commit()
    connection.close()
    with pytest.raises(VersionRefused):
        SqliteGoalStore(path)
    with pytest.raises(VersionRefused):
        SqliteGoalStore(path, read_only=True)
