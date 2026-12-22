"""Four pure, deterministic coordination topologies (no I/O, no clock, no prompts).

* :class:`RoundRobinTopology` — cycles through registered actors in deterministic order.
* :class:`RouterTopology` — delegates next-actor selection to an explicit ``RoutingDecision``.
* :class:`FanoutGatherTopology` — broadcasts to participants and gathers after a round barrier.
* :class:`HandoffTopology` — transfers active control between actors with ping-pong bounds.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from ..errors import ContractError
from ..tasks.types import ActorSpec
from .types import (
    HandoffDirective,
    RoutingDecision,
    TopologyKind,
    TopologyStep,
    TurnOutcome,
)

__all__ = [
    "CoordinationTopology",
    "FanoutGatherTopology",
    "HandoffTopology",
    "RoundRobinTopology",
    "RouterTopology",
]


@runtime_checkable
class CoordinationTopology(Protocol):
    """Pure state-machine protocol for dynamic multi-agent turn scheduling."""

    kind: TopologyKind

    def validate_config(self, actors: Sequence[ActorSpec]) -> None: ...

    def initial_state(self, actors: Sequence[ActorSpec]) -> Mapping[str, Any]: ...

    def advance(
        self,
        state: Mapping[str, Any],
        *,
        actors: Sequence[ActorSpec],
        outcomes: Sequence[TurnOutcome] = (),
        paused_actors: frozenset[str] = frozenset(),
        routing: RoutingDecision | None = None,
    ) -> TopologyStep: ...


def _actor_ids(actors: Sequence[ActorSpec]) -> tuple[str, ...]:
    ids = tuple(actor.actor_id for actor in actors)
    if not ids:
        raise ContractError("a topology requires at least one registered actor")
    if len(set(ids)) != len(ids):
        raise ContractError("duplicate actor_id in topology actors")
    return ids


class RoundRobinTopology:
    """Advance actors in fixed registration (or explicit) order up to ``max_rounds``."""

    kind = TopologyKind.ROUND_ROBIN

    def __init__(
        self, *, order: Sequence[str] = (), max_rounds: int | None = None
    ) -> None:
        if max_rounds is not None and (isinstance(max_rounds, bool) or max_rounds < 1):
            raise ContractError("max_rounds must be >= 1 or None")
        self.order = tuple(order)
        self.max_rounds = max_rounds

    def _effective_order(self, actors: Sequence[ActorSpec]) -> tuple[str, ...]:
        registered = _actor_ids(actors)
        if not self.order:
            return registered
        unknown = [aid for aid in self.order if aid not in registered]
        if unknown:
            raise ContractError(f"RoundRobinTopology order names unregistered actors: {unknown}")
        if len(set(self.order)) != len(self.order):
            raise ContractError("RoundRobinTopology order contains duplicates")
        return self.order

    def validate_config(self, actors: Sequence[ActorSpec]) -> None:
        self._effective_order(actors)

    def initial_state(self, actors: Sequence[ActorSpec]) -> Mapping[str, Any]:
        order = self._effective_order(actors)
        return {"order": list(order), "cursor": 0, "round_index": 0, "started": False}

    def advance(
        self,
        state: Mapping[str, Any],
        *,
        actors: Sequence[ActorSpec],
        outcomes: Sequence[TurnOutcome] = (),
        paused_actors: frozenset[str] = frozenset(),
        routing: RoutingDecision | None = None,
    ) -> TopologyStep:
        del outcomes, routing
        order = tuple(state.get("order") or self._effective_order(actors))
        cursor = int(state.get("cursor") or 0)
        round_index = int(state.get("round_index") or 0)
        started = bool(state.get("started", False))
        start_idx = (cursor + 1) if started else cursor
        n = len(order)
        for offset in range(n):
            idx = start_idx + offset
            candidate_round = round_index + (idx // n)
            if self.max_rounds is not None and candidate_round >= self.max_rounds:
                return TopologyStep(
                    status="converged",
                    next_actor_ids=(),
                    next_state={
                        "order": list(order),
                        "cursor": cursor,
                        "round_index": candidate_round,
                        "started": True,
                    },
                    reason="max_rounds_reached",
                )
            candidate = order[idx % n]
            if candidate in paused_actors:
                continue
            return TopologyStep(
                status="active",
                next_actor_ids=(candidate,),
                next_state={
                    "order": list(order),
                    "cursor": idx % n,
                    "round_index": candidate_round,
                    "started": True,
                },
                reason=f"round_robin:round={candidate_round}",
            )
        return TopologyStep(
            status="halted",
            next_actor_ids=(),
            next_state={
                "order": list(order),
                "cursor": cursor,
                "round_index": round_index,
                "started": started,
            },
            reason="all_actors_paused",
        )


class RouterTopology:
    """Coordinator/host-routed topology requiring explicit :class:`RoutingDecision`."""

    kind = TopologyKind.ROUTER

    def __init__(self, *, max_consecutive_same_actor: int = 3) -> None:
        if isinstance(max_consecutive_same_actor, bool) or max_consecutive_same_actor < 1:
            raise ContractError("max_consecutive_same_actor must be >= 1")
        self.max_consecutive_same_actor = max_consecutive_same_actor

    def validate_config(self, actors: Sequence[ActorSpec]) -> None:
        _actor_ids(actors)

    def initial_state(self, actors: Sequence[ActorSpec]) -> Mapping[str, Any]:
        _actor_ids(actors)
        return {"round_index": 0, "last_actor": "", "streak": 0}

    def advance(
        self,
        state: Mapping[str, Any],
        *,
        actors: Sequence[ActorSpec],
        outcomes: Sequence[TurnOutcome] = (),
        paused_actors: frozenset[str] = frozenset(),
        routing: RoutingDecision | None = None,
    ) -> TopologyStep:
        del outcomes
        registered = set(_actor_ids(actors))
        if routing is None:
            raise ContractError("RouterTopology requires an explicit RoutingDecision")
        round_index = int(state.get("round_index") or 0)
        if routing.converge:
            return TopologyStep(
                status="converged",
                next_actor_ids=(),
                next_state={
                    "round_index": round_index,
                    "last_actor": str(state.get("last_actor") or ""),
                    "streak": int(state.get("streak") or 0),
                },
                reason=routing.reason or "router_converged",
            )
        unknown = [aid for aid in routing.next_actors if aid not in registered]
        if unknown:
            raise ContractError(f"RoutingDecision names unregistered actors: {unknown}")
        paused = [aid for aid in routing.next_actors if aid in paused_actors]
        if paused:
            raise ContractError(f"RoutingDecision targets paused actors: {paused}")
        last_actor = str(state.get("last_actor") or "")
        streak = int(state.get("streak") or 0)
        if len(routing.next_actors) == 1:
            chosen = routing.next_actors[0]
            streak = (streak + 1) if chosen == last_actor else 1
            if streak > self.max_consecutive_same_actor:
                return TopologyStep(
                    status="halted",
                    next_actor_ids=(),
                    next_state={
                        "round_index": round_index,
                        "last_actor": chosen,
                        "streak": streak,
                    },
                    reason=f"max_consecutive_same_actor:{chosen}",
                )
            last_actor = chosen
        else:
            last_actor = ""
            streak = 0
        return TopologyStep(
            status="active",
            next_actor_ids=routing.next_actors,
            next_state={
                "round_index": round_index + 1,
                "last_actor": last_actor,
                "streak": streak,
            },
            reason=routing.reason or "router_selected",
        )


class FanoutGatherTopology:
    """Broadcast to ``participants`` and gather only after every participant arrives."""

    kind = TopologyKind.FANOUT_GATHER

    def __init__(
        self,
        *,
        participants: Sequence[str],
        gather_actor_id: str,
        max_rounds: int = 1,
    ) -> None:
        if not participants:
            raise ContractError("FanoutGatherTopology requires at least one participant")
        if len(set(participants)) != len(participants):
            raise ContractError("FanoutGatherTopology participants must be unique")
        if not gather_actor_id or not gather_actor_id.strip():
            raise ContractError("FanoutGatherTopology requires a non-empty gather_actor_id")
        if isinstance(max_rounds, bool) or max_rounds < 1:
            raise ContractError("FanoutGatherTopology max_rounds must be >= 1")
        self.participants = tuple(participants)
        self.gather_actor_id = gather_actor_id
        self.max_rounds = max_rounds

    def validate_config(self, actors: Sequence[ActorSpec]) -> None:
        registered = set(_actor_ids(actors))
        missing = [aid for aid in (*self.participants, self.gather_actor_id) if aid not in registered]
        if missing:
            raise ContractError(f"FanoutGatherTopology names unregistered actors: {missing}")

    def initial_state(self, actors: Sequence[ActorSpec]) -> Mapping[str, Any]:
        self.validate_config(actors)
        return {
            "phase": "idle",
            "round_index": 0,
            "pending": [],
            "arrived": [],
        }

    def advance(
        self,
        state: Mapping[str, Any],
        *,
        actors: Sequence[ActorSpec],
        outcomes: Sequence[TurnOutcome] = (),
        paused_actors: frozenset[str] = frozenset(),
        routing: RoutingDecision | None = None,
    ) -> TopologyStep:
        self.validate_config(actors)
        phase = str(state.get("phase") or "idle")
        round_index = int(state.get("round_index") or 0)
        pending = list(state.get("pending") or [])
        arrived = list(state.get("arrived") or [])

        if phase == "idle":
            if round_index >= self.max_rounds:
                return TopologyStep(
                    status="converged",
                    next_actor_ids=(),
                    next_state=dict(state),
                    reason="max_rounds_reached",
                )
            active = [aid for aid in self.participants if aid not in paused_actors]
            if not active:
                return TopologyStep(
                    status="halted",
                    next_actor_ids=(),
                    next_state=dict(state),
                    reason="all_participants_paused",
                )
            return TopologyStep(
                status="waiting_barrier",
                next_actor_ids=tuple(active),
                barrier_actors=tuple(active),
                next_state={
                    "phase": "fanout",
                    "round_index": round_index,
                    "pending": active,
                    "arrived": [],
                },
                reason=f"fanout:round={round_index}",
            )

        if phase == "fanout":
            pending_set = set(pending)
            arrived_set = set(arrived)
            for outcome in outcomes:
                # Ignore stale outcomes from earlier rounds explicitly.
                if outcome.round_index != round_index:
                    continue
                if outcome.actor_id in pending_set and outcome.actor_id not in arrived_set:
                    arrived_set.add(outcome.actor_id)
            remaining = [aid for aid in pending if aid not in arrived_set]
            if remaining:
                return TopologyStep(
                    status="waiting_barrier",
                    next_actor_ids=(),
                    barrier_actors=tuple(remaining),
                    next_state={
                        "phase": "fanout",
                        "round_index": round_index,
                        "pending": pending,
                        "arrived": sorted(arrived_set),
                    },
                    reason=f"barrier_waiting:{','.join(remaining)}",
                )
            if self.gather_actor_id in paused_actors:
                return TopologyStep(
                    status="halted",
                    next_actor_ids=(),
                    next_state={
                        "phase": "fanout",
                        "round_index": round_index,
                        "pending": pending,
                        "arrived": sorted(arrived_set),
                    },
                    reason="gather_actor_paused",
                )
            return TopologyStep(
                status="active",
                next_actor_ids=(self.gather_actor_id,),
                next_state={
                    "phase": "gather",
                    "round_index": round_index,
                    "pending": [],
                    "arrived": sorted(arrived_set),
                },
                reason=f"gather:round={round_index}",
            )

        # phase == "gather"
        if routing is not None and routing.converge:
            return TopologyStep(
                status="converged",
                next_actor_ids=(),
                next_state={
                    "phase": "done",
                    "round_index": round_index + 1,
                    "pending": [],
                    "arrived": [],
                },
                reason=routing.reason or "gather_converged",
            )
        next_round = round_index + 1
        if next_round >= self.max_rounds:
            return TopologyStep(
                status="converged",
                next_actor_ids=(),
                next_state={
                    "phase": "done",
                    "round_index": next_round,
                    "pending": [],
                    "arrived": [],
                },
                reason="max_rounds_reached",
            )
        active = [aid for aid in self.participants if aid not in paused_actors]
        if not active:
            return TopologyStep(
                status="halted",
                next_actor_ids=(),
                next_state={
                    "phase": "idle",
                    "round_index": next_round,
                    "pending": [],
                    "arrived": [],
                },
                reason="all_participants_paused",
            )
        return TopologyStep(
            status="waiting_barrier",
            next_actor_ids=tuple(active),
            barrier_actors=tuple(active),
            next_state={
                "phase": "fanout",
                "round_index": next_round,
                "pending": active,
                "arrived": [],
            },
            reason=f"fanout:round={next_round}",
        )


class HandoffTopology:
    """Explicit control-transfer topology with bounded ping-pong detection."""

    kind = TopologyKind.HANDOFF

    def __init__(self, *, entry_actor_id: str, max_handoffs: int = 8) -> None:
        if not entry_actor_id or not entry_actor_id.strip():
            raise ContractError("HandoffTopology requires a non-empty entry_actor_id")
        if isinstance(max_handoffs, bool) or max_handoffs < 1:
            raise ContractError("HandoffTopology max_handoffs must be >= 1")
        self.entry_actor_id = entry_actor_id
        self.max_handoffs = max_handoffs

    def validate_config(self, actors: Sequence[ActorSpec]) -> None:
        registered = set(_actor_ids(actors))
        if self.entry_actor_id not in registered:
            raise ContractError(
                f"HandoffTopology entry_actor_id {self.entry_actor_id!r} is not registered"
            )

    def initial_state(self, actors: Sequence[ActorSpec]) -> Mapping[str, Any]:
        self.validate_config(actors)
        return {
            "active_actor": self.entry_actor_id,
            "handoff_count": 0,
            "started": False,
        }

    def advance(
        self,
        state: Mapping[str, Any],
        *,
        actors: Sequence[ActorSpec],
        outcomes: Sequence[TurnOutcome] = (),
        paused_actors: frozenset[str] = frozenset(),
        routing: RoutingDecision | None = None,
    ) -> TopologyStep:
        del routing
        registered = set(_actor_ids(actors))
        active_actor = str(state.get("active_actor") or self.entry_actor_id)
        handoff_count = int(state.get("handoff_count") or 0)
        started = bool(state.get("started", False))

        if not started:
            if active_actor in paused_actors:
                return TopologyStep(
                    status="halted",
                    next_actor_ids=(),
                    next_state=dict(state),
                    reason=f"entry_actor_paused:{active_actor}",
                )
            return TopologyStep(
                status="active",
                next_actor_ids=(active_actor,),
                next_state={
                    "active_actor": active_actor,
                    "handoff_count": 0,
                    "started": True,
                },
                reason="handoff_entry",
            )

        if not outcomes:
            raise ContractError("HandoffTopology requires an outcome to decide handoff or finish")
        current = outcomes[-1]
        if not current.handoff_to:
            return TopologyStep(
                status="converged",
                next_actor_ids=(),
                next_state={
                    "active_actor": active_actor,
                    "handoff_count": handoff_count,
                    "started": True,
                },
                reason="completed_without_handoff",
            )
        target = current.handoff_to
        if target not in registered:
            raise ContractError(f"handoff target {target!r} is not registered")
        if target in paused_actors:
            return TopologyStep(
                status="halted",
                next_actor_ids=(),
                next_state={
                    "active_actor": active_actor,
                    "handoff_count": handoff_count,
                    "started": True,
                },
                reason=f"handoff_target_paused:{target}",
            )
        next_count = handoff_count + 1
        if next_count > self.max_handoffs:
            return TopologyStep(
                status="halted",
                next_actor_ids=(),
                next_state={
                    "active_actor": active_actor,
                    "handoff_count": handoff_count,
                    "started": True,
                },
                reason="max_handoffs_exceeded",
            )
        return TopologyStep(
            status="active",
            next_actor_ids=(target,),
            handoff=HandoffDirective(
                from_actor_id=current.actor_id,
                to_actor_id=target,
                context_digest=current.context_digest,
                reason=current.handoff_reason,
            ),
            next_state={
                "active_actor": target,
                "handoff_count": next_count,
                "started": True,
            },
            reason=current.handoff_reason or f"handoff:{current.actor_id}->{target}",
        )
