"""GoalService: creation, control actions and durable round accounting (G3)."""

from __future__ import annotations

import pytest

from yanxu_harness.core.outcome import RunStatus
from yanxu_harness.goals import (
    GoalRefused,
    GoalRoundOutcome,
    GoalRoundStatus,
    GoalService,
    GoalStatus,
    MemoryGoalStore,
)


def service() -> GoalService:
    return GoalService(MemoryGoalStore(), clock=lambda: 100.0)


async def create(service: GoalService, **overrides):
    values = {
        "namespace": "project-a",
        "session_id": "session-1",
        "objective": "finish the report",
        "principal": "author",
        "request_id": "req-create",
        "goal_id": "goal-1",
        "now": 1.0,
    }
    values.update(overrides)
    return await service.create_goal(**values)


async def test_create_read_and_snapshot() -> None:
    svc = service()
    record = await create(svc)
    assert record.status is GoalStatus.ACTIVE
    snapshot = await svc.read_goal("project-a", "session-1")
    assert snapshot is not None
    assert snapshot.goal == record
    assert [event.kind for event in snapshot.events] == ["goal_created"]
    assert await svc.read_live_goal("project-a", "session-1") == record


async def test_create_replays_the_same_request_and_generated_id() -> None:
    svc = service()
    first = await create(svc, goal_id=None)
    again = await create(svc, goal_id=None, now=2.0)
    assert again.goal_id == first.goal_id
    assert again.created_at == first.created_at


async def test_only_one_live_goal_per_session() -> None:
    svc = service()
    await create(svc)
    with pytest.raises(GoalRefused) as conflict:
        await create(svc, request_id="req-create-2", goal_id="goal-2", now=2.0)
    assert conflict.value.reason_code == "goal_conflict"


async def test_edit_and_complete_advance_the_control_version() -> None:
    svc = service()
    record = await create(svc)
    edited = await svc.update_goal(
        "project-a",
        "session-1",
        action="edit",
        objective="finish the appendix",
        expected_version=record.control_version,
        principal="author",
        request_id="req-edit",
        now=2.0,
    )
    assert edited.objective == "finish the appendix"
    assert edited.control_version == 2

    completed = await svc.update_goal(
        "project-a",
        "session-1",
        action="complete",
        summary="appendix shipped",
        expected_version=edited.control_version,
        principal="author",
        request_id="req-complete",
        now=3.0,
    )
    assert completed.status is GoalStatus.COMPLETED
    assert completed.summary == "appendix shipped"
    assert await svc.read_live_goal("project-a", "session-1") is None


async def test_a_stale_expected_version_is_a_conflict() -> None:
    svc = service()
    record = await create(svc)
    await svc.update_goal(
        "project-a",
        "session-1",
        action="edit",
        objective="one",
        expected_version=record.control_version,
        principal="author",
        request_id="req-edit",
    )
    with pytest.raises(GoalRefused) as stale:
        await svc.update_goal(
            "project-a",
            "session-1",
            action="edit",
            objective="two",
            expected_version=record.control_version,
            principal="author",
            request_id="req-edit-2",
        )
    assert stale.value.reason_code == "version_conflict"


async def test_blocked_requires_a_reason_and_only_host_resumes() -> None:
    svc = service()
    record = await create(svc)
    with pytest.raises(GoalRefused) as missing:
        await svc.update_goal(
            "project-a",
            "session-1",
            action="blocked",
            expected_version=record.control_version,
            principal="author",
            request_id="req-blocked",
            origin="model",
        )
    assert missing.value.reason_code == "invalid_goal"

    blocked = await svc.update_goal(
        "project-a",
        "session-1",
        action="blocked",
        blocked_reason="waiting for the author",
        expected_version=record.control_version,
        principal="author",
        request_id="req-blocked",
        origin="model",
    )
    assert blocked.status is GoalStatus.BLOCKED

    with pytest.raises(GoalRefused) as model:
        await svc.update_goal(
            "project-a",
            "session-1",
            goal_id=blocked.goal_id,
            action="resume",
            expected_version=blocked.control_version,
            principal="author",
            request_id="req-resume-model",
            origin="model",
        )
    assert model.value.reason_code == "model_cannot_resume_blocked"

    resumed = await svc.update_goal(
        "project-a",
        "session-1",
        goal_id=blocked.goal_id,
        action="resume",
        expected_version=blocked.control_version,
        principal="author",
        request_id="req-resume-host",
        origin="host",
    )
    assert resumed.status is GoalStatus.ACTIVE


async def test_cancel_is_host_only_and_terminal() -> None:
    svc = service()
    record = await create(svc)
    with pytest.raises(GoalRefused) as model:
        await svc.update_goal(
            "project-a",
            "session-1",
            action="cancel",
            expected_version=record.control_version,
            principal="author",
            request_id="req-cancel",
            origin="model",
        )
    assert model.value.reason_code == "forbidden_action"

    cancelled = await svc.update_goal(
        "project-a",
        "session-1",
        action="cancel",
        expected_version=record.control_version,
        principal="author",
        request_id="req-cancel",
        origin="host",
    )
    assert cancelled.status is GoalStatus.CANCELLED
    with pytest.raises(GoalRefused) as terminal:
        await svc.update_goal(
            "project-a",
            "session-1",
            goal_id=cancelled.goal_id,
            action="edit",
            objective="again",
            expected_version=cancelled.control_version,
            principal="author",
            request_id="req-edit",
        )
    assert terminal.value.reason_code == "goal_terminal"


async def test_rounds_are_recorded_before_the_run_and_settled_once() -> None:
    svc = service()
    record = await create(svc)
    started = await svc.begin_round(
        "project-a",
        "session-1",
        goal_id=record.goal_id,
        expected_version=record.control_version,
        principal="author",
        request_id="req-begin",
        run_id="run-1",
        now=2.0,
    )
    assert started.rounds_started == 1
    assert started.open_run_id == "run-1"

    with pytest.raises(GoalRefused) as open_round:
        await svc.begin_round(
            "project-a",
            "session-1",
            goal_id=record.goal_id,
            expected_version=started.control_version,
            principal="author",
            request_id="req-begin-2",
            run_id="run-2",
            now=3.0,
        )
    assert open_round.value.reason_code == "round_open"

    with pytest.raises(GoalRefused) as suspended:
        await svc.settle_round(
            "project-a",
            "session-1",
            goal_id=record.goal_id,
            round=1,
            run_id="run-1",
            principal="author",
            request_id="req-settle",
            outcome=GoalRoundOutcome(run_id="run-1", status=RunStatus.SUSPENDED),
            now=3.0,
        )
    assert suspended.value.reason_code == "round_mismatch"

    settled = await svc.settle_round(
        "project-a",
        "session-1",
        goal_id=record.goal_id,
        round=1,
        run_id="run-1",
        principal="author",
        request_id="req-settle",
        outcome=GoalRoundOutcome(run_id="run-1", status=RunStatus.COMPLETED),
        now=3.0,
    )
    assert settled.open_run_id is None
    assert settled.rounds_started == 1
    rounds = await svc.read_rounds("project-a", "session-1", goal_id=record.goal_id)
    assert rounds[0].status is GoalRoundStatus.COMPLETED

    # The same fact again is a replay, not a new round.
    replay = await svc.settle_round(
        "project-a",
        "session-1",
        goal_id=record.goal_id,
        round=1,
        run_id="run-1",
        principal="author",
        request_id="req-settle",
        outcome=GoalRoundOutcome(run_id="run-1", status=RunStatus.COMPLETED),
        now=4.0,
    )
    assert replay == settled


async def test_max_rounds_stops_new_rounds_until_extended() -> None:
    svc = service()
    record = await create(svc, max_rounds=1)
    started = await svc.begin_round(
        "project-a",
        "session-1",
        goal_id=record.goal_id,
        expected_version=record.control_version,
        principal="author",
        request_id="req-begin",
        run_id="run-1",
    )
    settled = await svc.settle_round(
        "project-a",
        "session-1",
        goal_id=record.goal_id,
        round=1,
        run_id="run-1",
        principal="author",
        request_id="req-settle",
        outcome=GoalRoundOutcome(run_id="run-1", status=RunStatus.COMPLETED),
    )
    assert settled.rounds_started == 1
    with pytest.raises(GoalRefused) as limit:
        await svc.begin_round(
            "project-a",
            "session-1",
            goal_id=record.goal_id,
            expected_version=settled.control_version,
            principal="author",
            request_id="req-begin-2",
            run_id="run-2",
        )
    assert limit.value.reason_code == "round_limit"

    extended = await svc.update_goal(
        "project-a",
        "session-1",
        action="extend",
        max_rounds=2,
        expected_version=settled.control_version,
        principal="author",
        request_id="req-extend",
        origin="host",
    )
    await svc.begin_round(
        "project-a",
        "session-1",
        goal_id=record.goal_id,
        expected_version=extended.control_version,
        principal="author",
        request_id="req-begin-3",
        run_id="run-2",
    )


async def test_abandon_round_requires_an_open_round() -> None:
    svc = service()
    record = await create(svc)
    started = await svc.begin_round(
        "project-a",
        "session-1",
        goal_id=record.goal_id,
        expected_version=record.control_version,
        principal="author",
        request_id="req-begin",
        run_id="run-1",
        now=2.0,
    )
    cleared = await svc.abandon_round(
        "project-a",
        "session-1",
        goal_id=record.goal_id,
        round=1,
        run_id="run-1",
        expected_version=started.control_version,
        principal="author",
        request_id="req-abandon",
        reason="process died before the run existed",
        now=3.0,
    )
    assert cleared.open_run_id is None
    rounds = await svc.read_rounds("project-a", "session-1", goal_id=record.goal_id)
    assert rounds[0].status is GoalRoundStatus.ABANDONED

    with pytest.raises(GoalRefused):
        await svc.abandon_round(
            "project-a",
            "session-1",
            goal_id=record.goal_id,
            round=1,
            run_id="run-2",
            expected_version=cleared.control_version,
            principal="author",
            request_id="req-abandon-2",
            reason="mismatch",
        )
