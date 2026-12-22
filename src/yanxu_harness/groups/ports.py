"""Persistence port for dynamic group coordination state."""

from __future__ import annotations

from typing import Any, Protocol, Sequence, runtime_checkable

from ..errors import ContractError
from ..storage.ports import Durability
from .types import (
    ActorProfile,
    GroupSnapshot,
    GroupTurnRecord,
    HandoffReceipt,
    ModeratorInstruction,
)

__all__ = ["GROUP_STORE_METHODS", "GroupStore", "require_group_store"]

GROUP_STORE_METHODS: tuple[str, ...] = (
    "put_profile",
    "read_profile",
    "save_snapshot",
    "read_snapshot",
    "append_turn",
    "read_turns",
    "record_handoff",
    "read_handoffs",
    "record_intervention",
    "read_interventions",
)


@runtime_checkable
class GroupStore(Protocol):
    """Atomic, versioned persistence port for group coordination views."""

    @property
    def durability(self) -> Durability: ...

    async def put_profile(
        self, namespace: str, group_id: str, profile: ActorProfile
    ) -> ActorProfile: ...

    async def read_profile(
        self, namespace: str, group_id: str, profile_id: str
    ) -> ActorProfile | None: ...

    async def save_snapshot(
        self, snapshot: GroupSnapshot, *, expected_control_version: int | None
    ) -> GroupSnapshot: ...

    async def read_snapshot(self, namespace: str, group_id: str) -> GroupSnapshot | None: ...

    async def append_turn(self, turn: GroupTurnRecord) -> GroupTurnRecord: ...

    async def read_turns(
        self, namespace: str, group_id: str, *, after_turn_seq: int = -1, limit: int = 200
    ) -> tuple[GroupTurnRecord, ...]: ...

    async def record_handoff(self, receipt: HandoffReceipt) -> HandoffReceipt: ...

    async def read_handoffs(
        self, namespace: str, group_id: str, *, limit: int = 200
    ) -> tuple[HandoffReceipt, ...]: ...

    async def record_intervention(
        self, instruction: ModeratorInstruction
    ) -> tuple[ModeratorInstruction, bool]: ...

    async def read_interventions(
        self, namespace: str, group_id: str, *, limit: int = 200
    ) -> tuple[ModeratorInstruction, ...]: ...


def require_group_store(store: Any) -> GroupStore:
    if store is None:
        raise ContractError("a GroupStore is required")
    missing = [name for name in GROUP_STORE_METHODS if not callable(getattr(store, name, None))]
    if missing:
        raise ContractError(
            f"store does not implement GroupStore (missing: {', '.join(missing)})"
        )
    return store
