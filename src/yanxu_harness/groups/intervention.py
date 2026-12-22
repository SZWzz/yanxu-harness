"""Human-in-the-loop interventions for running multi-agent groups.

Every intervention is explicit, idempotent by ``idempotency_key``, and recorded in
``group_interventions``. ``rewind_to_turn`` restores only the group coordination view;
it never reverts external tool side effects or settled budgets and states so explicitly.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Mapping, Sequence

from ..errors import ContractError
from ..tasks.types import (
    REASON_PAUSED,
    REASON_UNPAUSED,
    GroupStatus,
    MessageVisibility,
    PeerMessagePostResult,
    TaskRecord,
    TaskStatus,
)
from .ports import GroupStore, require_group_store
from .types import (
    GroupSnapshot,
    ModeratorInstruction,
    RewindResult,
)

__all__ = ["GroupController"]


class GroupController:
    """Explicit operator interventions on top of ``GroupStore`` + ``PeerMessagingStore``."""

    def __init__(self, group_store: GroupStore, control_store: Any) -> None:
        self._groups = require_group_store(group_store)
        self._control = control_store

    async def pause_actor(
        self,
        namespace: str,
        group_id: str,
        actor_id: str,
        *,
        reason: str,
        actor: str,
        idempotency_key: str,
        now: float | None = None,
    ) -> tuple[TaskRecord | None, ModeratorInstruction, bool]:
        at = time.time() if now is None else float(now)
        instruction = ModeratorInstruction(
            intervention_id=f"int-{uuid.uuid4().hex}",
            namespace=namespace,
            group_id=group_id,
            idempotency_key=idempotency_key,
            kind="pause_actor",
            actor=actor,
            reason=reason,
            target={"actor_id": actor_id},
            created_at=at,
        )
        stored, duplicate = await self._groups.record_intervention(instruction)
        member = await self._control.read_actor(namespace, group_id, actor_id)
        if member is None:
            raise ContractError(f"unknown actor {actor_id!r} in group {group_id!r}")
        if duplicate or not member.task_id:
            task = await self._control.read_task(member.task_id) if member.task_id else None
            return task, stored, True
        task = await self._control.read_task(member.task_id)
        if task is None or task.is_terminal or task.status is TaskStatus.PAUSED:
            return task, stored, False
        moved = task.transition(TaskStatus.PAUSED, reason=REASON_PAUSED, at=at)
        saved = await self._control.save_task(moved, expected_status=task.status)
        return saved, stored, False

    async def resume_actor(
        self,
        namespace: str,
        group_id: str,
        actor_id: str,
        *,
        reason: str,
        actor: str,
        idempotency_key: str,
        now: float | None = None,
    ) -> tuple[TaskRecord | None, ModeratorInstruction, bool]:
        at = time.time() if now is None else float(now)
        instruction = ModeratorInstruction(
            intervention_id=f"int-{uuid.uuid4().hex}",
            namespace=namespace,
            group_id=group_id,
            idempotency_key=idempotency_key,
            kind="resume_actor",
            actor=actor,
            reason=reason,
            target={"actor_id": actor_id},
            created_at=at,
        )
        stored, duplicate = await self._groups.record_intervention(instruction)
        member = await self._control.read_actor(namespace, group_id, actor_id)
        if member is None:
            raise ContractError(f"unknown actor {actor_id!r} in group {group_id!r}")
        if duplicate or not member.task_id:
            task = await self._control.read_task(member.task_id) if member.task_id else None
            return task, stored, True
        task = await self._control.read_task(member.task_id)
        if task is None or task.status is not TaskStatus.PAUSED:
            return task, stored, False
        moved = task.transition(TaskStatus.QUEUED, reason=REASON_UNPAUSED, at=at)
        saved = await self._control.save_task(moved, expected_status=task.status)
        return saved, stored, False

    async def inject_moderator_message(
        self,
        namespace: str,
        group_id: str,
        *,
        from_actor_id: str,
        to_actor_ids: Sequence[str],
        payload: Mapping[str, Any],
        reason: str,
        actor: str,
        idempotency_key: str,
        visibility: MessageVisibility = MessageVisibility.PUBLIC,
        causation_event_id: str = "",
        now: float | None = None,
    ) -> tuple[PeerMessagePostResult, ModeratorInstruction]:
        """Inject a message through ``PeerMessagingStore`` without granting tool authority."""
        at = time.time() if now is None else float(now)
        instruction = ModeratorInstruction(
            intervention_id=f"int-{uuid.uuid4().hex}",
            namespace=namespace,
            group_id=group_id,
            idempotency_key=idempotency_key,
            kind="inject_moderator_message",
            actor=actor,
            reason=reason,
            target={
                "from_actor_id": from_actor_id,
                "to_actor_ids": list(to_actor_ids),
                "visibility": visibility.value if isinstance(visibility, MessageVisibility) else str(visibility),
            },
            created_at=at,
        )
        stored, _dup = await self._groups.record_intervention(instruction)
        posted = await self._control.post_peer_message(
            namespace=namespace,
            group_id=group_id,
            from_actor_id=from_actor_id,
            to_actor_ids=to_actor_ids,
            payload=payload,
            visibility=visibility,
            idempotency_key=f"mod:{idempotency_key}",
            causation_event_id=causation_event_id,
            now=at,
        )
        return posted, stored

    async def rewind_to_turn(
        self,
        namespace: str,
        group_id: str,
        target_turn_seq: int,
        *,
        restored_topology_state: Mapping[str, Any],
        reason: str,
        actor: str,
        idempotency_key: str,
        now: float | None = None,
    ) -> RewindResult:
        """Restore the group coordination view to ``target_turn_seq`` on a new branch epoch.

        Explicitly never rolls back external tool receipts or settled budgets.
        """
        at = time.time() if now is None else float(now)
        snapshot = await self._groups.read_snapshot(namespace, group_id)
        if snapshot is None:
            raise ContractError(f"no snapshot for group {group_id!r} in namespace {namespace!r}")
        if target_turn_seq < 0 or target_turn_seq > snapshot.turn_seq:
            raise ContractError(
                f"target_turn_seq {target_turn_seq} out of range [0, {snapshot.turn_seq}]"
            )
        turns = await self._groups.read_turns(namespace, group_id, after_turn_seq=target_turn_seq, limit=1000)
        skipped = tuple(turn.turn_seq for turn in turns)
        instruction = ModeratorInstruction(
            intervention_id=f"int-{uuid.uuid4().hex}",
            namespace=namespace,
            group_id=group_id,
            idempotency_key=idempotency_key,
            kind="rewind_to_turn",
            actor=actor,
            reason=reason,
            target={"target_turn_seq": target_turn_seq, "skipped_turn_seqs": list(skipped)},
            created_at=at,
        )
        await self._groups.record_intervention(instruction)
        rewound = GroupSnapshot(
            namespace=snapshot.namespace,
            group_id=snapshot.group_id,
            topology_kind=snapshot.topology_kind,
            status=GroupStatus.ACTIVE,
            control_version=snapshot.control_version + 1,
            turn_seq=target_turn_seq,
            branch_epoch=snapshot.branch_epoch + 1,
            stop_code="",
            topology_state=dict(restored_topology_state),
            breaker=snapshot.breaker.reset_counters(),
            updated_at=at,
            schema_version=snapshot.schema_version,
        )
        saved = await self._groups.save_snapshot(
            rewound, expected_control_version=snapshot.control_version
        )
        return RewindResult(
            snapshot=saved,
            target_turn_seq=target_turn_seq,
            skipped_turn_seqs=skipped,
            external_effects_not_reverted=True,
        )
