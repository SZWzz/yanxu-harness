"""Frozen contract types for dynamic multi-agent groups, profiles, handoffs and breakers.

Everything in this module is pure data and validation: no store, no clock, no I/O, no model
calls, and no product prompts. Persisted records carry independent ``GROUP_SCHEMA_VERSION``
and refuse missing or unknown versions loudly.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Mapping, Sequence

from ..errors import ContractError
from ..events import assert_public_payload
from ..tasks.types import GroupStatus
from ..versioning import fingerprint, require_version

__all__ = [
    "GROUP_SCHEMA_VERSION",
    "SUPPORTED_GROUP_SCHEMA_VERSIONS",
    "ActorProfile",
    "GroupSnapshot",
    "GroupTurnRecord",
    "HandoffDirective",
    "HandoffReceipt",
    "ModeratorInstruction",
    "RewindResult",
    "RoutingDecision",
    "TopologyKind",
    "TopologyStep",
    "TurnCircuitBreaker",
    "TurnOutcome",
    "TurnStatus",
]

GROUP_SCHEMA_VERSION = 1
SUPPORTED_GROUP_SCHEMA_VERSIONS: tuple[int, ...] = (1,)

_VALID_APPROVAL_MODES = frozenset({"inherit", "require_approval", "read_only"})
_VALID_STEP_STATUSES = frozenset({"active", "waiting_barrier", "converged", "halted"})


def _non_empty(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{name} must be a non-empty string")
    return value


def _check_group_version(what: str, record: Mapping[str, Any]) -> int:
    if not isinstance(record, Mapping):
        raise ContractError(f"{what} must be a mapping, got {type(record).__name__}")
    if "schema_version" not in record:
        raise ContractError(f"{what} without a schema_version is refused")
    return require_version(what, record["schema_version"], SUPPORTED_GROUP_SCHEMA_VERSIONS)


def _positive_int(value: Any, name: str, *, allow_none: bool = False) -> int | None:
    if allow_none and value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ContractError(f"{name} must be an int >= 1, got {value!r}")
    return value


class TopologyKind(str, Enum):
    """Built-in deterministic coordination topologies."""

    ROUND_ROBIN = "round_robin"
    ROUTER = "router"
    FANOUT_GATHER = "fanout_gather"
    HANDOFF = "handoff"


class TurnStatus(str, Enum):
    """Status of one actor or group turn."""

    COMPLETED = "completed"
    WAITING = "waiting"
    PAUSED = "paused"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class ActorProfile:
    """Declarative capability and budget ceiling for one actor role inside a group.

    Profiles never hold credentials or endpoints; ``provider_route`` is an opaque
    host-resolved descriptor.
    """

    profile_id: str
    provider_route: str = ""
    model: str = ""
    allowed_tools: frozenset[str] = frozenset()
    approval_mode: str = "inherit"
    verifier_id: str = ""
    max_output_tokens_per_turn: int | None = None
    max_requests_per_actor: int | None = None
    max_consecutive_turns: int = 3
    schema_version: int = GROUP_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("actor profile", self.schema_version, SUPPORTED_GROUP_SCHEMA_VERSIONS)
        _non_empty(self.profile_id, "actor profile_id")
        if self.approval_mode not in _VALID_APPROVAL_MODES:
            raise ContractError(
                f"actor approval_mode must be one of {sorted(_VALID_APPROVAL_MODES)}, "
                f"got {self.approval_mode!r}"
            )
        _positive_int(self.max_output_tokens_per_turn, "max_output_tokens_per_turn", allow_none=True)
        _positive_int(self.max_requests_per_actor, "max_requests_per_actor", allow_none=True)
        _positive_int(self.max_consecutive_turns, "max_consecutive_turns")
        # Guard against embedding secrets in descriptors.
        assert_public_payload(
            {
                "profile_id": self.profile_id,
                "provider_route": self.provider_route,
                "model": self.model,
                "verifier_id": self.verifier_id,
            }
        )
        for token in (self.provider_route, self.model):
            lowered = token.lower()
            if "sk-" in lowered or "bearer " in lowered or "api_key" in lowered:
                raise ContractError(
                    "actor profile descriptors must not contain credentials or bearer tokens"
                )
        object.__setattr__(
            self,
            "allowed_tools",
            frozenset(_non_empty(tool, "allowed tool name") for tool in self.allowed_tools),
        )

    @property
    def digest(self) -> str:
        return fingerprint(self.to_record())

    def intersect_tools(self, deployment_tools: Sequence[str] | frozenset[str]) -> frozenset[str]:
        """Never widen the host deployment's tool allowlist."""
        deployed = frozenset(deployment_tools)
        if not self.allowed_tools:
            return deployed if self.approval_mode != "read_only" else frozenset()
        return deployed & self.allowed_tools

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "profile_id": self.profile_id,
            "provider_route": self.provider_route,
            "model": self.model,
            "allowed_tools": sorted(self.allowed_tools),
            "approval_mode": self.approval_mode,
            "verifier_id": self.verifier_id,
            "max_output_tokens_per_turn": self.max_output_tokens_per_turn,
            "max_requests_per_actor": self.max_requests_per_actor,
            "max_consecutive_turns": self.max_consecutive_turns,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "ActorProfile":
        version = _check_group_version("actor profile", record)
        return cls(
            profile_id=str(record.get("profile_id") or ""),
            provider_route=str(record.get("provider_route") or ""),
            model=str(record.get("model") or ""),
            allowed_tools=frozenset(record.get("allowed_tools") or ()),
            approval_mode=str(record.get("approval_mode") or "inherit"),
            verifier_id=str(record.get("verifier_id") or ""),
            max_output_tokens_per_turn=record.get("max_output_tokens_per_turn"),
            max_requests_per_actor=record.get("max_requests_per_actor"),
            max_consecutive_turns=int(record.get("max_consecutive_turns") or 3),
            schema_version=version,
        )


@dataclass(frozen=True)
class TurnOutcome:
    """Observed result of one actor's turn fed back into a topology."""

    actor_id: str
    status: TurnStatus = TurnStatus.COMPLETED
    round_index: int = 0
    output_digest: str = ""
    context_digest: str = ""
    handoff_to: str = ""
    handoff_reason: str = ""
    summary: str = ""

    def __post_init__(self) -> None:
        _non_empty(self.actor_id, "turn outcome actor_id")
        if not isinstance(self.status, TurnStatus):
            raise ContractError(f"turn outcome status must be a TurnStatus, got {self.status!r}")
        if isinstance(self.round_index, bool) or not isinstance(self.round_index, int) or self.round_index < 0:
            raise ContractError(f"turn outcome round_index must be >= 0, got {self.round_index!r}")


@dataclass(frozen=True)
class RoutingDecision:
    """Explicit routing answer supplied by the host or coordinator for ``RouterTopology``."""

    next_actors: tuple[str, ...] = ()
    converge: bool = False
    reason: str = ""

    def __post_init__(self) -> None:
        deduped: list[str] = []
        seen: set[str] = set()
        for item in self.next_actors:
            actor_id = _non_empty(item, "routing next_actor")
            if actor_id not in seen:
                seen.add(actor_id)
                deduped.append(actor_id)
        if self.converge and deduped:
            raise ContractError("a converging RoutingDecision cannot also name next_actors")
        if not self.converge and not deduped:
            raise ContractError("a non-converging RoutingDecision must name at least one actor")
        object.__setattr__(self, "next_actors", tuple(deduped))


@dataclass(frozen=True)
class HandoffDirective:
    """A topology's instruction to transfer active control from one actor to another."""

    from_actor_id: str
    to_actor_id: str
    context_digest: str = ""
    reason: str = ""

    def __post_init__(self) -> None:
        _non_empty(self.from_actor_id, "handoff from_actor_id")
        _non_empty(self.to_actor_id, "handoff to_actor_id")


@dataclass(frozen=True)
class HandoffReceipt:
    """Durable evidence that active control was handed off between actors."""

    handoff_id: str
    namespace: str
    group_id: str
    turn_seq: int
    from_actor_id: str
    to_actor_id: str
    context_digest: str = ""
    status: str = "committed"
    created_at: float = 0.0
    schema_version: int = GROUP_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("handoff receipt", self.schema_version, SUPPORTED_GROUP_SCHEMA_VERSIONS)
        for name in ("handoff_id", "namespace", "group_id", "from_actor_id", "to_actor_id"):
            _non_empty(getattr(self, name), f"handoff receipt {name}")
        if isinstance(self.turn_seq, bool) or not isinstance(self.turn_seq, int) or self.turn_seq < 0:
            raise ContractError("handoff receipt turn_seq must be >= 0")

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "handoff_id": self.handoff_id,
            "namespace": self.namespace,
            "group_id": self.group_id,
            "turn_seq": self.turn_seq,
            "from_actor_id": self.from_actor_id,
            "to_actor_id": self.to_actor_id,
            "context_digest": self.context_digest,
            "status": self.status,
            "created_at": self.created_at,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "HandoffReceipt":
        version = _check_group_version("handoff receipt", record)
        return cls(
            handoff_id=str(record.get("handoff_id") or ""),
            namespace=str(record.get("namespace") or ""),
            group_id=str(record.get("group_id") or ""),
            turn_seq=int(record.get("turn_seq") or 0),
            from_actor_id=str(record.get("from_actor_id") or ""),
            to_actor_id=str(record.get("to_actor_id") or ""),
            context_digest=str(record.get("context_digest") or ""),
            status=str(record.get("status") or "committed"),
            created_at=float(record.get("created_at") or 0.0),
            schema_version=version,
        )


@dataclass(frozen=True)
class TopologyStep:
    """Pure state transition output from a :class:`CoordinationTopology`."""

    status: str
    next_actor_ids: tuple[str, ...]
    next_state: Mapping[str, Any]
    reason: str = ""
    barrier_actors: tuple[str, ...] = ()
    handoff: HandoffDirective | None = None

    def __post_init__(self) -> None:
        if self.status not in _VALID_STEP_STATUSES:
            raise ContractError(
                f"topology step status must be one of {sorted(_VALID_STEP_STATUSES)}, "
                f"got {self.status!r}"
            )
        object.__setattr__(self, "next_actor_ids", tuple(self.next_actor_ids))
        object.__setattr__(self, "barrier_actors", tuple(self.barrier_actors))
        object.__setattr__(self, "next_state", dict(self.next_state))


@dataclass(frozen=True)
class TurnCircuitBreaker:
    """Durable loop guard preventing runaway turns, single-actor loops, and ping-ponging."""

    max_total_turns: int = 32
    max_turns_per_actor: int | None = None
    max_consecutive_same_actor: int = 4
    max_ping_pong_cycles: int = 4
    total_turns: int = 0
    actor_counts: Mapping[str, int] = field(default_factory=dict)
    recent_actors: tuple[str, ...] = ()
    tripped_reason: str = ""

    def __post_init__(self) -> None:
        _positive_int(self.max_total_turns, "max_total_turns")
        _positive_int(self.max_turns_per_actor, "max_turns_per_actor", allow_none=True)
        _positive_int(self.max_consecutive_same_actor, "max_consecutive_same_actor")
        _positive_int(self.max_ping_pong_cycles, "max_ping_pong_cycles")
        object.__setattr__(self, "actor_counts", {str(k): int(v) for k, v in self.actor_counts.items()})
        object.__setattr__(self, "recent_actors", tuple(self.recent_actors))

    @property
    def tripped(self) -> bool:
        return bool(self.tripped_reason)

    def record(self, actor_ids: Sequence[str]) -> "TurnCircuitBreaker":
        """Advance counters for one turn and trip explicitly if any ceiling is exceeded."""
        if self.tripped:
            return self
        total = self.total_turns + 1
        counts = dict(self.actor_counts)
        recent = list(self.recent_actors)
        reason = ""
        for actor_id in actor_ids:
            counts[actor_id] = counts.get(actor_id, 0) + 1
            recent.append(actor_id)
            if self.max_turns_per_actor is not None and counts[actor_id] > self.max_turns_per_actor:
                reason = f"actor_turn_limit:{actor_id}"
                break
        if not reason and total > self.max_total_turns:
            reason = "max_total_turns"
        if not reason and len(actor_ids) == 1:
            tail = recent[-self.max_consecutive_same_actor - 1 :]
            if len(tail) > self.max_consecutive_same_actor and len(set(tail)) == 1:
                reason = f"consecutive_same_actor:{tail[-1]}"
        if not reason:
            needed = 2 * self.max_ping_pong_cycles
            if len(recent) >= needed:
                window = recent[-needed:]
                a, b = window[0], window[1]
                if a != b and all(
                    window[i] == (a if i % 2 == 0 else b) for i in range(needed)
                ):
                    reason = f"ping_pong:{a}<->{b}"
        keep = max(self.max_consecutive_same_actor + 2, 2 * self.max_ping_pong_cycles + 2)
        return replace(
            self,
            total_turns=total,
            actor_counts=counts,
            recent_actors=tuple(recent[-keep:]),
            tripped_reason=reason,
        )

    def reset_counters(self) -> "TurnCircuitBreaker":
        return replace(self, total_turns=0, actor_counts={}, recent_actors=(), tripped_reason="")

    def to_record(self) -> Mapping[str, Any]:
        return {
            "max_total_turns": self.max_total_turns,
            "max_turns_per_actor": self.max_turns_per_actor,
            "max_consecutive_same_actor": self.max_consecutive_same_actor,
            "max_ping_pong_cycles": self.max_ping_pong_cycles,
            "total_turns": self.total_turns,
            "actor_counts": dict(sorted(self.actor_counts.items())),
            "recent_actors": list(self.recent_actors),
            "tripped_reason": self.tripped_reason,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "TurnCircuitBreaker":
        return cls(
            max_total_turns=int(record.get("max_total_turns") or 32),
            max_turns_per_actor=record.get("max_turns_per_actor"),
            max_consecutive_same_actor=int(record.get("max_consecutive_same_actor") or 4),
            max_ping_pong_cycles=int(record.get("max_ping_pong_cycles") or 4),
            total_turns=int(record.get("total_turns") or 0),
            actor_counts=dict(record.get("actor_counts") or {}),
            recent_actors=tuple(record.get("recent_actors") or ()),
            tripped_reason=str(record.get("tripped_reason") or ""),
        )


@dataclass(frozen=True)
class GroupSnapshot:
    """Versioned coordination view for one group (never replaces Task/Run truth)."""

    namespace: str
    group_id: str
    topology_kind: TopologyKind
    status: GroupStatus = GroupStatus.ACTIVE
    control_version: int = 1
    turn_seq: int = 0
    branch_epoch: int = 0
    stop_code: str = ""
    topology_state: Mapping[str, Any] = field(default_factory=dict)
    breaker: TurnCircuitBreaker = field(default_factory=TurnCircuitBreaker)
    updated_at: float = 0.0
    schema_version: int = GROUP_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("group snapshot", self.schema_version, SUPPORTED_GROUP_SCHEMA_VERSIONS)
        _non_empty(self.namespace, "group snapshot namespace")
        _non_empty(self.group_id, "group snapshot group_id")
        if not isinstance(self.topology_kind, TopologyKind):
            object.__setattr__(self, "topology_kind", TopologyKind(str(self.topology_kind)))
        if not isinstance(self.status, GroupStatus):
            object.__setattr__(self, "status", GroupStatus(str(self.status)))
        _positive_int(self.control_version, "control_version")
        object.__setattr__(self, "topology_state", dict(self.topology_state))

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "namespace": self.namespace,
            "group_id": self.group_id,
            "topology_kind": self.topology_kind.value,
            "status": self.status.value,
            "control_version": self.control_version,
            "turn_seq": self.turn_seq,
            "branch_epoch": self.branch_epoch,
            "stop_code": self.stop_code,
            "topology_state": dict(self.topology_state),
            "breaker": self.breaker.to_record(),
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "GroupSnapshot":
        version = _check_group_version("group snapshot", record)
        return cls(
            namespace=str(record.get("namespace") or ""),
            group_id=str(record.get("group_id") or ""),
            topology_kind=TopologyKind(str(record.get("topology_kind") or TopologyKind.ROUND_ROBIN.value)),
            status=GroupStatus(str(record.get("status") or GroupStatus.ACTIVE.value)),
            control_version=int(record.get("control_version") or 1),
            turn_seq=int(record.get("turn_seq") or 0),
            branch_epoch=int(record.get("branch_epoch") or 0),
            stop_code=str(record.get("stop_code") or ""),
            topology_state=dict(record.get("topology_state") or {}),
            breaker=TurnCircuitBreaker.from_record(record.get("breaker") or {}),
            updated_at=float(record.get("updated_at") or 0.0),
            schema_version=version,
        )


@dataclass(frozen=True)
class GroupTurnRecord:
    """Append-only record of one committed coordination turn."""

    namespace: str
    group_id: str
    turn_seq: int
    round_index: int
    actor_ids: tuple[str, ...]
    topology_status: str
    input_digest: str = ""
    output_digest: str = ""
    causation_event_id: str = ""
    branch_epoch: int = 0
    created_at: float = 0.0
    schema_version: int = GROUP_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("group turn record", self.schema_version, SUPPORTED_GROUP_SCHEMA_VERSIONS)
        _non_empty(self.namespace, "group turn namespace")
        _non_empty(self.group_id, "group turn group_id")
        object.__setattr__(self, "actor_ids", tuple(self.actor_ids))

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "namespace": self.namespace,
            "group_id": self.group_id,
            "turn_seq": self.turn_seq,
            "round_index": self.round_index,
            "actor_ids": list(self.actor_ids),
            "topology_status": self.topology_status,
            "input_digest": self.input_digest,
            "output_digest": self.output_digest,
            "causation_event_id": self.causation_event_id,
            "branch_epoch": self.branch_epoch,
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class ModeratorInstruction:
    """Auditable record of a host/operator intervention into a running group."""

    intervention_id: str
    namespace: str
    group_id: str
    idempotency_key: str
    kind: str
    actor: str
    reason: str
    target: Mapping[str, Any] = field(default_factory=dict)
    created_at: float = 0.0
    schema_version: int = GROUP_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("moderator instruction", self.schema_version, SUPPORTED_GROUP_SCHEMA_VERSIONS)
        for name in ("intervention_id", "namespace", "group_id", "idempotency_key", "kind", "actor"):
            _non_empty(getattr(self, name), f"moderator instruction {name}")
        assert_public_payload(self.target)
        object.__setattr__(self, "target", dict(self.target))

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "intervention_id": self.intervention_id,
            "namespace": self.namespace,
            "group_id": self.group_id,
            "idempotency_key": self.idempotency_key,
            "kind": self.kind,
            "actor": self.actor,
            "reason": self.reason,
            "target": dict(self.target),
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class RewindResult:
    """Explicit result of rewinding a group's coordination view to an earlier turn.

    External tool effects and settled budgets are **never** rolled back.
    """

    snapshot: GroupSnapshot
    target_turn_seq: int
    skipped_turn_seqs: tuple[int, ...]
    external_effects_not_reverted: bool = True
    note: str = (
        "rewind only restores the group coordination view; external tool receipts and "
        "settled budgets remain authoritative and were not reverted"
    )

    def to_record(self) -> Mapping[str, Any]:
        return {
            "snapshot": self.snapshot.to_record(),
            "target_turn_seq": self.target_turn_seq,
            "skipped_turn_seqs": list(self.skipped_turn_seqs),
            "external_effects_not_reverted": self.external_effects_not_reverted,
            "note": self.note,
        }
