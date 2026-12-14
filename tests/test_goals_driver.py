"""GoalDriver: bounded rounds, stop conditions and open-round reconciliation (G5)."""

from __future__ import annotations

import pytest

from yanxu_harness.core.outcome import RunStatus
from yanxu_harness.goals import (
    GoalDriver,
    GoalRefused,
    GoalRoundOutcome,
    GoalService,
    GoalStatus,
    GoalStop,
    MemoryGoalStore,
)
from yanxu_harness.runtime import Cancellation


class FakeLauncher:
    def __init__(self, outcomes=None, *, reader=None, on_launch=None) -> None:
        self.outcomes = dict(outcomes or {})
        self.reader = reader
        self.on_launch = on_launch
        self.calls: list[tuple[str, int, str]] = []

    async def launch(self, goal, round, run_id, *, cancellation):
        self.calls.append((goal.goal_id, round, run_id))
        if self.on_launch is not None:
            await self.on_launch(goal, round, run_id)
        outcome = self.outcomes.get(round)
        if outcome is None:
            outcome = GoalRoundOutcome(run_id=run_id, status=RunStatus.COMPLETED)
        if outcome.run_id != run_id:
            outcome = GoalRoundOutcome(
                run_id=run_id,
                status=outcome.status,
                stop_code=outcome.stop_code,
                error_code=outcome.error_code,
                detail=outcome.detail,
                turns_used=outcome.turns_used,
            )
        return outcome

    async def read_outcome(self, run_id):
        if self.reader is None:
            return None
        return self.reader(run_id)


async def make_service() -> tuple[GoalService, object]:
    service = GoalService(MemoryGoalStore(), clock=lambda: 100.0)
    record = await service.create_goal(
        namespace="project-a",
        session_id="session-1",
        objective="ship the report",
        principal="author",
        request_id="req-create",
        goal_id="goal-1",
        max_rounds=2,
        now=1.0,
    )
    return service, record


async def test_two_rounds_until_the_goal_completes_inside_a_run() -> None:
    service, record = await make_service()

    async def complete(goal, round, run_id):
        if round == 2:
            await service.update_goal(
                "project-a",
                "session-1",
                goal_id=goal.goal_id,
                action="complete",
                summary="shipped",
                expected_version=goal.control_version,
                principal="author",
                request_id="req-complete",
                origin="model",
            )

    launcher = FakeLauncher(on_launch=complete)
    driver = GoalDriver(service, launcher)
    report = await driver.drive(
        namespace="project-a", session_id="session-1", principal="author"
    )
    assert report.stop is GoalStop.GOAL_COMPLETED
    assert report.goal is not None and report.goal.status is GoalStatus.COMPLETED
    assert report.goal.rounds_started == 2
    assert [call[1] for call in launcher.calls] == [1, 2]
    assert launcher.calls[0][2] == "goal-1.r001"
    assert [row.status.value for row in report.rounds] == ["completed", "completed"]


async def test_round_limit_stops_with_the_goal_still_active() -> None:
    service, _ = await make_service()
    launcher = FakeLauncher()
    driver = GoalDriver(service, launcher)
    report = await driver.drive(
        namespace="project-a", session_id="session-1", principal="author"
    )
    assert report.stop is GoalStop.ROUND_LIMIT
    assert report.goal is not None and report.goal.status is GoalStatus.ACTIVE
    assert report.goal.rounds_started == 2
    assert len(launcher.calls) == 2


async def test_failed_run_stops_without_completing_the_goal() -> None:
    service, _ = await make_service()
    launcher = FakeLauncher({1: GoalRoundOutcome(run_id="ignored", status=RunStatus.FAILED)})
    driver = GoalDriver(service, launcher)
    report = await driver.drive(
        namespace="project-a", session_id="session-1", principal="author"
    )
    assert report.stop is GoalStop.RUN_FAILED
    assert report.goal is not None and report.goal.status is GoalStatus.ACTIVE
    assert report.goal.rounds_started == 1
    assert report.goal.open_run_id is None
    assert len(launcher.calls) == 1


async def test_suspended_run_keeps_the_round_open_and_stops() -> None:
    service, _ = await make_service()
    suspended = GoalRoundOutcome(run_id="ignored", status=RunStatus.SUSPENDED)
    launcher = FakeLauncher({1: suspended}, reader=lambda run_id: suspended)
    driver = GoalDriver(service, launcher)
    report = await driver.drive(
        namespace="project-a", session_id="session-1", principal="author"
    )
    assert report.stop is GoalStop.RUN_SUSPENDED
    goal = await service.read_live_goal("project-a", "session-1")
    assert goal is not None
    assert goal.open_run_id is not None
    assert goal.rounds_started == 1

    again = await driver.drive(
        namespace="project-a", session_id="session-1", principal="author"
    )
    assert again.stop is GoalStop.RUN_SUSPENDED
    assert len(launcher.calls) == 1


async def test_an_open_terminal_run_is_reconciled_before_a_new_round() -> None:
    service, _ = await make_service()
    goal = await service.read_live_goal("project-a", "session-1")
    assert goal is not None
    started = await service.begin_round(
        "project-a",
        "session-1",
        goal_id=goal.goal_id,
        expected_version=goal.control_version,
        principal="author",
        request_id="req-begin",
        run_id="run-open",
    )
    assert started.open_run_id == "run-open"

    def reader(run_id: str) -> GoalRoundOutcome:
        assert run_id == "run-open"
        return GoalRoundOutcome(run_id="run-open", status=RunStatus.COMPLETED)

    launcher = FakeLauncher({2: GoalRoundOutcome(run_id="ignored", status=RunStatus.COMPLETED)}, reader=reader)
    driver = GoalDriver(service, launcher)
    report = await driver.drive(
        namespace="project-a", session_id="session-1", principal="author"
    )
    assert report.stop is GoalStop.ROUND_LIMIT
    assert report.goal is not None and report.goal.rounds_started == 2
    assert [call[1] for call in launcher.calls] == [2]


async def test_a_missing_open_run_is_unresolved_and_never_redispatched() -> None:
    service, _ = await make_service()
    goal = await service.read_live_goal("project-a", "session-1")
    assert goal is not None
    await service.begin_round(
        "project-a",
        "session-1",
        goal_id=goal.goal_id,
        expected_version=goal.control_version,
        principal="author",
        request_id="req-begin",
        run_id="run-open",
    )
    launcher = FakeLauncher(reader=lambda _run_id: None)
    driver = GoalDriver(service, launcher)
    report = await driver.drive(
        namespace="project-a", session_id="session-1", principal="author"
    )
    assert report.stop is GoalStop.ROUND_UNRESOLVED
    assert launcher.calls == []
    goal = await service.read_live_goal("project-a", "session-1")
    assert goal is not None and goal.open_run_id == "run-open"

    abandoned = await service.abandon_round(
        "project-a",
        "session-1",
        goal_id=goal.goal_id,
        round=1,
        run_id="run-open",
        expected_version=goal.control_version,
        principal="author",
        request_id="req-abandon",
        reason="the run was never created",
    )
    assert abandoned.open_run_id is None


async def test_a_running_run_is_busy() -> None:
    service, _ = await make_service()
    goal = await service.read_live_goal("project-a", "session-1")
    assert goal is not None
    await service.begin_round(
        "project-a",
        "session-1",
        goal_id=goal.goal_id,
        expected_version=goal.control_version,
        principal="author",
        request_id="req-begin",
        run_id="run-open",
    )
    launcher = FakeLauncher(
        reader=lambda run_id: GoalRoundOutcome(run_id=run_id, status=RunStatus.RUNNING)
    )
    report = await GoalDriver(service, launcher).drive(
        namespace="project-a", session_id="session-1", principal="author"
    )
    assert report.stop is GoalStop.ROUND_BUSY


async def test_cancellation_and_host_stop() -> None:
    service, _ = await make_service()
    cancellation = Cancellation()
    cancellation.cancel("author stopped it")
    report = await GoalDriver(service, FakeLauncher()).drive(
        namespace="project-a",
        session_id="session-1",
        principal="author",
        cancellation=cancellation,
    )
    assert report.stop is GoalStop.CANCELLED

    other_service, _ = await make_service()
    report = await GoalDriver(
        other_service, FakeLauncher(), should_continue=lambda _goal, _outcome: False
    ).drive(namespace="project-a", session_id="session-1", principal="author")
    assert report.stop is GoalStop.HOST_STOPPED


async def test_a_stale_begin_is_reported_as_a_changed_goal() -> None:
    service, _ = await make_service()

    class StaleService:
        def __getattr__(self, name):
            return getattr(service, name)

        async def begin_round(self, *args, **kwargs):
            raise GoalRefused("version_conflict", "another driver moved the goal")

    report = await GoalDriver(StaleService(), FakeLauncher()).drive(
        namespace="project-a", session_id="session-1", principal="author"
    )
    assert report.stop is GoalStop.GOAL_CHANGED
    assert "another driver" in report.detail


async def test_unbounded_cap_is_rejected() -> None:
    service, _ = await make_service()
    with pytest.raises(Exception):
        GoalDriver(service, FakeLauncher(), max_rounds=0)
