"""The bounded round driver: one goal, several runs, no second loop.

The driver is deliberately small. It owns three decisions — whether a round may
start, which run id names it, and whether to continue after it — and delegates
everything else to the one ``Harness`` and the one ``GoalService``.

It is **not** a daemon. Nothing here starts a thread, sleeps in the background or
survives the caller. A host that wants to keep a goal moving calls :meth:`drive`
again; every call is bounded by the goal's ``max_rounds`` and by an optional
per-call cap.

A round is one ``Harness.start`` invocation, not one model turn. That keeps the
existing lifecycle, recovery, budget and cancellation semantics authoritative:
the driver never re-implements a tool loop and never writes a second receipt.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Callable, Mapping, Protocol, Sequence, runtime_checkable

from ..core.outcome import RunStatus
from ..errors import ContractError, RunBusy, RunNotFound, RunRequestDrift
from ..runtime.context import Cancellation, Principal, RunContext, RunIdentity
from ..runtime.harness import Harness, RunOutcome, RunRequest
from .types import (
    GOAL_MAX_ROUNDS,
    GoalDriveReport,
    GoalRecord,
    GoalRefused,
    GoalRound,
    GoalRoundOutcome,
    GoalStatus,
    GoalStop,
)

__all__ = [
    "DEFAULT_GOAL_PROMPT",
    "GoalDriver",
    "HarnessRoundLauncher",
    "RoundLauncher",
]

DEFAULT_GOAL_PROMPT = (
    "You are continuing work toward a persistent goal (round {round} of {max_rounds}).\n"
    "Goal: {objective}\n"
    "Rounds already started: {rounds_started}.\n"
    "Continue the work. When the objective is achieved, call update_goal with "
    'action="complete" and a short summary. If the same concrete blocker persists and '
    'you cannot make progress, call update_goal with action="blocked" and a specific '
    "blocked_reason. Do not claim completion without evidence."
)


@runtime_checkable
class RoundLauncher(Protocol):
    """How one round becomes one run, and how its outcome is read back."""

    async def launch(
        self,
        goal: GoalRecord,
        round: int,
        run_id: str,
        *,
        cancellation: Cancellation,
    ) -> GoalRoundOutcome:
        """Start the run for this round and return its observed outcome."""

    async def read_outcome(self, run_id: str) -> GoalRoundOutcome | None:
        """Read a run's outcome, or ``None`` when the store proves it has no such run."""


class GoalDriver:
    """Drive one goal through bounded rounds of the existing harness."""

    def __init__(
        self,
        service: Any,
        launcher: RoundLauncher,
        *,
        run_id_for_round: Callable[[GoalRecord, int], str] | None = None,
        max_rounds: int | None = None,
        should_continue: Callable[[GoalRecord, GoalRoundOutcome], bool] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if service is None:
            raise ContractError("GoalDriver requires a GoalService")
        if launcher is None:
            raise ContractError("GoalDriver requires a RoundLauncher")
        self._service = service
        self._launcher = launcher
        self._run_id_for_round = run_id_for_round or _default_run_id
        self._max_rounds = _check_cap(max_rounds, "max_rounds")
        self._should_continue = should_continue
        self._clock = clock

    async def drive(
        self,
        *,
        namespace: str,
        session_id: str,
        principal: str,
        goal_id: str | None = None,
        cancellation: Cancellation | None = None,
        max_rounds: int | None = None,
    ) -> GoalDriveReport:
        """Advance one goal as far as its bounded rounds and status allow.

        Returns a report for every non-successful stop; it does not raise for a
        failed or suspended run. Configuration and storage errors still raise.
        """
        namespace = _text(namespace, "namespace")
        session_id = _text(session_id, "session_id")
        principal = _text(principal, "principal")
        cancellation = cancellation or Cancellation()
        call_cap = _check_cap(max_rounds, "max_rounds")
        goal = await self._load(namespace, session_id, goal_id)
        if goal is None:
            return GoalDriveReport(goal=None, stop=GoalStop.NO_GOAL)
        settled: list[GoalRound] = []

        # Reconcile a round a previous process started but did not settle.
        if goal.open_run_id is not None:
            outcome = await self._launcher.read_outcome(goal.open_run_id)
            if outcome is None:
                return self._report(
                    goal, GoalStop.ROUND_UNRESOLVED, settled,
                    detail=(
                        f"round {goal.rounds_started} is open but run {goal.open_run_id} "
                        "does not exist; abandon the round explicitly before continuing"
                    ),
                )
            if outcome.status is RunStatus.RUNNING:
                return self._report(
                    goal, GoalStop.ROUND_BUSY, settled,
                    detail=f"run {outcome.run_id} is still running in another driver",
                )
            if outcome.status is RunStatus.SUSPENDED:
                return self._report(
                    goal, GoalStop.RUN_SUSPENDED, settled, last_outcome=outcome,
                    detail="resume the suspended run before driving another round",
                )
            try:
                goal = await self._service.settle_round(
                    namespace,
                    session_id,
                    goal_id=goal.goal_id,
                    round=goal.rounds_started,
                    run_id=outcome.run_id,
                    principal=principal,
                    request_id=f"{goal.goal_id}:round:{goal.rounds_started}:reconcile",
                    outcome=outcome,
                )
            except GoalRefused as exc:
                return self._refusal(goal, exc, settled)
            settled.append(
                await self._round_row(namespace, session_id, goal.goal_id, goal.rounds_started)
            )

        started = 0
        while True:
            terminal = self._status_report(goal, settled)
            if terminal is not None:
                return terminal
            if cancellation.cancelled:
                return self._report(goal, GoalStop.CANCELLED, settled)
            cap = _effective_cap(goal.max_rounds, self._max_rounds, call_cap)
            if goal.rounds_started >= cap:
                return self._report(
                    goal, GoalStop.ROUND_LIMIT, settled,
                    detail=f"goal reached its round limit ({cap})",
                )
            number = goal.rounds_started + 1
            run_id = self._run_id_for_round(goal, number)
            try:
                goal = await self._service.begin_round(
                    namespace,
                    session_id,
                    goal_id=goal.goal_id,
                    expected_version=goal.control_version,
                    principal=principal,
                    request_id=f"{goal.goal_id}:round:{number}:begin",
                    run_id=run_id,
                )
            except GoalRefused as exc:
                return self._refusal(goal, exc, settled)
            try:
                outcome = await self._launcher.launch(
                    goal, number, run_id, cancellation=cancellation
                )
            except RunBusy as exc:
                return self._report(goal, GoalStop.ROUND_BUSY, settled, detail=str(exc))
            except RunRequestDrift as exc:
                return self._report(goal, GoalStop.RUN_DRIFT, settled, detail=str(exc))
            except GoalRefused as exc:
                return self._refusal(goal, exc, settled)
            if outcome.status is RunStatus.SUSPENDED:
                return self._report(
                    goal, GoalStop.RUN_SUSPENDED, settled, last_outcome=outcome,
                    detail="the round suspended; resume the run, then drive again",
                )
            try:
                goal = await self._service.settle_round(
                    namespace,
                    session_id,
                    goal_id=goal.goal_id,
                    round=number,
                    run_id=run_id,
                    principal=principal,
                    request_id=f"{goal.goal_id}:round:{number}:settle",
                    outcome=outcome,
                )
            except GoalRefused as exc:
                return self._refusal(goal, exc, settled)
            started += 1
            settled.append(
                await self._round_row(namespace, session_id, goal.goal_id, number)
            )
            terminal = self._status_report(goal, settled, last_outcome=outcome)
            if terminal is not None:
                return terminal
            if self._should_continue is not None and not self._should_continue(goal, outcome):
                return self._report(
                    goal, GoalStop.HOST_STOPPED, settled, last_outcome=outcome
                )
            run_stop = _run_stop(outcome.status)
            if run_stop is not None:
                return self._report(
                    goal, run_stop, settled, last_outcome=outcome, detail=outcome.detail
                )
            if started > GOAL_MAX_ROUNDS:  # pragma: no cover - cap already bounded
                raise ContractError("goal driver exceeded its hard round bound")

    # -- helpers --------------------------------------------------------

    async def _load(
        self, namespace: str, session_id: str, goal_id: str | None
    ) -> GoalRecord | None:
        if goal_id is None:
            return await self._service.read_live_goal(namespace, session_id)
        snapshot = await self._service.read_goal(namespace, session_id, goal_id=goal_id)
        return None if snapshot is None else snapshot.goal

    async def _round_row(
        self, namespace: str, session_id: str, goal_id: str, number: int
    ) -> GoalRound:
        rows = await self._service.read_rounds(
            namespace, session_id, goal_id=goal_id, limit=number
        )
        for row in rows:
            if row.round == number:
                return row
        raise ContractError(
            f"round {number} of goal {goal_id} settled but cannot be read back"
        )

    def _status_report(
        self,
        goal: GoalRecord,
        settled: Sequence[GoalRound],
        *,
        last_outcome: GoalRoundOutcome | None = None,
    ) -> GoalDriveReport | None:
        mapping = {
            GoalStatus.COMPLETED: GoalStop.GOAL_COMPLETED,
            GoalStatus.BLOCKED: GoalStop.GOAL_BLOCKED,
            GoalStatus.CANCELLED: GoalStop.GOAL_CANCELLED,
            GoalStatus.PAUSED: GoalStop.GOAL_PAUSED,
        }
        stop = mapping.get(goal.status)
        if stop is None:
            return None
        return self._report(goal, stop, settled, last_outcome=last_outcome)

    def _refusal(
        self, goal: GoalRecord, exc: GoalRefused, settled: Sequence[GoalRound]
    ) -> GoalDriveReport:
        mapping = {
            "goal_not_found": GoalStop.NO_GOAL,
            "goal_terminal": GoalStop.GOAL_TERMINAL,
            "round_limit": GoalStop.ROUND_LIMIT,
            "round_open": GoalStop.ROUND_BUSY,
            "round_mismatch": GoalStop.ROUND_BUSY,
            "version_conflict": GoalStop.GOAL_CHANGED,
            "goal_conflict": GoalStop.GOAL_CHANGED,
        }
        stop = mapping.get(exc.reason_code, GoalStop.GOAL_CHANGED)
        return self._report(goal, stop, settled, detail=exc.detail)

    def _report(
        self,
        goal: GoalRecord | None,
        stop: GoalStop,
        rounds: Sequence[GoalRound],
        *,
        detail: str = "",
        last_outcome: GoalRoundOutcome | None = None,
    ) -> GoalDriveReport:
        return GoalDriveReport(
            goal=goal,
            stop=stop,
            detail=detail,
            rounds_started=len(rounds),
            rounds=tuple(rounds),
            last_outcome=last_outcome,
        )


class HarnessRoundLauncher:
    """Turn one goal round into one ``Harness.start`` call.

    The ``Principal`` is supplied by the host once and reused for every round;
    the driver never accepts a principal from a tool argument. Conversation
    messages are host-owned (``messages_for_round``); the harness does not copy
    a transcript into the goal record.
    """

    def __init__(
        self,
        harness: Harness,
        *,
        principal: Principal,
        messages_for_round: Callable[[GoalRecord, int], Sequence[Any]] | None = None,
        prompt_for_round: Callable[[GoalRecord, int], str] | None = None,
        max_turns: int | None = None,
        deadline_seconds: float | None = None,
        services: Any = None,
        labels: Mapping[str, Any] | None = None,
        attempt_id_factory: Callable[[str, int], str] | None = None,
    ) -> None:
        if harness is None:
            raise ContractError("HarnessRoundLauncher requires a Harness")
        if not isinstance(principal, Principal):
            raise ContractError("HarnessRoundLauncher requires a server-established Principal")
        if max_turns is not None and (
            isinstance(max_turns, bool) or not isinstance(max_turns, int) or max_turns <= 0
        ):
            raise ContractError("max_turns must be None or a positive integer")
        if deadline_seconds is not None and deadline_seconds <= 0:
            raise ContractError("deadline_seconds must be positive when set")
        self._harness = harness
        self._principal = principal
        self._messages_for_round = messages_for_round
        self._prompt_for_round = prompt_for_round
        self._max_turns = max_turns
        self._deadline_seconds = deadline_seconds
        self._services = services
        self._labels = dict(labels or {})
        self._attempt_id_factory = attempt_id_factory

    async def launch(
        self,
        goal: GoalRecord,
        round: int,
        run_id: str,
        *,
        cancellation: Cancellation,
    ) -> GoalRoundOutcome:
        identity = RunIdentity(
            namespace=goal.namespace,
            session_id=goal.session_id,
            run_id=run_id,
            attempt_id=self._attempt_id(run_id, round),
        )
        labels = dict(self._labels)
        labels["goal_id"] = goal.goal_id
        labels["goal_round"] = round
        context = RunContext(
            identity=identity,
            principal=self._principal,
            cancellation=cancellation,
            services=self._services,
            labels={"goal_id": goal.goal_id, "goal_round": round},
        )
        request = RunRequest(
            prompt=self._prompt(goal, round),
            messages=tuple(self._messages(goal, round)),
            max_turns=self._max_turns,
            labels=labels,
            deadline_seconds=self._deadline_seconds,
        )
        outcome = await self._harness.start(request, context)
        return _outcome_of(outcome)

    async def read_outcome(self, run_id: str) -> GoalRoundOutcome | None:
        try:
            state = await self._harness.state(run_id)
        except RunNotFound:
            return None
        return GoalRoundOutcome(
            run_id=state.run_id,
            status=state.status,
            stop_code=state.stop_code,
            error_code=state.error_code or "",
            detail=state.detail,
            turns_used=state.turns_used,
        )

    # -- defaults -------------------------------------------------------

    def _messages(self, goal: GoalRecord, round: int) -> Sequence[Any]:
        if self._messages_for_round is None:
            return ()
        return tuple(self._messages_for_round(goal, round))

    def _prompt(self, goal: GoalRecord, round: int) -> str:
        if self._prompt_for_round is not None:
            return self._prompt_for_round(goal, round)
        return DEFAULT_GOAL_PROMPT.format(
            round=round,
            max_rounds=goal.max_rounds,
            objective=goal.objective,
            rounds_started=goal.rounds_started,
        )

    def _attempt_id(self, run_id: str, round: int) -> str:
        if self._attempt_id_factory is not None:
            return self._attempt_id_factory(run_id, round)
        return f"{run_id}.a{uuid.uuid4().hex[:8]}"


def _outcome_of(outcome: RunOutcome) -> GoalRoundOutcome:
    return GoalRoundOutcome(
        run_id=outcome.run_id,
        status=outcome.status,
        stop_code=outcome.stop_code,
        error_code=outcome.error_code or "",
        detail=outcome.detail,
        turns_used=outcome.turns_used,
    )


def _run_stop(status: RunStatus) -> GoalStop | None:
    return {
        RunStatus.FAILED: GoalStop.RUN_FAILED,
        RunStatus.CANCELLED: GoalStop.RUN_CANCELLED,
        RunStatus.REJECTED: GoalStop.RUN_REJECTED,
        RunStatus.USAGE_LIMITED: GoalStop.RUN_USAGE_LIMITED,
    }.get(status)


def _default_run_id(goal: GoalRecord, round: int) -> str:
    return f"{goal.goal_id}.r{round:03d}"


def _check_cap(value: int | None, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ContractError(f"{name} must be None or a positive integer")
    if value > GOAL_MAX_ROUNDS:
        raise ContractError(f"{name} cannot exceed {GOAL_MAX_ROUNDS}")
    return value


def _effective_cap(goal_cap: int, *caps: int | None) -> int:
    values = [goal_cap]
    values.extend(cap for cap in caps if cap is not None)
    return min(values)


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{name} must be a non-empty string")
    return value.strip()
