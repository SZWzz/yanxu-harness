"""Dynamic multi-agent coordination groups, topologies, breakers, and interventions.

Built strictly on top of ``tasks``, ``context``, ``events``, and the single Core
``Runner`` / ``LocalWorker`` execution path — zero background threads, zero product
prompts, and composition-based SQLite persistence (``SqliteGroupStore.attach``).
"""

from .driver import GroupDriver, GroupStepResult
from .intervention import GroupController
from .ports import GROUP_STORE_METHODS, GroupStore, require_group_store
from .storage import (
    GROUP_STORE_SCHEMA_VERSION,
    SUPPORTED_GROUP_STORE_VERSIONS,
    MemoryGroupStore,
    SqliteGroupStore,
)
from .topologies import (
    CoordinationTopology,
    FanoutGatherTopology,
    HandoffTopology,
    RoundRobinTopology,
    RouterTopology,
)
from .types import (
    GROUP_SCHEMA_VERSION,
    SUPPORTED_GROUP_SCHEMA_VERSIONS,
    ActorProfile,
    GroupSnapshot,
    GroupTurnRecord,
    HandoffDirective,
    HandoffReceipt,
    ModeratorInstruction,
    RewindResult,
    RoutingDecision,
    TopologyKind,
    TopologyStep,
    TurnCircuitBreaker,
    TurnOutcome,
    TurnStatus,
)

__all__ = [
    "GROUP_SCHEMA_VERSION",
    "GROUP_STORE_METHODS",
    "GROUP_STORE_SCHEMA_VERSION",
    "SUPPORTED_GROUP_SCHEMA_VERSIONS",
    "SUPPORTED_GROUP_STORE_VERSIONS",
    "ActorProfile",
    "CoordinationTopology",
    "FanoutGatherTopology",
    "GroupController",
    "GroupDriver",
    "GroupSnapshot",
    "GroupStepResult",
    "GroupStore",
    "GroupTurnRecord",
    "HandoffDirective",
    "HandoffReceipt",
    "HandoffTopology",
    "MemoryGroupStore",
    "ModeratorInstruction",
    "RewindResult",
    "RoundRobinTopology",
    "RouterTopology",
    "RoutingDecision",
    "SqliteGroupStore",
    "TopologyKind",
    "TopologyStep",
    "TurnCircuitBreaker",
    "TurnOutcome",
    "TurnStatus",
    "require_group_store",
]
