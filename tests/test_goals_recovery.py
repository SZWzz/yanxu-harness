"""Goal recovery across a real process exit (G5)."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

from package_paths import source_root

from yanxu_harness.core.outcome import RunStatus
from yanxu_harness.goals import (
    GoalDriver,
    GoalRoundOutcome,
    GoalService,
    GoalStop,
    SqliteGoalStore,
)

ROOT = Path(__file__).resolve().parents[1]

CHILD = textwrap.dedent(
    """
    import asyncio
    import os
    import sys

    from yanxu_harness.goals import GoalService, SqliteGoalStore


    async def main() -> None:
        store = SqliteGoalStore(sys.argv[1])
        service = GoalService(store)
        record = await service.create_goal(
            namespace="project-a",
            session_id="session-1",
            objective="survive a crash",
            principal="author",
            request_id="create",
            goal_id="goal-1",
            max_rounds=2,
        )
        await service.begin_round(
            "project-a",
            "session-1",
            goal_id=record.goal_id,
            expected_version=record.control_version,
            principal="author",
            request_id="begin",
            run_id="goal-1.r001",
        )
        print("prepared", flush=True)
        os._exit(9)


    asyncio.run(main())
    """
)


class Launcher:
    def __init__(self, *, reader=None) -> None:
        self.reader = reader
        self.calls: list[int] = []

    async def launch(self, goal, round, run_id, *, cancellation):
        self.calls.append(round)
        return GoalRoundOutcome(run_id=run_id, status=RunStatus.COMPLETED)

    async def read_outcome(self, run_id):
        return None if self.reader is None else self.reader(run_id)


def _child(db: Path) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(source_root()) + (
        os.pathsep + existing if existing else ""
    )
    return subprocess.run(
        [sys.executable, "-c", CHILD, str(db)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        env=env,
        check=False,
    )


async def test_begin_round_survives_a_real_process_exit_and_is_not_redispatched(
    tmp_path: Path,
) -> None:
    db = tmp_path / "goals.sqlite3"
    crashed = _child(db)
    assert crashed.returncode == 9, crashed.stdout + crashed.stderr
    assert "prepared" in crashed.stdout

    store = SqliteGoalStore(db)
    try:
        service = GoalService(store)
        goal = await service.read_live_goal("project-a", "session-1")
        assert goal is not None
        assert goal.open_run_id == "goal-1.r001"
        assert goal.rounds_started == 1

        launcher = Launcher(reader=lambda _run_id: None)
        report = await GoalDriver(service, launcher).drive(
            namespace="project-a", session_id="session-1", principal="author"
        )
        assert report.stop is GoalStop.ROUND_UNRESOLVED
        assert launcher.calls == []
        assert (await service.read_live_goal("project-a", "session-1")).open_run_id == (
            "goal-1.r001"
        )

        goal = await service.read_live_goal("project-a", "session-1")
        assert goal is not None
        abandoned = await service.abandon_round(
            "project-a",
            "session-1",
            goal_id=goal.goal_id,
            round=1,
            run_id="goal-1.r001",
            expected_version=goal.control_version,
            principal="author",
            request_id="abandon",
            reason="the run was never created before the process exited",
        )
        assert abandoned.open_run_id is None

        launcher = Launcher()
        report = await GoalDriver(service, launcher).drive(
            namespace="project-a", session_id="session-1", principal="author"
        )
        assert report.stop is GoalStop.ROUND_LIMIT
        assert launcher.calls == [2]
        final = await service.read_live_goal("project-a", "session-1")
        assert final is not None and final.rounds_started == 2
    finally:
        store.close()
