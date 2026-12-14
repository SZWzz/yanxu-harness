"""Goal records, round records and the pure state machine.

A *goal* is one durable objective for one ``(namespace, session)`` pair. It is
not a task and not a plan: it does not schedule work and it does not approve a
DAG. It only records what the session is trying to achieve, how many bounded
rounds have been started, and whether the objective has finished, been blocked,
paused or cancelled.

A *round* is one ``Harness.start`` invocation (see :mod:`yanxu_harness.goals.driver`).
The records here deliberately carry a run id rather than a transcript: the run
store remains the authority for what happened inside a round.

Everything in this module is a value or a pure decision. Validation refuses
rather than truncates, every persisted value carries ``schema_version``, and a
version this build cannot prove safe is refused with
:class:`~yanxu_harness.errors.VersionRefused`.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Mapping

from ..core.outcome import RunStatus
from ..errors import ContractError
from ..versioning import fingerprint, require_version

__all__ = [
    "GOAL_DEFAULT_MAX_ROUNDS",
    "GOAL_MAX_DETAIL_CHARS",
    "GOAL_MAX_EVENTS",
    "GOAL_MAX_OBJECTIVE_BYTES",
    "GOAL_MAX_REASON_BYTES",
    "GOAL_MAX_ROUNDS",
    "GOAL_MAX_SUMMARY_BYTES",
    "GOAL_SCHEMA_VERSION",
    "GoalDriveReport",
    "GoalEvent",
    "GoalEventDraft",
    "GoalRecord",
    "GoalRefused",
    "GoalRequest",
    "GoalRound",
    "GoalRoundOutcome",
    "GoalRoundStatus",
    "GoalSnapshot",
    "GoalStatus",
    "GoalStop",
    "abandon_round_record",
    "apply_goal_action",
    "begin_round_record",
    "goal_request_digest",
    "settle_round_record",
]

GOAL_SCHEMA_VERSION = 1
GOAL_MAX_OBJECTIVE_BYTES = 4_000
GOAL_MAX_SUMMARY_BYTES = 4_000
GOAL_MAX_REASON_BYTES = 2_000
GOAL_MAX_DETAIL_CHARS = 2_000
GOAL_MAX_EVENTS = 200
GOAL_DEFAULT_MAX_ROUNDS = 20
GOAL_MAX_ROUNDS = 1_000

_GOAL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,119}$")
_ORIGINS = frozenset({"host", "model"})
_TERMINAL_RUN_STATUSES = frozenset(
    {
        RunStatus.COMPLETED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
        RunStatus.USAGE_LIMITED,
        RunStatus.REJECTED,
    }
)


class GoalRefused(ContractError):
    """A goal payload or control action was refused with a stable reason code."""

    code = "goal_refused"

    def __init__(self, reason_code: str, detail: str = "") -> None:
        self.reason_code = reason_code
        self.detail = detail or reason_code
        super().__init__(f"{reason_code}: {self.detail}")


class GoalStatus(str, Enum):
    """Lifecycle of one goal.

    ``blocked`` and ``cancelled`` are deliberately different: the first means
    "the same objective is waiting for an external condition" and a trusted host
    may resume it; the second means "this objective is no longer wanted" and it
    is final. Merging them would make resume indistinguishable from retry.
    """

    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"

    @property
    def live(self) -> bool:
        """Whether this status occupies the session's one live-goal slot."""
        return self in (GoalStatus.ACTIVE, GoalStatus.PAUSED)


class GoalRoundStatus(str, Enum):
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    USAGE_LIMITED = "usage_limited"
    REJECTED = "rejected"
    ABANDONED = "abandoned"


class GoalStop(str, Enum):
    """Why one :meth:`GoalDriver.drive` call returned."""

    GOAL_COMPLETED = "goal_completed"
    GOAL_BLOCKED = "goal_blocked"
    GOAL_CANCELLED = "goal_cancelled"
    GOAL_PAUSED = "goal_paused"
    GOAL_TERMINAL = "goal_terminal"
    ROUND_LIMIT = "round_limit"
    NO_GOAL = "no_goal"
    RUN_FAILED = "run_failed"
    RUN_CANCELLED = "run_cancelled"
    RUN_REJECTED = "run_rejected"
    RUN_USAGE_LIMITED = "run_usage_limited"
    RUN_SUSPENDED = "run_suspended"
    ROUND_BUSY = "round_busy"
    ROUND_UNRESOLVED = "round_unresolved"
    GOAL_CHANGED = "goal_changed"
    RUN_DRIFT = "run_drift"
    CANCELLED = "cancelled"
    HOST_STOPPED = "host_stopped"


def _refuse(code: str, detail: str) -> GoalRefused:
    return GoalRefused(code, detail)


def _text(
    value: Any,
    name: str,
    *,
    max_bytes: int | None = None,
    allow_empty: bool = False,
) -> str:
    if not isinstance(value, str):
        raise _refuse("invalid_goal", f"{name} must be a string")
    try:
        encoded = value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise _refuse("invalid_goal", f"{name} contains an isolated surrogate") from exc
    text = value.strip()
    if not allow_empty and not text:
        raise _refuse("invalid_goal", f"{name} must not be empty")
    if max_bytes is not None and len(text.encode("utf-8")) > max_bytes:
        raise _refuse("invalid_goal", f"{name} exceeds {max_bytes} UTF-8 bytes")
    return text


def _goal_id(value: Any) -> str:
    text = _text(value, "goal_id")
    if not _GOAL_ID_RE.fullmatch(text):
        raise _refuse("invalid_goal", f"goal_id is not a stable id: {text!r}")
    return text


def _origin(value: Any) -> str:
    if value not in _ORIGINS:
        raise _refuse("invalid_goal", f"origin must be one of {sorted(_ORIGINS)}, got {value!r}")
    return str(value)


def _stamp(value: Any, name: str = "timestamp") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _refuse("invalid_goal", f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise _refuse("invalid_goal", f"{name} must be finite")
    return number


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _refuse("invalid_goal", f"{name} must be an integer")
    if value <= 0:
        raise _refuse("invalid_goal", f"{name} must be positive")
    return value


def _max_rounds(value: Any) -> int:
    number = _positive_int(value, "max_rounds")
    if number > GOAL_MAX_ROUNDS:
        raise _refuse("invalid_goal", f"max_rounds exceeds {GOAL_MAX_ROUNDS}")
    return number


def _status(value: Any) -> GoalStatus:
    if isinstance(value, GoalStatus):
        return value
    try:
        return GoalStatus(str(value))
    except ValueError as exc:
        raise _refuse("invalid_goal", f"unknown goal status {value!r}") from exc


def _round_status(value: Any) -> GoalRoundStatus:
    if isinstance(value, GoalRoundStatus):
        return value
    try:
        return GoalRoundStatus(str(value))
    except ValueError as exc:
        raise _refuse("invalid_goal", f"unknown goal round status {value!r}") from exc


def _json_object(value: Any, name: str, *, max_bytes: int = 4_096) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise _refuse("invalid_goal", f"{name} must be an object")
    copied: dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise _refuse("invalid_goal", f"{name} keys must be strings")
        copied[key] = item
    try:
        encoded = json.dumps(
            copied, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise _refuse("invalid_goal", f"{name} is not JSON-serializable: {exc}") from exc
    if len(encoded) > max_bytes:
        raise _refuse("invalid_goal", f"{name} exceeds {max_bytes} bytes")
    return copied


def _clip_detail(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if len(text) <= GOAL_MAX_DETAIL_CHARS:
        return text
    return text[: GOAL_MAX_DETAIL_CHARS - 1] + "…"


@dataclass(frozen=True)
class GoalEventDraft:
    """An event the service wants appended; the store assigns ``sequence``."""

    kind: str
    at: float
    control_version: int
    principal: str
    origin: str
    payload: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        kind = _text(self.kind, "event kind")
        origin = _origin(self.origin)
        principal = _text(self.principal, "principal")
        at = _stamp(self.at)
        version = _positive_int(self.control_version, "control_version")
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "origin", origin)
        object.__setattr__(self, "principal", principal)
        object.__setattr__(self, "at", at)
        object.__setattr__(self, "control_version", version)
        object.__setattr__(self, "payload", _json_object(self.payload, "event payload"))


@dataclass(frozen=True)
class GoalRequest:
    """The idempotency stamp for one mutation."""

    request_id: str
    digest: str
    principal: str
    origin: str
    at: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "request_id", _text(self.request_id, "request_id"))
        object.__setattr__(self, "digest", _text(self.digest, "request digest"))
        object.__setattr__(self, "principal", _text(self.principal, "principal"))
        object.__setattr__(self, "origin", _origin(self.origin))
        object.__setattr__(self, "at", _stamp(self.at))


@dataclass(frozen=True)
class GoalRecord:
    """The durable answer to "what is this session trying to achieve?"."""

    namespace: str
    session_id: str
    goal_id: str
    objective: str
    status: GoalStatus
    control_version: int
    rounds_started: int
    max_rounds: int
    origin: str
    created_by: str
    created_at: float
    updated_at: float
    blocked_reason: str = ""
    summary: str = ""
    open_run_id: str | None = None
    last_run_id: str | None = None
    schema_version: int = GOAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("goal record", self.schema_version, (GOAL_SCHEMA_VERSION,))
        namespace = _text(self.namespace, "namespace")
        session_id = _text(self.session_id, "session_id")
        goal_id = _goal_id(self.goal_id)
        objective = _text(self.objective, "objective", max_bytes=GOAL_MAX_OBJECTIVE_BYTES)
        status = _status(self.status)
        version = _positive_int(self.control_version, "control_version")
        if (
            isinstance(self.rounds_started, bool)
            or not isinstance(self.rounds_started, int)
            or self.rounds_started < 0
        ):
            raise _refuse("invalid_goal", "rounds_started must not be negative")
        rounds_started = self.rounds_started
        max_rounds = _max_rounds(self.max_rounds)
        origin = _origin(self.origin)
        created_by = _text(self.created_by, "created_by")
        created_at = _stamp(self.created_at, "created_at")
        updated_at = _stamp(self.updated_at, "updated_at")
        blocked_reason = _text(
            self.blocked_reason,
            "blocked_reason",
            max_bytes=GOAL_MAX_REASON_BYTES,
            allow_empty=True,
        )
        summary = _text(
            self.summary, "summary", max_bytes=GOAL_MAX_SUMMARY_BYTES, allow_empty=True
        )
        open_run_id = None if self.open_run_id is None else _text(self.open_run_id, "open_run_id")
        last_run_id = None if self.last_run_id is None else _text(self.last_run_id, "last_run_id")
        object.__setattr__(self, "namespace", namespace)
        object.__setattr__(self, "session_id", session_id)
        object.__setattr__(self, "goal_id", goal_id)
        object.__setattr__(self, "objective", objective)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "control_version", version)
        object.__setattr__(self, "rounds_started", rounds_started)
        object.__setattr__(self, "max_rounds", max_rounds)
        object.__setattr__(self, "origin", origin)
        object.__setattr__(self, "created_by", created_by)
        object.__setattr__(self, "created_at", created_at)
        object.__setattr__(self, "updated_at", updated_at)
        object.__setattr__(self, "blocked_reason", blocked_reason)
        object.__setattr__(self, "summary", summary)
        object.__setattr__(self, "open_run_id", open_run_id)
        object.__setattr__(self, "last_run_id", last_run_id)

    # -- reading --------------------------------------------------------

    @property
    def live(self) -> bool:
        return self.status.live

    @property
    def terminal(self) -> bool:
        return self.status in (GoalStatus.COMPLETED, GoalStatus.CANCELLED)

    @property
    def open_round(self) -> int | None:
        """The round number that is currently open, or ``None``."""
        return self.rounds_started if self.open_run_id is not None else None

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "namespace": self.namespace,
            "session_id": self.session_id,
            "goal_id": self.goal_id,
            "objective": self.objective,
            "status": self.status.value,
            "control_version": self.control_version,
            "rounds_started": self.rounds_started,
            "max_rounds": self.max_rounds,
            "origin": self.origin,
            "created_by": self.created_by,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "blocked_reason": self.blocked_reason,
            "summary": self.summary,
            "open_run_id": self.open_run_id,
            "last_run_id": self.last_run_id,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "GoalRecord":
        if not isinstance(record, Mapping):
            raise _refuse("invalid_goal", "goal record must be a mapping")
        require_version("goal record", record.get("schema_version"), (GOAL_SCHEMA_VERSION,))
        try:
            return cls(
                namespace=record["namespace"],
                session_id=record["session_id"],
                goal_id=record["goal_id"],
                objective=record["objective"],
                status=record["status"],
                control_version=record["control_version"],
                rounds_started=record["rounds_started"],
                max_rounds=record["max_rounds"],
                origin=record["origin"],
                created_by=record["created_by"],
                created_at=record["created_at"],
                updated_at=record["updated_at"],
                blocked_reason=record.get("blocked_reason", ""),
                summary=record.get("summary", ""),
                open_run_id=record.get("open_run_id"),
                last_run_id=record.get("last_run_id"),
                schema_version=record["schema_version"],
            )
        except KeyError as exc:
            raise _refuse("invalid_goal", f"goal record is missing {exc.args[0]!r}") from exc


@dataclass(frozen=True)
class GoalRound:
    """One started round and, when settled, what the run reported."""

    namespace: str
    session_id: str
    goal_id: str
    round: int
    run_id: str
    status: GoalRoundStatus
    started_at: float
    settled_at: float | None = None
    stop_code: str = ""
    error_code: str = ""
    detail: str = ""
    turns_used: int = 0
    usage: Mapping[str, Any] = field(default_factory=dict)
    schema_version: int = GOAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("goal round", self.schema_version, (GOAL_SCHEMA_VERSION,))
        namespace = _text(self.namespace, "namespace")
        session_id = _text(self.session_id, "session_id")
        goal_id = _goal_id(self.goal_id)
        round_number = _positive_int(self.round, "round")
        run_id = _text(self.run_id, "run_id")
        status = _round_status(self.status)
        started_at = _stamp(self.started_at, "started_at")
        settled_at = None if self.settled_at is None else _stamp(self.settled_at, "settled_at")
        stop_code = _text(self.stop_code, "stop_code", allow_empty=True)
        error_code = _text(self.error_code, "error_code", allow_empty=True)
        detail = _clip_detail(self.detail)
        if (
            isinstance(self.turns_used, bool)
            or not isinstance(self.turns_used, int)
            or self.turns_used < 0
        ):
            raise _refuse("invalid_goal", "turns_used must not be negative")
        turns_used = self.turns_used
        usage = _json_object(self.usage, "usage")
        object.__setattr__(self, "namespace", namespace)
        object.__setattr__(self, "session_id", session_id)
        object.__setattr__(self, "goal_id", goal_id)
        object.__setattr__(self, "round", round_number)
        object.__setattr__(self, "run_id", run_id)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "started_at", started_at)
        object.__setattr__(self, "settled_at", settled_at)
        object.__setattr__(self, "stop_code", stop_code)
        object.__setattr__(self, "error_code", error_code)
        object.__setattr__(self, "detail", detail)
        object.__setattr__(self, "turns_used", turns_used)
        object.__setattr__(self, "usage", usage)

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "namespace": self.namespace,
            "session_id": self.session_id,
            "goal_id": self.goal_id,
            "round": self.round,
            "run_id": self.run_id,
            "status": self.status.value,
            "started_at": self.started_at,
            "settled_at": self.settled_at,
            "stop_code": self.stop_code,
            "error_code": self.error_code,
            "detail": self.detail,
            "turns_used": self.turns_used,
            "usage": dict(self.usage),
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "GoalRound":
        if not isinstance(record, Mapping):
            raise _refuse("invalid_goal", "goal round must be a mapping")
        require_version("goal round", record.get("schema_version"), (GOAL_SCHEMA_VERSION,))
        try:
            return cls(
                namespace=record["namespace"],
                session_id=record["session_id"],
                goal_id=record["goal_id"],
                round=record["round"],
                run_id=record["run_id"],
                status=record["status"],
                started_at=record["started_at"],
                settled_at=record.get("settled_at"),
                stop_code=record.get("stop_code", ""),
                error_code=record.get("error_code", ""),
                detail=record.get("detail", ""),
                turns_used=record.get("turns_used", 0),
                usage=record.get("usage") or {},
                schema_version=record["schema_version"],
            )
        except KeyError as exc:
            raise _refuse("invalid_goal", f"goal round is missing {exc.args[0]!r}") from exc


@dataclass(frozen=True)
class GoalEvent:
    """One append-only audit fact for a goal."""

    namespace: str
    session_id: str
    goal_id: str
    sequence: int
    kind: str
    at: float
    control_version: int
    principal: str
    origin: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    schema_version: int = GOAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("goal event", self.schema_version, (GOAL_SCHEMA_VERSION,))
        object.__setattr__(self, "namespace", _text(self.namespace, "namespace"))
        object.__setattr__(self, "session_id", _text(self.session_id, "session_id"))
        object.__setattr__(self, "goal_id", _goal_id(self.goal_id))
        object.__setattr__(self, "sequence", _positive_int(self.sequence, "sequence"))
        object.__setattr__(self, "kind", _text(self.kind, "event kind"))
        object.__setattr__(self, "at", _stamp(self.at))
        object.__setattr__(
            self, "control_version", _positive_int(self.control_version, "control_version")
        )
        object.__setattr__(self, "principal", _text(self.principal, "principal"))
        object.__setattr__(self, "origin", _origin(self.origin))
        object.__setattr__(self, "payload", _json_object(self.payload, "event payload"))

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "namespace": self.namespace,
            "session_id": self.session_id,
            "goal_id": self.goal_id,
            "sequence": self.sequence,
            "kind": self.kind,
            "at": self.at,
            "control_version": self.control_version,
            "principal": self.principal,
            "origin": self.origin,
            "payload": dict(self.payload),
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "GoalEvent":
        if not isinstance(record, Mapping):
            raise _refuse("invalid_goal", "goal event must be a mapping")
        require_version("goal event", record.get("schema_version"), (GOAL_SCHEMA_VERSION,))
        try:
            return cls(
                namespace=record["namespace"],
                session_id=record["session_id"],
                goal_id=record["goal_id"],
                sequence=record["sequence"],
                kind=record["kind"],
                at=record["at"],
                control_version=record["control_version"],
                principal=record["principal"],
                origin=record["origin"],
                payload=record.get("payload") or {},
                schema_version=record["schema_version"],
            )
        except KeyError as exc:
            raise _refuse("invalid_goal", f"goal event is missing {exc.args[0]!r}") from exc


@dataclass(frozen=True)
class GoalSnapshot:
    """A read-only view: current record plus bounded history."""

    goal: GoalRecord
    rounds: tuple[GoalRound, ...] = ()
    events: tuple[GoalEvent, ...] = ()


@dataclass(frozen=True)
class GoalRoundOutcome:
    """What one launcher observed for one run, without the transcript."""

    run_id: str
    status: RunStatus
    stop_code: str = ""
    error_code: str = ""
    detail: str = ""
    turns_used: int = 0

    def __post_init__(self) -> None:
        run_id = _text(self.run_id, "run_id")
        if not isinstance(self.status, RunStatus):
            try:
                status = RunStatus(str(self.status))
            except ValueError as exc:
                raise _refuse("invalid_goal", f"unknown run status {self.status!r}") from exc
        else:
            status = self.status
        if (
            isinstance(self.turns_used, bool)
            or not isinstance(self.turns_used, int)
            or self.turns_used < 0
        ):
            raise _refuse("invalid_goal", "turns_used must not be negative")
        turns_used = self.turns_used
        object.__setattr__(self, "run_id", run_id)
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "stop_code", _text(self.stop_code, "stop_code", allow_empty=True))
        object.__setattr__(
            self, "error_code", _text(self.error_code, "error_code", allow_empty=True)
        )
        object.__setattr__(self, "detail", _clip_detail(self.detail))
        object.__setattr__(self, "turns_used", turns_used)

    @property
    def terminal(self) -> bool:
        return self.status in _TERMINAL_RUN_STATUSES


@dataclass(frozen=True)
class GoalDriveReport:
    """The bounded result of one driver call."""

    goal: GoalRecord | None
    stop: GoalStop
    detail: str = ""
    rounds_started: int = 0
    rounds: tuple[GoalRound, ...] = ()
    last_outcome: GoalRoundOutcome | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.stop, GoalStop):
            try:
                stop = GoalStop(str(self.stop))
            except ValueError as exc:
                raise _refuse("invalid_goal", f"unknown goal stop {self.stop!r}") from exc
        else:
            stop = self.stop
        rounds_started = int(self.rounds_started)
        if rounds_started < 0:
            raise _refuse("invalid_goal", "rounds_started must not be negative")
        object.__setattr__(self, "stop", stop)
        object.__setattr__(self, "rounds_started", rounds_started)
        object.__setattr__(self, "rounds", tuple(self.rounds))
        object.__setattr__(self, "detail", _clip_detail(self.detail))


def goal_request_digest(operation: str, **fields: Any) -> str:
    """Canonical digest of one mutation intent, for idempotent replay."""
    return fingerprint({"operation": operation, **fields})


def apply_goal_action(
    record: GoalRecord,
    *,
    action: str,
    at: float,
    objective: str | None = None,
    summary: str | None = None,
    blocked_reason: str | None = None,
    max_rounds: int | None = None,
    origin: str = "host",
) -> GoalRecord:
    """Return the next record for one control action, or refuse it.

    The caller persists the result with a CAS on ``record.control_version``.
    This function never reads storage and never invents a principal.
    """
    action = _text(action, "action")
    at = _stamp(at)
    origin = _origin(origin)
    version = record.control_version + 1

    if action == "edit":
        if not record.live:
            raise _refuse("goal_terminal", f"a {record.status.value} goal cannot be edited")
        if objective is None:
            raise _refuse("invalid_goal", "edit requires objective")
        return replace(
            record,
            objective=_text(objective, "objective", max_bytes=GOAL_MAX_OBJECTIVE_BYTES),
            control_version=version,
            updated_at=at,
        )

    if action == "pause":
        if record.status is not GoalStatus.ACTIVE:
            raise _refuse(
                "invalid_goal" if record.live else "goal_terminal",
                f"only an active goal can be paused, got {record.status.value}",
            )
        return replace(record, status=GoalStatus.PAUSED, control_version=version, updated_at=at)

    if action == "resume":
        if record.status is GoalStatus.PAUSED:
            return replace(
                record, status=GoalStatus.ACTIVE, control_version=version, updated_at=at
            )
        if record.status is GoalStatus.BLOCKED:
            if origin != "host":
                raise _refuse(
                    "model_cannot_resume_blocked",
                    "a blocked goal may only be resumed by a trusted host action",
                )
            return replace(
                record,
                status=GoalStatus.ACTIVE,
                blocked_reason="",
                control_version=version,
                updated_at=at,
            )
        raise _refuse(
            "goal_terminal" if record.terminal else "invalid_goal",
            f"a {record.status.value} goal cannot be resumed",
        )

    if action == "complete":
        if record.status not in (GoalStatus.ACTIVE, GoalStatus.PAUSED):
            raise _refuse(
                "goal_terminal" if record.terminal else "invalid_goal",
                f"a {record.status.value} goal cannot be completed",
            )
        return replace(
            record,
            status=GoalStatus.COMPLETED,
            summary=_text(
                summary or "", "summary", max_bytes=GOAL_MAX_SUMMARY_BYTES, allow_empty=True
            ),
            control_version=version,
            updated_at=at,
        )

    if action == "blocked":
        if record.status is not GoalStatus.ACTIVE:
            raise _refuse(
                "goal_terminal" if record.terminal else "invalid_goal",
                f"only an active goal can be blocked, got {record.status.value}",
            )
        if blocked_reason is None or not str(blocked_reason).strip():
            raise _refuse("invalid_goal", "blocked requires a concrete blocked_reason")
        return replace(
            record,
            status=GoalStatus.BLOCKED,
            blocked_reason=_text(
                blocked_reason, "blocked_reason", max_bytes=GOAL_MAX_REASON_BYTES
            ),
            control_version=version,
            updated_at=at,
        )

    if action == "cancel":
        if origin != "host":
            raise _refuse("forbidden_action", "only a trusted host action may cancel a goal")
        if record.terminal:
            raise _refuse("goal_terminal", f"a {record.status.value} goal cannot be cancelled")
        return replace(record, status=GoalStatus.CANCELLED, control_version=version, updated_at=at)

    if action == "extend":
        if origin != "host":
            raise _refuse("forbidden_action", "only a trusted host action may extend max_rounds")
        if not record.live:
            raise _refuse("goal_terminal", f"a {record.status.value} goal cannot be extended")
        if max_rounds is None:
            raise _refuse("invalid_goal", "extend requires max_rounds")
        return replace(
            record, max_rounds=_max_rounds(max_rounds), control_version=version, updated_at=at
        )

    raise _refuse("invalid_goal", f"unknown goal action {action!r}")


def begin_round_record(
    record: GoalRecord, *, at: float, run_id: str
) -> tuple[GoalRecord, GoalRound]:
    """Mark one round started. Persist this **before** dispatching the run."""
    at = _stamp(at)
    run_id = _text(run_id, "run_id")
    if record.status is not GoalStatus.ACTIVE:
        raise _refuse(
            "goal_terminal" if record.terminal else "invalid_goal",
            f"only an active goal can start a round, got {record.status.value}",
        )
    if record.open_run_id is not None:
        raise _refuse("round_open", f"round {record.rounds_started} is still open")
    if record.rounds_started >= record.max_rounds:
        raise _refuse(
            "round_limit",
            f"goal reached max_rounds={record.max_rounds}; extend it explicitly to continue",
        )
    number = record.rounds_started + 1
    started = replace(
        record,
        rounds_started=number,
        open_run_id=run_id,
        last_run_id=run_id,
        control_version=record.control_version + 1,
        updated_at=at,
    )
    round_record = GoalRound(
        namespace=record.namespace,
        session_id=record.session_id,
        goal_id=record.goal_id,
        round=number,
        run_id=run_id,
        status=GoalRoundStatus.STARTED,
        started_at=at,
    )
    return started, round_record


def settle_round_record(
    record: GoalRecord,
    *,
    at: float,
    round: int,
    outcome: GoalRoundOutcome,
    started_at: float,
) -> tuple[GoalRecord, GoalRound]:
    """Record a terminal run outcome. Suspended/running are refused, not guessed."""
    at = _stamp(at)
    number = _positive_int(round, "round")
    if record.open_run_id != outcome.run_id:
        raise _refuse(
            "round_mismatch",
            f"run {outcome.run_id} is not the open round of {record.goal_id}",
        )
    if record.rounds_started != number:
        raise _refuse(
            "round_mismatch",
            f"round {number} is not the open round ({record.rounds_started})",
        )
    if not outcome.terminal:
        raise _refuse(
            "round_mismatch",
            f"a {outcome.status.value} run is not a terminal round outcome; "
            "resume the run and reconcile it first",
        )
    settled = replace(
        record,
        open_run_id=None,
        control_version=record.control_version + 1,
        updated_at=at,
    )
    round_record = GoalRound(
        namespace=record.namespace,
        session_id=record.session_id,
        goal_id=record.goal_id,
        round=number,
        run_id=outcome.run_id,
        status=GoalRoundStatus(outcome.status.value),
        started_at=_stamp(started_at, "started_at"),
        settled_at=at,
        stop_code=outcome.stop_code,
        error_code=outcome.error_code,
        detail=outcome.detail,
        turns_used=outcome.turns_used,
    )
    return settled, round_record


def abandon_round_record(
    record: GoalRecord,
    *,
    at: float,
    round: int,
    run_id: str,
    reason: str,
    started_at: float,
) -> tuple[GoalRecord, GoalRound]:
    """Clear an open round with a host-supplied reason, without guessing its run."""
    at = _stamp(at)
    number = _positive_int(round, "round")
    run_id = _text(run_id, "run_id")
    reason = _text(reason, "reason", max_bytes=GOAL_MAX_REASON_BYTES)
    if record.open_run_id != run_id:
        raise _refuse("round_mismatch", f"run {run_id} is not the open round")
    if record.rounds_started != number:
        raise _refuse(
            "round_mismatch", f"round {number} is not the open round ({record.rounds_started})"
        )
    cleared = replace(
        record,
        open_run_id=None,
        control_version=record.control_version + 1,
        updated_at=at,
    )
    round_record = GoalRound(
        namespace=record.namespace,
        session_id=record.session_id,
        goal_id=record.goal_id,
        round=number,
        run_id=run_id,
        status=GoalRoundStatus.ABANDONED,
        started_at=_stamp(started_at, "started_at"),
        settled_at=at,
        detail=reason,
    )
    return cleared, round_record
