"""Goal control operations: one state machine, one durable record, bounded rounds.

The service is the only place that interprets a goal action. Stores persist the
result atomically; tools and tests call this service rather than editing a
record. Every mutation carries a trusted ``principal``, a stable ``request_id``
and an ``expected_version`` where the action is a replacement.

Two rules are worth stating because they are easy to lose:

* **The driver's round is recorded before it is run.** ``begin_round`` commits
  the open round first; a crash then leaves a fact to reconcile instead of a
  mystery.
* **A suspended or running outcome is not a round outcome.** ``settle_round``
  refuses it. The driver keeps the round open and asks the host to resume the
  run, rather than inventing a "failed" round that never failed.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Callable, Sequence

from ..errors import ContractError
from .ports import GoalStore, require_goal_store
from .types import (
    GOAL_DEFAULT_MAX_ROUNDS,
    GOAL_MAX_EVENTS,
    GoalEvent,
    GoalEventDraft,
    GoalRefused,
    GoalRequest,
    GoalRecord,
    GoalRound,
    GoalRoundOutcome,
    GoalSnapshot,
    GoalStatus,
    abandon_round_record,
    apply_goal_action,
    begin_round_record,
    goal_request_digest,
    settle_round_record,
)

__all__ = ["GoalService"]

_ACTION_EVENTS = {
    "edit": "goal_edited",
    "pause": "goal_paused",
    "resume": "goal_resumed",
    "complete": "goal_completed",
    "blocked": "goal_blocked",
    "cancel": "goal_cancelled",
    "extend": "goal_extended",
}

_SETTLE_ATTEMPTS = 3


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GoalRefused("invalid_goal", f"{name} must be a non-empty string")
    return value.strip()


def _version(value: Any, name: str = "expected_version") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise GoalRefused("invalid_goal", f"{name} must be a positive integer")
    return value


class GoalService:
    """Create, read and mutate goals; account their bounded rounds."""

    def __init__(
        self, store: GoalStore, *, clock: Callable[[], float] = time.time
    ) -> None:
        self._store = require_goal_store(store)
        self._clock = clock

    def _at(self, now: float | None) -> float:
        if now is None:
            return float(self._clock())
        if isinstance(now, bool) or not isinstance(now, (int, float)):
            raise GoalRefused("invalid_goal", "now must be a number")
        return float(now)

    # -- reading --------------------------------------------------------

    async def read_goal(
        self,
        namespace: str,
        session_id: str,
        *,
        goal_id: str | None = None,
        rounds: int = 50,
        events: int = GOAL_MAX_EVENTS,
    ) -> GoalSnapshot | None:
        namespace = _text(namespace, "namespace")
        session_id = _text(session_id, "session_id")
        if goal_id is None:
            record = await self._store.read_live_goal(namespace, session_id)
        else:
            record = await self._store.read_goal(namespace, session_id, goal_id)
        if record is None:
            return None
        return GoalSnapshot(
            goal=record,
            rounds=await self._store.read_rounds(
                namespace, session_id, record.goal_id, limit=rounds
            ),
            events=await self._store.read_events(
                namespace, session_id, record.goal_id, limit=events
            ),
        )

    async def read_live_goal(self, namespace: str, session_id: str) -> GoalRecord | None:
        return await self._store.read_live_goal(
            _text(namespace, "namespace"), _text(session_id, "session_id")
        )

    async def read_rounds(
        self,
        namespace: str,
        session_id: str,
        *,
        goal_id: str,
        limit: int = 50,
    ) -> tuple[GoalRound, ...]:
        return await self._store.read_rounds(
            _text(namespace, "namespace"),
            _text(session_id, "session_id"),
            _text(goal_id, "goal_id"),
            limit=limit,
        )

    async def read_events(
        self,
        namespace: str,
        session_id: str,
        *,
        goal_id: str,
        after: int = 0,
        limit: int = GOAL_MAX_EVENTS,
    ) -> tuple[GoalEvent, ...]:
        return await self._store.read_events(
            _text(namespace, "namespace"),
            _text(session_id, "session_id"),
            _text(goal_id, "goal_id"),
            after=after,
            limit=limit,
        )

    # -- creation and control actions ----------------------------------

    async def create_goal(
        self,
        *,
        namespace: str,
        session_id: str,
        objective: str,
        principal: str,
        request_id: str,
        goal_id: str | None = None,
        max_rounds: int | None = None,
        origin: str = "host",
        now: float | None = None,
    ) -> GoalRecord:
        at = self._at(now)
        namespace = _text(namespace, "namespace")
        session_id = _text(session_id, "session_id")
        principal = _text(principal, "principal")
        request_id = _text(request_id, "request_id")
        if origin not in ("host", "model"):
            raise GoalRefused("invalid_goal", f"unknown origin {origin!r}")
        generated = goal_id is None
        goal_id = uuid.uuid4().hex if generated else _text(goal_id, "goal_id")
        record = GoalRecord(
            namespace=namespace,
            session_id=session_id,
            goal_id=goal_id,
            objective=objective,
            status=GoalStatus.ACTIVE,
            control_version=1,
            rounds_started=0,
            max_rounds=GOAL_DEFAULT_MAX_ROUNDS if max_rounds is None else max_rounds,
            origin=origin,
            created_by=principal,
            created_at=at,
            updated_at=at,
        )
        fields: dict[str, Any] = {
            "namespace": namespace,
            "session_id": session_id,
            "objective": record.objective,
            "max_rounds": record.max_rounds,
            "origin": origin,
            "principal": principal,
        }
        if not generated:
            # Only a caller-supplied id is part of the intent; a generated one must
            # not make a retry look like a different mutation.
            fields["goal_id"] = goal_id
        request = GoalRequest(
            request_id=request_id,
            digest=goal_request_digest("create", **fields),
            principal=principal,
            origin=origin,
            at=at,
        )
        event = GoalEventDraft(
            kind="goal_created",
            at=at,
            control_version=1,
            principal=principal,
            origin=origin,
            payload={"max_rounds": record.max_rounds},
        )
        return await self._store.create_goal(record, event=event, request=request)

    async def update_goal(
        self,
        namespace: str,
        session_id: str,
        *,
        action: str,
        expected_version: int,
        principal: str,
        request_id: str,
        goal_id: str | None = None,
        objective: str | None = None,
        summary: str | None = None,
        blocked_reason: str | None = None,
        max_rounds: int | None = None,
        origin: str = "host",
        now: float | None = None,
    ) -> GoalRecord:
        at = self._at(now)
        namespace = _text(namespace, "namespace")
        session_id = _text(session_id, "session_id")
        principal = _text(principal, "principal")
        request_id = _text(request_id, "request_id")
        action = _text(action, "action")
        expected_version = _version(expected_version)
        if action not in _ACTION_EVENTS:
            raise GoalRefused("invalid_goal", f"unknown goal action {action!r}")
        record = await self._resolve(namespace, session_id, goal_id)
        next_record = apply_goal_action(
            record,
            action=action,
            at=at,
            objective=objective,
            summary=summary,
            blocked_reason=blocked_reason,
            max_rounds=max_rounds,
            origin=origin,
        )
        digest = goal_request_digest(
            "update",
            namespace=namespace,
            session_id=session_id,
            goal_id=record.goal_id,
            action=action,
            expected_version=expected_version,
            objective=objective,
            summary=summary,
            blocked_reason=blocked_reason,
            max_rounds=max_rounds,
            origin=origin,
        )
        request = GoalRequest(
            request_id=request_id,
            digest=digest,
            principal=principal,
            origin=origin,
            at=at,
        )
        event = GoalEventDraft(
            kind=_ACTION_EVENTS[action],
            at=at,
            control_version=next_record.control_version,
            principal=principal,
            origin=origin,
            payload={"action": action},
        )
        return await self._store.replace_goal(
            expected_version,
            next_record,
            events=(event,),
            round=None,
            request=request,
        )

    # -- rounds ---------------------------------------------------------

    async def begin_round(
        self,
        namespace: str,
        session_id: str,
        *,
        goal_id: str,
        expected_version: int,
        principal: str,
        request_id: str,
        run_id: str,
        now: float | None = None,
    ) -> GoalRecord:
        at = self._at(now)
        namespace = _text(namespace, "namespace")
        session_id = _text(session_id, "session_id")
        principal = _text(principal, "principal")
        request_id = _text(request_id, "request_id")
        goal_id = _text(goal_id, "goal_id")
        run_id = _text(run_id, "run_id")
        expected_version = _version(expected_version)
        record = await self._resolve(namespace, session_id, goal_id)
        next_record, round_record = begin_round_record(record, at=at, run_id=run_id)
        request = GoalRequest(
            request_id=request_id,
            digest=goal_request_digest(
                "begin_round",
                namespace=namespace,
                session_id=session_id,
                goal_id=goal_id,
                expected_version=expected_version,
                run_id=run_id,
            ),
            principal=principal,
            origin="host",
            at=at,
        )
        event = GoalEventDraft(
            kind="round_started",
            at=at,
            control_version=next_record.control_version,
            principal=principal,
            origin="host",
            payload={"round": round_record.round, "run_id": run_id},
        )
        return await self._store.replace_goal(
            expected_version,
            next_record,
            events=(event,),
            round=round_record,
            request=request,
        )

    async def settle_round(
        self,
        namespace: str,
        session_id: str,
        *,
        goal_id: str,
        round: int,
        run_id: str,
        principal: str,
        request_id: str,
        outcome: GoalRoundOutcome,
        now: float | None = None,
    ) -> GoalRecord:
        at = self._at(now)
        namespace = _text(namespace, "namespace")
        session_id = _text(session_id, "session_id")
        principal = _text(principal, "principal")
        request_id = _text(request_id, "request_id")
        goal_id = _text(goal_id, "goal_id")
        run_id = _text(run_id, "run_id")
        if not isinstance(round, int) or isinstance(round, bool) or round <= 0:
            raise GoalRefused("invalid_goal", "round must be a positive integer")
        if run_id != outcome.run_id:
            raise GoalRefused(
                "round_mismatch",
                f"run {run_id} does not match outcome run {outcome.run_id}",
            )
        digest = goal_request_digest(
            "settle_round",
            namespace=namespace,
            session_id=session_id,
            goal_id=goal_id,
            round=round,
            run_id=run_id,
            status=outcome.status.value,
            stop_code=outcome.stop_code,
            error_code=outcome.error_code,
        )
        request = GoalRequest(
            request_id=request_id,
            digest=digest,
            principal=principal,
            origin="host",
            at=at,
        )
        for _attempt in range(_SETTLE_ATTEMPTS):
            record = await self._resolve(namespace, session_id, goal_id)
            rounds = await self._store.read_rounds(
                namespace, session_id, goal_id, limit=max(round, 1)
            )
            existing = self._round_number(rounds, round)
            if existing is not None and existing.status.value != "started":
                if existing.run_id == run_id and existing.status.value == outcome.status.value:
                    # A retried settle after the fact is the same fact, not a conflict.
                    return record
                raise GoalRefused(
                    "round_mismatch",
                    f"round {round} is already settled as {existing.status.value} "
                    f"by run {existing.run_id}",
                )
            if existing is None:
                raise GoalRefused(
                    "round_mismatch", f"round {round} has not been started"
                )
            try:
                next_record, round_record = settle_round_record(
                    record,
                    at=at,
                    round=round,
                    outcome=outcome,
                    started_at=existing.started_at,
                )
            except GoalRefused:
                raise
            event = GoalEventDraft(
                kind="round_settled",
                at=at,
                control_version=next_record.control_version,
                principal=principal,
                origin="host",
                payload={
                    "round": round,
                    "run_id": run_id,
                    "status": outcome.status.value,
                },
            )
            try:
                return await self._store.replace_goal(
                    record.control_version,
                    next_record,
                    events=(event,),
                    round=round_record,
                    request=request,
                )
            except GoalRefused as exc:
                if exc.reason_code != "version_conflict":
                    raise
                continue
        raise GoalRefused(
            "version_conflict",
            f"goal {goal_id} changed while round {round} was being settled",
        )

    async def abandon_round(
        self,
        namespace: str,
        session_id: str,
        *,
        goal_id: str,
        round: int,
        run_id: str,
        expected_version: int,
        principal: str,
        request_id: str,
        reason: str,
        now: float | None = None,
    ) -> GoalRecord:
        at = self._at(now)
        namespace = _text(namespace, "namespace")
        session_id = _text(session_id, "session_id")
        principal = _text(principal, "principal")
        request_id = _text(request_id, "request_id")
        goal_id = _text(goal_id, "goal_id")
        run_id = _text(run_id, "run_id")
        expected_version = _version(expected_version)
        digest = goal_request_digest(
            "abandon_round",
            namespace=namespace,
            session_id=session_id,
            goal_id=goal_id,
            round=round,
            run_id=run_id,
            expected_version=expected_version,
            reason=reason,
        )
        request = GoalRequest(
            request_id=request_id,
            digest=digest,
            principal=principal,
            origin="host",
            at=at,
        )
        record = await self._resolve(namespace, session_id, goal_id)
        rounds = await self._store.read_rounds(namespace, session_id, goal_id, limit=round)
        existing = self._round_number(rounds, round)
        if existing is not None and existing.status.value != "started":
            if existing.run_id == run_id and existing.status.value == "abandoned":
                return record
            raise GoalRefused(
                "round_mismatch",
                f"round {round} is already settled as {existing.status.value} "
                f"by run {existing.run_id}",
            )
        if existing is None:
            raise GoalRefused("round_mismatch", f"round {round} has not been started")
        next_record, round_record = abandon_round_record(
            record,
            at=at,
            round=round,
            run_id=run_id,
            reason=reason,
            started_at=existing.started_at,
        )
        event = GoalEventDraft(
            kind="round_abandoned",
            at=at,
            control_version=next_record.control_version,
            principal=principal,
            origin="host",
            payload={"round": round, "run_id": run_id},
        )
        return await self._store.replace_goal(
            expected_version,
            next_record,
            events=(event,),
            round=round_record,
            request=request,
        )

    # -- helpers --------------------------------------------------------

    async def _resolve(
        self, namespace: str, session_id: str, goal_id: str | None
    ) -> GoalRecord:
        if goal_id is None:
            record = await self._store.read_live_goal(namespace, session_id)
            if record is None:
                raise GoalRefused(
                    "goal_not_found", f"session {session_id} has no live goal"
                )
            return record
        record = await self._store.read_goal(namespace, session_id, _text(goal_id, "goal_id"))
        if record is None:
            raise GoalRefused("goal_not_found", f"goal {goal_id} does not exist")
        return record

    @staticmethod
    def _round_number(rounds: Sequence[GoalRound], number: int) -> GoalRound | None:
        for item in rounds:
            if item.round == number:
                return item
        return None
