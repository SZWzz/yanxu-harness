"""Goal values and the pure state machine (G1)."""

from __future__ import annotations

import pytest

from yanxu_harness.core.outcome import RunStatus
from yanxu_harness.errors import VersionRefused
from yanxu_harness.goals import (
    GOAL_MAX_OBJECTIVE_BYTES,
    GoalRecord,
    GoalRefused,
    GoalRound,
    GoalRoundOutcome,
    GoalRoundStatus,
    GoalStatus,
    abandon_round_record,
    apply_goal_action,
    begin_round_record,
    settle_round_record,
)


def record(**overrides) -> GoalRecord:
    values = {
        "namespace": "project-a",
        "session_id": "session-1",
        "goal_id": "goal-1",
        "objective": "finish the report",
        "status": GoalStatus.ACTIVE,
        "control_version": 1,
        "rounds_started": 0,
        "max_rounds": 10,
        "origin": "host",
        "created_by": "author",
        "created_at": 1.0,
        "updated_at": 1.0,
    }
    values.update(overrides)
    return GoalRecord(**values)


def test_objective_is_required_stripped_and_bounded() -> None:
    with pytest.raises(GoalRefused) as missing:
        record(objective="   ")
    assert missing.value.reason_code == "invalid_goal"

    with pytest.raises(GoalRefused):
        record(objective="x" * (GOAL_MAX_OBJECTIVE_BYTES + 1))

    assert record(objective="  finish the report  ").objective == "finish the report"


def test_unknown_status_and_rounds_are_refused() -> None:
    with pytest.raises(GoalRefused):
        record(status="invented")
    with pytest.raises(GoalRefused):
        record(max_rounds=0)
    with pytest.raises(GoalRefused):
        record(control_version=0)


def test_edit_only_applies_to_a_live_goal() -> None:
    edited = apply_goal_action(record(), action="edit", at=2.0, objective="new objective")
    assert edited.objective == "new objective"
    assert edited.control_version == 2
    assert edited.updated_at == 2.0

    with pytest.raises(GoalRefused) as terminal:
        apply_goal_action(
            record(status=GoalStatus.COMPLETED), action="edit", at=2.0, objective="x"
        )
    assert terminal.value.reason_code == "goal_terminal"


def test_pause_resume_and_complete_advance_the_version() -> None:
    paused = apply_goal_action(record(), action="pause", at=2.0)
    assert paused.status is GoalStatus.PAUSED
    resumed = apply_goal_action(paused, action="resume", at=3.0)
    assert resumed.status is GoalStatus.ACTIVE
    completed = apply_goal_action(resumed, action="complete", at=4.0, summary="done")
    assert completed.status is GoalStatus.COMPLETED
    assert completed.summary == "done"
    assert [completed.control_version] == [4]

    with pytest.raises(GoalRefused) as terminal:
        apply_goal_action(completed, action="pause", at=5.0)
    assert terminal.value.reason_code == "goal_terminal"


def test_blocked_requires_a_reason_and_only_a_host_may_resume() -> None:
    with pytest.raises(GoalRefused) as missing:
        apply_goal_action(record(), action="blocked", at=2.0)
    assert missing.value.reason_code == "invalid_goal"

    blocked = apply_goal_action(
        record(), action="blocked", at=2.0, blocked_reason="waiting for the author"
    )
    assert blocked.status is GoalStatus.BLOCKED
    assert blocked.blocked_reason == "waiting for the author"

    with pytest.raises(GoalRefused) as model:
        apply_goal_action(blocked, action="resume", at=3.0, origin="model")
    assert model.value.reason_code == "model_cannot_resume_blocked"

    resumed = apply_goal_action(blocked, action="resume", at=3.0, origin="host")
    assert resumed.status is GoalStatus.ACTIVE
    assert resumed.blocked_reason == ""


def test_cancel_and_extend_are_host_only() -> None:
    for action in ("cancel", "extend"):
        with pytest.raises(GoalRefused) as refused:
            apply_goal_action(record(), action=action, at=2.0, origin="model", max_rounds=20)
        assert refused.value.reason_code == "forbidden_action"

    cancelled = apply_goal_action(record(), action="cancel", at=2.0)
    assert cancelled.status is GoalStatus.CANCELLED
    assert cancelled.terminal

    extended = apply_goal_action(record(), action="extend", at=2.0, max_rounds=25)
    assert extended.max_rounds == 25


def test_begin_round_requires_active_capacity_and_no_open_round() -> None:
    started, round_record = begin_round_record(record(), at=2.0, run_id="run-1")
    assert started.rounds_started == 1
    assert started.open_run_id == "run-1"
    assert started.open_round == 1
    assert round_record.status is GoalRoundStatus.STARTED
    assert round_record.round == 1

    with pytest.raises(GoalRefused) as open_round:
        begin_round_record(started, at=3.0, run_id="run-2")
    assert open_round.value.reason_code == "round_open"

    with pytest.raises(GoalRefused) as terminal:
        begin_round_record(record(status=GoalStatus.PAUSED), at=2.0, run_id="run-1")
    assert terminal.value.reason_code == "invalid_goal"

    exhausted = record(rounds_started=10)
    with pytest.raises(GoalRefused) as limit:
        begin_round_record(exhausted, at=2.0, run_id="run-1")
    assert limit.value.reason_code == "round_limit"


def test_settle_round_clears_the_open_round_and_records_the_run() -> None:
    started, _ = begin_round_record(record(), at=2.0, run_id="run-1")
    outcome = GoalRoundOutcome(
        run_id="run-1", status=RunStatus.COMPLETED, stop_code="assistant_final"
    )
    settled, round_record = settle_round_record(
        started, at=3.0, round=1, outcome=outcome, started_at=2.0
    )
    assert settled.open_run_id is None
    assert settled.rounds_started == 1
    assert settled.control_version == 3
    assert round_record.status is GoalRoundStatus.COMPLETED
    assert round_record.settled_at == 3.0
    assert round_record.stop_code == "assistant_final"


def test_settle_refuses_suspended_or_mismatched_outcomes() -> None:
    started, _ = begin_round_record(record(), at=2.0, run_id="run-1")

    with pytest.raises(GoalRefused) as suspended:
        settle_round_record(
            started,
            at=3.0,
            round=1,
            outcome=GoalRoundOutcome(run_id="run-1", status=RunStatus.SUSPENDED),
            started_at=2.0,
        )
    assert suspended.value.reason_code == "round_mismatch"

    with pytest.raises(GoalRefused) as other_run:
        settle_round_record(
            started,
            at=3.0,
            round=1,
            outcome=GoalRoundOutcome(run_id="run-2", status=RunStatus.COMPLETED),
            started_at=2.0,
        )
    assert other_run.value.reason_code == "round_mismatch"


def test_abandon_round_requires_the_open_run() -> None:
    started, _ = begin_round_record(record(), at=2.0, run_id="run-1")
    cleared, round_record = abandon_round_record(
        started, at=3.0, round=1, run_id="run-1", reason="process died before start", started_at=2.0
    )
    assert cleared.open_run_id is None
    assert round_record.status is GoalRoundStatus.ABANDONED
    assert round_record.detail == "process died before start"

    with pytest.raises(GoalRefused):
        abandon_round_record(
            started, at=3.0, round=1, run_id="run-2", reason="mismatch", started_at=2.0
        )


def test_records_round_trip_and_refuse_unknown_versions() -> None:
    original = record(blocked_reason="x", summary="y", last_run_id="run-0")
    restored = GoalRecord.from_record(original.to_record())
    assert restored == original

    future = dict(original.to_record())
    future["schema_version"] = 99
    with pytest.raises(VersionRefused):
        GoalRecord.from_record(future)

    round_record = GoalRound(
        namespace="project-a",
        session_id="session-1",
        goal_id="goal-1",
        round=1,
        run_id="run-1",
        status=GoalRoundStatus.STARTED,
        started_at=1.0,
    )
    assert GoalRound.from_record(round_record.to_record()) == round_record
    future_round = dict(round_record.to_record())
    future_round["schema_version"] = 99
    with pytest.raises(VersionRefused):
        GoalRound.from_record(future_round)
