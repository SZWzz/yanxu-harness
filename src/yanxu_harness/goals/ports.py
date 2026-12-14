"""The storage capability a goal deployment must provide.

The protocol is deliberately semantic rather than a generic key/value surface:
one call is one transaction, and it must commit the target row, its audit
events, its round row and its idempotency stamp together. A store that cannot
do that can still be a useful database, but it is not a goal store.

Reads are separate and never write. A read-only store must open an existing
database without creating a file, a table or a migration; a reader that cannot
prove the schema version refuses instead of reconstructing a partial goal.
"""

from __future__ import annotations

from typing import Protocol, Sequence, runtime_checkable

from ..errors import ContractError
from .types import GoalEvent, GoalEventDraft, GoalRecord, GoalRequest, GoalRound

__all__ = ["GoalStore", "require_goal_store"]


@runtime_checkable
class GoalStore(Protocol):
    """The atomic operations a goal service needs from its persistence."""

    async def create_goal(
        self,
        record: GoalRecord,
        *,
        event: GoalEventDraft,
        request: GoalRequest,
    ) -> GoalRecord:
        """Insert the goal, its first event and its idempotency stamp atomically.

        A repeated request with the same digest returns the stored goal; the same
        request id with a different digest is ``request_id_conflict``. A live goal
        already existing for the session is ``goal_conflict``.
        """

    async def read_goal(
        self, namespace: str, session_id: str, goal_id: str
    ) -> GoalRecord | None:
        """Read one goal, or ``None`` when this store proves it does not exist."""

    async def read_live_goal(self, namespace: str, session_id: str) -> GoalRecord | None:
        """Read the one ``active``/``paused`` goal for a session, if any."""

    async def replace_goal(
        self,
        expected_version: int,
        record: GoalRecord,
        *,
        events: Sequence[GoalEventDraft],
        round: GoalRound | None,
        request: GoalRequest,
    ) -> GoalRecord:
        """CAS the goal row and commit events/round/request in the same transaction.

        ``round`` absent means a goal-only mutation. When present, a row that does
        not exist is inserted only for a ``started`` round; an existing row is
        updated only while it is ``started`` and carries the same run id.
        """

    async def read_rounds(
        self,
        namespace: str,
        session_id: str,
        goal_id: str,
        *,
        limit: int = 50,
    ) -> tuple[GoalRound, ...]:
        """Return the most recent rounds in ascending round order."""

    async def read_events(
        self,
        namespace: str,
        session_id: str,
        goal_id: str,
        *,
        after: int = 0,
        limit: int = 200,
    ) -> tuple[GoalEvent, ...]:
        """Return append-only audit events with ``sequence`` greater than ``after``."""


_GOAL_STORE_METHODS = (
    "create_goal",
    "read_goal",
    "read_live_goal",
    "replace_goal",
    "read_rounds",
    "read_events",
)


def require_goal_store(store: object) -> GoalStore:
    """Return ``store`` when it satisfies :class:`GoalStore`, else refuse clearly."""
    if store is None:
        raise ContractError(
            "a goal deployment needs a GoalStore; a goal without durable state is not a goal"
        )
    missing = [name for name in _GOAL_STORE_METHODS if not callable(getattr(store, name, None))]
    if missing:
        raise ContractError(
            "goal store is missing required operations: "
            + ", ".join(missing)
            + "; a store implements the whole protocol or it is not a goal store"
        )
    return store  # type: ignore[return-value]
