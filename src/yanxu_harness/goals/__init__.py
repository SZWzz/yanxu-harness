"""Optional, durable goals with bounded execution rounds.

A goal is one objective for one ``(namespace, session)`` pair. The package
provides the mechanism, not the product policy:

* :class:`GoalService` owns the state machine and the durable round ledger;
* :class:`~yanxu_harness.goals.ports.GoalStore` is the persistence contract,
  with volatile and SQLite reference implementations;
* :class:`GoalDriver` drives at most a bounded number of *existing*
  ``Harness.start`` invocations — it is not a daemon and not a second loop;
* :func:`goal_definitions` and :class:`GoalControlPolicy` are reference tools
  and a policy wrapper for hosts that want the model to read or update its goal.

Nothing here imports a host application, a web framework or a network client.
A deployment that never imports this module behaves exactly as it did before
goals existed.
"""

from __future__ import annotations

from .driver import DEFAULT_GOAL_PROMPT, GoalDriver, HarnessRoundLauncher, RoundLauncher
from .policy import GoalControlPolicy
from .ports import GoalStore, require_goal_store
from .service import GoalService
from .storage import GOAL_STORE_SCHEMA_VERSION, MemoryGoalStore, SqliteGoalStore
from .tools import (
    GOAL_CREATE_TOOL,
    GOAL_GET_TOOL,
    GOAL_TOOL_NAMES,
    GOAL_UPDATE_TOOL,
    goal_definitions,
)
from .types import (
    GOAL_DEFAULT_MAX_ROUNDS,
    GOAL_MAX_OBJECTIVE_BYTES,
    GOAL_MAX_REASON_BYTES,
    GOAL_MAX_ROUNDS,
    GOAL_MAX_SUMMARY_BYTES,
    GOAL_SCHEMA_VERSION,
    GoalDriveReport,
    GoalEvent,
    GoalEventDraft,
    GoalRecord,
    GoalRefused,
    GoalRequest,
    GoalRound,
    GoalRoundOutcome,
    GoalRoundStatus,
    GoalSnapshot,
    GoalStatus,
    GoalStop,
    abandon_round_record,
    apply_goal_action,
    begin_round_record,
    goal_request_digest,
    settle_round_record,
)

__all__ = [
    "DEFAULT_GOAL_PROMPT",
    "GOAL_CREATE_TOOL",
    "GOAL_DEFAULT_MAX_ROUNDS",
    "GOAL_GET_TOOL",
    "GOAL_MAX_OBJECTIVE_BYTES",
    "GOAL_MAX_REASON_BYTES",
    "GOAL_MAX_ROUNDS",
    "GOAL_MAX_SUMMARY_BYTES",
    "GOAL_SCHEMA_VERSION",
    "GOAL_STORE_SCHEMA_VERSION",
    "GOAL_TOOL_NAMES",
    "GOAL_UPDATE_TOOL",
    "GoalControlPolicy",
    "GoalDriveReport",
    "GoalDriver",
    "GoalEvent",
    "GoalEventDraft",
    "GoalRecord",
    "GoalRefused",
    "GoalRequest",
    "GoalRound",
    "GoalRoundOutcome",
    "GoalRoundStatus",
    "GoalService",
    "GoalSnapshot",
    "GoalStatus",
    "GoalStop",
    "GoalStore",
    "HarnessRoundLauncher",
    "MemoryGoalStore",
    "RoundLauncher",
    "SqliteGoalStore",
    "abandon_round_record",
    "apply_goal_action",
    "begin_round_record",
    "goal_definitions",
    "goal_request_digest",
    "require_goal_store",
    "settle_round_record",
]
