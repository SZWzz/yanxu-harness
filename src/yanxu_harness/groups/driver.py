"""Single-transaction driver coordinating a topology, circuit breaker, and PeerMailbox.

``GroupDriver`` never spawns background threads and never creates a second model/tool loop.
Each ``step(...)`` computes one pure topology transition, checks the durable
``TurnCircuitBreaker``, appends the turn record and optional ``HandoffReceipt``, and wakes
targeted actors through the existing ``PeerMessagingStore`` / ``LocalWorker`` path.

When using ``SqliteGroupStore``, the store **must** be attached to the exact same
``SqliteControlStore`` via :meth:`SqliteGroupStore.attach` so the snapshot, turn record,
handoff receipt, peer message, outbox notice, and ``WAITING_MESSAGE -> QUEUED`` wake all
commit in **one** ``BEGIN IMMEDIATE`` transaction.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..errors import ContractError
from ..tasks.ports import require_peer_messaging
from ..tasks.types import GroupStatus, MessageVisibility, TaskStatus
from ..versioning import fingerprint
from .ports import GroupStore, require_group_store
from .storage import SqliteGroupStore
from .topologies import CoordinationTopology
from .types import (
    GroupSnapshot,
    GroupTurnRecord,
    HandoffReceipt,
    RoutingDecision,
    TopologyStep,
    TurnCircuitBreaker,
    TurnOutcome,
)

__all__ = ["GroupDriver", "GroupStepResult"]


@dataclass(frozen=True)
class GroupStepResult:
    """Committed outcome of one ``GroupDriver.step`` call."""

    snapshot: GroupSnapshot
    step: TopologyStep
    turn: GroupTurnRecord
    handoff: HandoffReceipt | None = None
    woken_task_ids: tuple[str, ...] = ()
    breaker_tripped: bool = False


class GroupDriver:
    """Step-wise coordinator connecting a pure topology to ``PeerMessagingStore``."""

    def __init__(
        self,
        group_store: GroupStore,
        control_store: Any,
        topology: CoordinationTopology,
    ) -> None:
        self._groups = require_group_store(group_store)
        self._control = require_peer_messaging(control_store)
        self._topology = topology
        self._attached_sqlite = isinstance(group_store, SqliteGroupStore)
        if self._attached_sqlite and group_store.attached_to is not control_store:
            raise ContractError(
                "GroupDriver requires SqliteGroupStore.attach(control_store) so topology state "
                "and peer-message wake transitions commit in one SQLite transaction; refusing "
                "a split two-database write"
            )

    async def initialize(
        self,
        namespace: str,
        group_id: str,
        *,
        breaker: TurnCircuitBreaker | None = None,
        now: float | None = None,
    ) -> GroupSnapshot:
        """Validate topology against registered actors and write the initial snapshot."""
        actors = await self._control.read_actors(namespace, group_id)
        self._topology.validate_config(actors)
        initial_state = self._topology.initial_state(actors)
        snapshot = GroupSnapshot(
            namespace=namespace,
            group_id=group_id,
            topology_kind=self._topology.kind,
            status=GroupStatus.ACTIVE,
            control_version=1,
            turn_seq=0,
            branch_epoch=0,
            topology_state=initial_state,
            breaker=breaker or TurnCircuitBreaker(),
            updated_at=time.time() if now is None else float(now),
        )
        return await self._groups.save_snapshot(snapshot, expected_control_version=None)

    def _next_group_status(self, step_status: str, breaker_tripped: bool) -> tuple[GroupStatus, str]:
        if breaker_tripped:
            return GroupStatus.PAUSED, "circuit_breaker"
        if step_status == "converged":
            return GroupStatus.CLOSED, "converged"
        if step_status == "halted":
            return GroupStatus.PAUSED, "halted"
        return GroupStatus.ACTIVE, ""

    async def step(
        self,
        namespace: str,
        group_id: str,
        *,
        from_actor_id: str = "",
        outcomes: Sequence[TurnOutcome] = (),
        routing: RoutingDecision | None = None,
        wake_payload: Mapping[str, Any] | None = None,
        causation_event_id: str = "",
        now: float | None = None,
    ) -> GroupStepResult:
        """Advance the group by exactly one committed step."""
        at = time.time() if now is None else float(now)

        if self._attached_sqlite:
            assert isinstance(self._groups, SqliteGroupStore)
            groups = self._groups
            control = self._control

            def work() -> GroupStepResult:
                snapshot = groups._read_snapshot_locked(namespace, group_id)
                if snapshot is None:
                    raise ContractError(f"group {group_id!r} has no initialized GroupSnapshot")
                if snapshot.status is not GroupStatus.ACTIVE:
                    raise ContractError(
                        f"group {group_id!r} is {snapshot.status.value}; refusing to advance"
                    )
                actors_map = control._load_actors_locked(namespace, group_id)
                actors = tuple(actors_map[aid] for aid in sorted(actors_map))
                paused: set[str] = set()
                for actor in actors:
                    if not actor.task_id:
                        continue
                    task = control._load_task_locked(actor.task_id)
                    if task is not None and task.status is TaskStatus.PAUSED:
                        paused.add(actor.actor_id)
                step_out = self._topology.advance(
                    snapshot.topology_state,
                    actors=actors,
                    outcomes=outcomes,
                    paused_actors=frozenset(paused),
                    routing=routing,
                )
                breaker = (
                    snapshot.breaker.record(step_out.next_actor_ids)
                    if step_out.next_actor_ids
                    else snapshot.breaker
                )
                next_turn_seq = snapshot.turn_seq + 1
                next_status, prefix = self._next_group_status(step_out.status, breaker.tripped)
                stop_code = (
                    f"{prefix}:{breaker.tripped_reason}"
                    if breaker.tripped
                    else (f"{prefix}:{step_out.reason}" if prefix else "")
                )
                out_digest = fingerprint(
                    {
                        "turn_seq": next_turn_seq,
                        "status": step_out.status,
                        "next_actor_ids": list(step_out.next_actor_ids),
                        "outcomes": [o.output_digest for o in outcomes],
                    }
                )
                turn = GroupTurnRecord(
                    namespace=namespace,
                    group_id=group_id,
                    turn_seq=next_turn_seq,
                    round_index=int(step_out.next_state.get("round_index") or 0),
                    actor_ids=step_out.next_actor_ids,
                    topology_status="halted" if breaker.tripped else step_out.status,
                    input_digest=fingerprint([o.actor_id for o in outcomes]),
                    output_digest=out_digest,
                    causation_event_id=causation_event_id,
                    branch_epoch=snapshot.branch_epoch,
                    created_at=at,
                )
                groups._append_turn_locked(turn)
                handoff_receipt: HandoffReceipt | None = None
                if step_out.handoff is not None and not breaker.tripped:
                    handoff_receipt = groups._record_handoff_locked(
                        HandoffReceipt(
                            handoff_id=f"ho-{group_id}-{next_turn_seq}-{uuid.uuid4().hex[:8]}",
                            namespace=namespace,
                            group_id=group_id,
                            turn_seq=next_turn_seq,
                            from_actor_id=step_out.handoff.from_actor_id,
                            to_actor_id=step_out.handoff.to_actor_id,
                            context_digest=step_out.handoff.context_digest,
                            status="committed",
                            created_at=at,
                        )
                    )
                woken: tuple[str, ...] = ()
                if not breaker.tripped and step_out.next_actor_ids and from_actor_id:
                    posted = control._post_peer_message_locked(
                        namespace=namespace,
                        group_id=group_id,
                        from_actor_id=from_actor_id,
                        to_actor_ids=step_out.next_actor_ids,
                        payload=dict(
                            wake_payload
                            or {
                                "turn_seq": next_turn_seq,
                                "reason": step_out.reason,
                            }
                        ),
                        visibility=MessageVisibility.PUBLIC,
                        idempotency_key=f"grp:{group_id}:e{snapshot.branch_epoch}:t{next_turn_seq}",
                        causation_event_id=causation_event_id,
                        at=at,
                    )
                    woken = posted.woken_task_ids
                updated = GroupSnapshot(
                    namespace=namespace,
                    group_id=group_id,
                    topology_kind=snapshot.topology_kind,
                    status=next_status,
                    control_version=snapshot.control_version + 1,
                    turn_seq=next_turn_seq,
                    branch_epoch=snapshot.branch_epoch,
                    stop_code=stop_code,
                    topology_state=step_out.next_state,
                    breaker=breaker,
                    updated_at=at,
                )
                groups._save_snapshot_locked(
                    updated, expected_control_version=snapshot.control_version
                )
                return GroupStepResult(
                    snapshot=updated,
                    step=step_out,
                    turn=turn,
                    handoff=handoff_receipt,
                    woken_task_ids=woken,
                    breaker_tripped=breaker.tripped,
                )

            return await asyncio.to_thread(control._in_transaction, work)

        # In-memory / non-SQLite reference path (same pure logic)
        snapshot = await self._groups.read_snapshot(namespace, group_id)
        if snapshot is None:
            raise ContractError(f"group {group_id!r} has no initialized GroupSnapshot")
        if snapshot.status is not GroupStatus.ACTIVE:
            raise ContractError(
                f"group {group_id!r} is {snapshot.status.value}; refusing to advance"
            )
        actors = await self._control.read_actors(namespace, group_id)
        paused = set()
        for actor in actors:
            if not actor.task_id:
                continue
            task = await self._control.read_task(actor.task_id)
            if task is not None and task.status is TaskStatus.PAUSED:
                paused.add(actor.actor_id)
        step_out = self._topology.advance(
            snapshot.topology_state,
            actors=actors,
            outcomes=outcomes,
            paused_actors=frozenset(paused),
            routing=routing,
        )
        breaker = (
            snapshot.breaker.record(step_out.next_actor_ids)
            if step_out.next_actor_ids
            else snapshot.breaker
        )
        next_turn_seq = snapshot.turn_seq + 1
        next_status, prefix = self._next_group_status(step_out.status, breaker.tripped)
        stop_code = (
            f"{prefix}:{breaker.tripped_reason}"
            if breaker.tripped
            else (f"{prefix}:{step_out.reason}" if prefix else "")
        )
        turn = GroupTurnRecord(
            namespace=namespace,
            group_id=group_id,
            turn_seq=next_turn_seq,
            round_index=int(step_out.next_state.get("round_index") or 0),
            actor_ids=step_out.next_actor_ids,
            topology_status="halted" if breaker.tripped else step_out.status,
            input_digest=fingerprint([o.actor_id for o in outcomes]),
            output_digest=fingerprint(
                {
                    "turn_seq": next_turn_seq,
                    "status": step_out.status,
                    "next_actor_ids": list(step_out.next_actor_ids),
                    "outcomes": [o.output_digest for o in outcomes],
                }
            ),
            causation_event_id=causation_event_id,
            branch_epoch=snapshot.branch_epoch,
            created_at=at,
        )
        await self._groups.append_turn(turn)
        handoff_receipt = None
        if step_out.handoff is not None and not breaker.tripped:
            handoff_receipt = await self._groups.record_handoff(
                HandoffReceipt(
                    handoff_id=f"ho-{group_id}-{next_turn_seq}-{uuid.uuid4().hex[:8]}",
                    namespace=namespace,
                    group_id=group_id,
                    turn_seq=next_turn_seq,
                    from_actor_id=step_out.handoff.from_actor_id,
                    to_actor_id=step_out.handoff.to_actor_id,
                    context_digest=step_out.handoff.context_digest,
                    status="committed",
                    created_at=at,
                )
            )
        woken = ()
        if not breaker.tripped and step_out.next_actor_ids and from_actor_id:
            posted = await self._control.post_peer_message(
                namespace=namespace,
                group_id=group_id,
                from_actor_id=from_actor_id,
                to_actor_ids=step_out.next_actor_ids,
                payload=dict(
                    wake_payload
                    or {"turn_seq": next_turn_seq, "reason": step_out.reason}
                ),
                visibility=MessageVisibility.PUBLIC,
                idempotency_key=f"grp:{group_id}:e{snapshot.branch_epoch}:t{next_turn_seq}",
                causation_event_id=causation_event_id,
                now=at,
            )
            woken = posted.woken_task_ids
        updated = GroupSnapshot(
            namespace=namespace,
            group_id=group_id,
            topology_kind=snapshot.topology_kind,
            status=next_status,
            control_version=snapshot.control_version + 1,
            turn_seq=next_turn_seq,
            branch_epoch=snapshot.branch_epoch,
            stop_code=stop_code,
            topology_state=step_out.next_state,
            breaker=breaker,
            updated_at=at,
        )
        saved = await self._groups.save_snapshot(
            updated, expected_control_version=snapshot.control_version
        )
        return GroupStepResult(
            snapshot=saved,
            step=step_out,
            turn=turn,
            handoff=handoff_receipt,
            woken_task_ids=woken,
            breaker_tripped=breaker.tripped,
        )
