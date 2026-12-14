"""Reference goal stores: one volatile, one SQLite.

Both implement the same contract. The SQLite store is deliberately independent
of the run store: a goal is control state, not a second execution ledger, and a
deployment that only needs goals should not have to adopt persistent tasks. A
host that wants goal facts in its own database implements
:class:`~yanxu_harness.goals.ports.GoalStore` instead; the contract is the same.

Read-only mode is a real mode, not a flag that only hides writes: it opens the
file with ``mode=ro``, never creates a directory or table, and refuses every
write path. A schema version this build does not know is refused rather than
migrated or guessed.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterator, Sequence

from ..errors import ContractError
from ..versioning import require_version
from .types import (
    GOAL_SCHEMA_VERSION,
    GoalEvent,
    GoalEventDraft,
    GoalRecord,
    GoalRefused,
    GoalRequest,
    GoalRound,
    GoalRoundStatus,
)

__all__ = ["GOAL_STORE_SCHEMA_VERSION", "MemoryGoalStore", "SqliteGoalStore"]

GOAL_STORE_SCHEMA_VERSION = 1

_GOAL_COLUMNS = (
    "namespace",
    "session_id",
    "goal_id",
    "status",
    "control_version",
    "objective",
    "max_rounds",
    "rounds_started",
    "origin",
    "created_by",
    "created_at",
    "updated_at",
    "blocked_reason",
    "summary",
    "open_run_id",
    "last_run_id",
    "schema_version",
)

_ROUND_COLUMNS = (
    "namespace",
    "session_id",
    "goal_id",
    "round",
    "run_id",
    "status",
    "started_at",
    "settled_at",
    "stop_code",
    "error_code",
    "detail",
    "turns_used",
    "usage_json",
    "schema_version",
)

_EVENT_COLUMNS = (
    "namespace",
    "session_id",
    "goal_id",
    "sequence",
    "kind",
    "at",
    "control_version",
    "principal",
    "origin",
    "payload_json",
    "schema_version",
)

_SQL_SELECT_GOAL = (
    "SELECT " + ", ".join(_GOAL_COLUMNS) + " FROM goal_records "
    "WHERE namespace = ? AND session_id = ? AND goal_id = ?"
)
_SQL_SELECT_LIVE = (
    "SELECT " + ", ".join(_GOAL_COLUMNS) + " FROM goal_records "
    "WHERE namespace = ? AND session_id = ? AND status IN ('active', 'paused')"
)


def _key(namespace: str, session_id: str, goal_id: str) -> tuple[str, str, str]:
    return (namespace, session_id, goal_id)


def _json_dumps(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def _json_loads(text: Any, what: str) -> Any:
    try:
        return json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ContractError(f"stored goal {what} is not valid JSON: {exc}") from exc


def _event_of(record: GoalRecord, draft: GoalEventDraft, sequence: int) -> GoalEvent:
    return GoalEvent(
        namespace=record.namespace,
        session_id=record.session_id,
        goal_id=record.goal_id,
        sequence=sequence,
        kind=draft.kind,
        at=draft.at,
        control_version=draft.control_version,
        principal=draft.principal,
        origin=draft.origin,
        payload=draft.payload,
    )


def _round_row(round_record: GoalRound) -> tuple[Any, ...]:
    return (
        round_record.namespace,
        round_record.session_id,
        round_record.goal_id,
        round_record.round,
        round_record.run_id,
        round_record.status.value,
        round_record.started_at,
        round_record.settled_at,
        round_record.stop_code,
        round_record.error_code,
        round_record.detail,
        round_record.turns_used,
        _json_dumps(dict(round_record.usage)),
        round_record.schema_version,
    )


class MemoryGoalStore:
    """A volatile reference store for tests and single-process deployments."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._records: dict[tuple[str, str, str], GoalRecord] = {}
        self._rounds: dict[tuple[str, str, str], dict[int, GoalRound]] = {}
        self._events: dict[tuple[str, str, str], list[GoalEvent]] = {}
        self._requests: dict[tuple[str, str, str], tuple[str, str]] = {}

    # -- helpers --------------------------------------------------------

    def _replay(
        self, namespace: str, session_id: str, request: GoalRequest
    ) -> GoalRecord | None:
        entry = self._requests.get((namespace, session_id, request.request_id))
        if entry is None:
            return None
        digest, goal_id = entry
        if digest != request.digest:
            raise GoalRefused(
                "request_id_conflict",
                f"request {request.request_id} already applied a different mutation",
            )
        record = self._records.get(_key(namespace, session_id, goal_id))
        if record is None:
            raise ContractError(
                f"request {request.request_id} references a goal that no longer exists"
            )
        return record

    def _remember(
        self, namespace: str, session_id: str, request: GoalRequest, goal_id: str
    ) -> None:
        self._requests[(namespace, session_id, request.request_id)] = (request.digest, goal_id)

    def _live(self, namespace: str, session_id: str) -> GoalRecord | None:
        for (ns, sid, _gid), record in self._records.items():
            if ns == namespace and sid == session_id and record.live:
                return record
        return None

    def _check_event_version(self, record: GoalRecord, events: Sequence[GoalEventDraft]) -> None:
        for event in events:
            if event.control_version != record.control_version:
                raise ContractError(
                    "a goal event must carry the control version of the record it describes"
                )

    def _apply_round(self, record: GoalRecord, round_record: GoalRound) -> None:
        bucket = self._rounds.setdefault(
            _key(record.namespace, record.session_id, record.goal_id), {}
        )
        existing = bucket.get(round_record.round)
        if existing is None:
            if round_record.status is not GoalRoundStatus.STARTED:
                raise GoalRefused(
                    "round_mismatch",
                    f"round {round_record.round} was never started; refusing to record an outcome",
                )
            bucket[round_record.round] = round_record
            return
        if existing.status is not GoalRoundStatus.STARTED:
            raise GoalRefused(
                "round_mismatch", f"round {round_record.round} is already settled"
            )
        if existing.run_id != round_record.run_id:
            raise GoalRefused(
                "round_mismatch",
                f"round {round_record.round} belongs to run {existing.run_id}, "
                f"not {round_record.run_id}",
            )
        bucket[round_record.round] = round_record

    # -- protocol -------------------------------------------------------

    async def create_goal(
        self, record: GoalRecord, *, event: GoalEventDraft, request: GoalRequest
    ) -> GoalRecord:
        async with self._lock:
            replay = self._replay(record.namespace, record.session_id, request)
            if replay is not None:
                return replay
            key = _key(record.namespace, record.session_id, record.goal_id)
            if key in self._records:
                raise GoalRefused("goal_conflict", f"goal {record.goal_id} already exists")
            if self._live(record.namespace, record.session_id) is not None:
                raise GoalRefused(
                    "goal_conflict",
                    "this session already has a live goal; complete, block or cancel it first",
                )
            if record.control_version != 1:
                raise ContractError("a new goal starts at control_version 1")
            self._check_event_version(record, (event,))
            self._records[key] = record
            self._rounds[key] = {}
            self._events[key] = [_event_of(record, event, 1)]
            self._remember(record.namespace, record.session_id, request, record.goal_id)
            return record

    async def read_goal(
        self, namespace: str, session_id: str, goal_id: str
    ) -> GoalRecord | None:
        async with self._lock:
            return self._records.get(_key(namespace, session_id, goal_id))

    async def read_live_goal(self, namespace: str, session_id: str) -> GoalRecord | None:
        async with self._lock:
            return self._live(namespace, session_id)

    async def replace_goal(
        self,
        expected_version: int,
        record: GoalRecord,
        *,
        events: Sequence[GoalEventDraft],
        round: GoalRound | None,
        request: GoalRequest,
    ) -> GoalRecord:
        async with self._lock:
            replay = self._replay(record.namespace, record.session_id, request)
            if replay is not None:
                return replay
            key = _key(record.namespace, record.session_id, record.goal_id)
            current = self._records.get(key)
            if current is None:
                raise GoalRefused("goal_not_found", f"goal {record.goal_id} does not exist")
            if current.control_version != expected_version:
                raise GoalRefused(
                    "version_conflict",
                    f"goal {record.goal_id} is at version {current.control_version}, "
                    f"not {expected_version}",
                )
            if record.control_version != expected_version + 1:
                raise ContractError(
                    "a replaced goal must advance control_version by exactly one"
                )
            if record.live:
                live = self._live(record.namespace, record.session_id)
                if live is not None and live.goal_id != record.goal_id:
                    raise GoalRefused(
                        "goal_conflict",
                        f"another live goal {live.goal_id} exists for this session",
                    )
            self._check_event_version(record, events)
            if round is not None:
                self._apply_round(record, round)
            bucket = self._events.setdefault(key, [])
            sequence = len(bucket) + 1
            for draft in events:
                bucket.append(_event_of(record, draft, sequence))
                sequence += 1
            self._records[key] = record
            self._remember(record.namespace, record.session_id, request, record.goal_id)
            return record

    async def read_rounds(
        self,
        namespace: str,
        session_id: str,
        goal_id: str,
        *,
        limit: int = 50,
    ) -> tuple[GoalRound, ...]:
        if limit <= 0:
            raise ContractError("read_rounds needs a positive limit")
        async with self._lock:
            bucket = self._rounds.get(_key(namespace, session_id, goal_id), {})
            ordered = [bucket[number] for number in sorted(bucket)]
            return tuple(ordered[-limit:])

    async def read_events(
        self,
        namespace: str,
        session_id: str,
        goal_id: str,
        *,
        after: int = 0,
        limit: int = 200,
    ) -> tuple[GoalEvent, ...]:
        if limit <= 0:
            raise ContractError("read_events needs a positive limit")
        async with self._lock:
            bucket = self._events.get(_key(namespace, session_id, goal_id), [])
            return tuple(item for item in bucket if item.sequence > after)[:limit]


_SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS goal_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS goal_records (
    namespace TEXT NOT NULL,
    session_id TEXT NOT NULL,
    goal_id TEXT NOT NULL,
    status TEXT NOT NULL,
    control_version INTEGER NOT NULL,
    objective TEXT NOT NULL,
    max_rounds INTEGER NOT NULL,
    rounds_started INTEGER NOT NULL,
    origin TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    blocked_reason TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    open_run_id TEXT,
    last_run_id TEXT,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, session_id, goal_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS goal_one_live_per_session
ON goal_records(namespace, session_id)
WHERE status IN ('active', 'paused');
CREATE TABLE IF NOT EXISTS goal_rounds (
    namespace TEXT NOT NULL,
    session_id TEXT NOT NULL,
    goal_id TEXT NOT NULL,
    round INTEGER NOT NULL,
    run_id TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at REAL NOT NULL,
    settled_at REAL,
    stop_code TEXT NOT NULL DEFAULT '',
    error_code TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    turns_used INTEGER NOT NULL DEFAULT 0,
    usage_json TEXT NOT NULL DEFAULT '{}',
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, session_id, goal_id, round)
);
CREATE TABLE IF NOT EXISTS goal_events (
    namespace TEXT NOT NULL,
    session_id TEXT NOT NULL,
    goal_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    kind TEXT NOT NULL,
    at REAL NOT NULL,
    control_version INTEGER NOT NULL,
    principal TEXT NOT NULL,
    origin TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, session_id, goal_id, sequence)
);
CREATE TABLE IF NOT EXISTS goal_requests (
    namespace TEXT NOT NULL,
    session_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    goal_id TEXT NOT NULL,
    digest TEXT NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (namespace, session_id, request_id)
);
"""


class SqliteGoalStore:
    """A durable reference store backed by one SQLite file (stdlib ``sqlite3``).

    The tables deliberately do not share names or a schema version with the run
    store or the task control store: a host can back up or delete goals on their
    own, and an older harness that never learned about goals ignores the file.
    """

    def __init__(
        self, path: str | Path, *, timeout: float = 5.0, read_only: bool = False
    ) -> None:
        self.path = Path(path)
        self.read_only = bool(read_only)
        self._lock = threading.RLock()
        if self.read_only:
            if str(self.path) == ":memory:" or not self.path.exists():
                raise ContractError(
                    f"no goal store at {self.path}; a reader does not create one"
                )
            self._connection = sqlite3.connect(
                f"file:{self.path}?mode=ro",
                uri=True,
                timeout=timeout,
                isolation_level=None,
                check_same_thread=False,
            )
            self._require_schema()
            return
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(
            str(self.path), timeout=timeout, isolation_level=None, check_same_thread=False
        )
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA synchronous=FULL")
        self._connection.execute("PRAGMA foreign_keys=ON")
        fresh = (
            self._connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'goal_records'"
            ).fetchone()
            is None
        )
        self._connection.executescript(_SQLITE_SCHEMA)
        self._register_schema(fresh=fresh)

    # -- schema ---------------------------------------------------------

    def _register_schema(self, *, fresh: bool) -> None:
        row = self._connection.execute(
            "SELECT value FROM goal_meta WHERE key = 'schema_version'"
        ).fetchone()
        if row is None:
            if not fresh:
                raise ContractError(
                    f"{self.path} has goal tables but no recorded schema version; "
                    "refusing to guess at the layout"
                )
            self._connection.execute(
                "INSERT INTO goal_meta(key, value) VALUES ('schema_version', ?)",
                (_json_dumps(GOAL_STORE_SCHEMA_VERSION),),
            )
            return
        require_version(
            "goal store schema",
            _json_loads(row[0], "schema version"),
            (GOAL_STORE_SCHEMA_VERSION,),
        )

    def _require_schema(self) -> None:
        try:
            row = self._connection.execute(
                "SELECT value FROM goal_meta WHERE key = 'schema_version'"
            ).fetchone()
        except sqlite3.OperationalError as exc:
            raise ContractError(
                f"{self.path} has no goal schema; this build refuses to guess at it"
            ) from exc
        if row is None:
            raise ContractError(
                f"{self.path} has no recorded goal schema version; refusing to guess"
            )
        require_version(
            "goal store schema",
            _json_loads(row[0], "schema version"),
            (GOAL_STORE_SCHEMA_VERSION,),
        )

    def _refuse_write(self) -> None:
        if self.read_only:
            raise ContractError(f"goal store {self.path} is open read-only")

    @contextlib.contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        self._refuse_write()
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield self._connection
            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise
            else:
                self._connection.execute("COMMIT")

    # -- row decoding ---------------------------------------------------

    @staticmethod
    def _goal_row(row: Sequence[Any]) -> GoalRecord:
        values = dict(zip(_GOAL_COLUMNS, row))
        return GoalRecord.from_record(values)

    @staticmethod
    def _round_row(row: Sequence[Any]) -> GoalRound:
        values = dict(zip(_ROUND_COLUMNS, row))
        values["usage"] = _json_loads(values.pop("usage_json", "{}"), "round usage")
        return GoalRound.from_record(values)

    @staticmethod
    def _event_row(row: Sequence[Any]) -> GoalEvent:
        values = dict(zip(_EVENT_COLUMNS, row))
        values["payload"] = _json_loads(values.pop("payload_json", "{}"), "event payload")
        return GoalEvent.from_record(values)

    def _read_goal(
        self, connection: sqlite3.Connection, namespace: str, session_id: str, goal_id: str
    ) -> GoalRecord | None:
        row = connection.execute(_SQL_SELECT_GOAL, (namespace, session_id, goal_id)).fetchone()
        return None if row is None else self._goal_row(row)

    def _replay(
        self,
        connection: sqlite3.Connection,
        namespace: str,
        session_id: str,
        request: GoalRequest,
    ) -> GoalRecord | None:
        row = connection.execute(
            "SELECT digest, goal_id FROM goal_requests "
            "WHERE namespace = ? AND session_id = ? AND request_id = ?",
            (namespace, session_id, request.request_id),
        ).fetchone()
        if row is None:
            return None
        digest, goal_id = str(row[0]), str(row[1])
        if digest != request.digest:
            raise GoalRefused(
                "request_id_conflict",
                f"request {request.request_id} already applied a different mutation",
            )
        record = self._read_goal(connection, namespace, session_id, goal_id)
        if record is None:
            raise ContractError(
                f"request {request.request_id} references a goal that no longer exists"
            )
        return record

    def _remember(
        self,
        connection: sqlite3.Connection,
        record: GoalRecord,
        request: GoalRequest,
    ) -> None:
        connection.execute(
            "INSERT INTO goal_requests(namespace, session_id, request_id, goal_id, digest, at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                record.namespace,
                record.session_id,
                request.request_id,
                record.goal_id,
                request.digest,
                request.at,
            ),
        )

    def _check_live_conflict(
        self, connection: sqlite3.Connection, record: GoalRecord
    ) -> None:
        if not record.live:
            return
        row = connection.execute(
            "SELECT goal_id FROM goal_records WHERE namespace = ? AND session_id = ? "
            "AND status IN ('active', 'paused') AND goal_id != ?",
            (record.namespace, record.session_id, record.goal_id),
        ).fetchone()
        if row is not None:
            raise GoalRefused(
                "goal_conflict", f"another live goal {row[0]} exists for this session"
            )

    def _append_events(
        self,
        connection: sqlite3.Connection,
        record: GoalRecord,
        events: Sequence[GoalEventDraft],
    ) -> None:
        row = connection.execute(
            "SELECT COALESCE(MAX(sequence), 0) FROM goal_events "
            "WHERE namespace = ? AND session_id = ? AND goal_id = ?",
            (record.namespace, record.session_id, record.goal_id),
        ).fetchone()
        sequence = int(row[0]) + 1
        for draft in events:
            if draft.control_version != record.control_version:
                raise ContractError(
                    "a goal event must carry the control version of the record it describes"
                )
            connection.execute(
                "INSERT INTO goal_events(namespace, session_id, goal_id, sequence, kind, at, "
                "control_version, principal, origin, payload_json, schema_version) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record.namespace,
                    record.session_id,
                    record.goal_id,
                    sequence,
                    draft.kind,
                    draft.at,
                    draft.control_version,
                    draft.principal,
                    draft.origin,
                    _json_dumps(dict(draft.payload)),
                    GOAL_SCHEMA_VERSION,
                ),
            )
            sequence += 1

    def _apply_round(
        self,
        connection: sqlite3.Connection,
        record: GoalRecord,
        round_record: GoalRound,
    ) -> None:
        row = connection.execute(
            "SELECT status, run_id FROM goal_rounds "
            "WHERE namespace = ? AND session_id = ? AND goal_id = ? AND round = ?",
            (
                record.namespace,
                record.session_id,
                record.goal_id,
                round_record.round,
            ),
        ).fetchone()
        if row is None:
            if round_record.status is not GoalRoundStatus.STARTED:
                raise GoalRefused(
                    "round_mismatch",
                    f"round {round_record.round} was never started; refusing an outcome",
                )
            connection.execute(
                "INSERT INTO goal_rounds(" + ", ".join(_ROUND_COLUMNS) + ") VALUES ("
                + ", ".join("?" for _ in _ROUND_COLUMNS)
                + ")",
                _round_row(round_record),
            )
            return
        if str(row[0]) != GoalRoundStatus.STARTED.value:
            raise GoalRefused(
                "round_mismatch", f"round {round_record.round} is already settled"
            )
        if str(row[1]) != round_record.run_id:
            raise GoalRefused(
                "round_mismatch",
                f"round {round_record.round} belongs to run {row[1]}, not {round_record.run_id}",
            )
        connection.execute(
            "UPDATE goal_rounds SET status = ?, started_at = ?, settled_at = ?, stop_code = ?, "
            "error_code = ?, detail = ?, turns_used = ?, usage_json = ?, schema_version = ? "
            "WHERE namespace = ? AND session_id = ? AND goal_id = ? AND round = ?",
            (
                round_record.status.value,
                round_record.started_at,
                round_record.settled_at,
                round_record.stop_code,
                round_record.error_code,
                round_record.detail,
                round_record.turns_used,
                _json_dumps(dict(round_record.usage)),
                round_record.schema_version,
                record.namespace,
                record.session_id,
                record.goal_id,
                round_record.round,
            ),
        )

    # -- protocol -------------------------------------------------------

    async def create_goal(
        self, record: GoalRecord, *, event: GoalEventDraft, request: GoalRequest
    ) -> GoalRecord:
        with self._write() as connection:
            replay = self._replay(connection, record.namespace, record.session_id, request)
            if replay is not None:
                return replay
            existing = self._read_goal(
                connection, record.namespace, record.session_id, record.goal_id
            )
            if existing is not None:
                raise GoalRefused("goal_conflict", f"goal {record.goal_id} already exists")
            self._check_live_conflict(connection, record)
            if record.control_version != 1:
                raise ContractError("a new goal starts at control_version 1")
            connection.execute(
                "INSERT INTO goal_records(" + ", ".join(_GOAL_COLUMNS) + ") VALUES ("
                + ", ".join("?" for _ in _GOAL_COLUMNS)
                + ")",
                tuple(getattr(record, name) if name != "status" else record.status.value
                      for name in _GOAL_COLUMNS),
            )
            self._append_events(connection, record, (event,))
            self._remember(connection, record, request)
            return record

    async def read_goal(
        self, namespace: str, session_id: str, goal_id: str
    ) -> GoalRecord | None:
        with self._lock:
            return self._read_goal(self._connection, namespace, session_id, goal_id)

    async def read_live_goal(self, namespace: str, session_id: str) -> GoalRecord | None:
        with self._lock:
            row = self._connection.execute(
                _SQL_SELECT_LIVE, (namespace, session_id)
            ).fetchone()
            return None if row is None else self._goal_row(row)

    async def replace_goal(
        self,
        expected_version: int,
        record: GoalRecord,
        *,
        events: Sequence[GoalEventDraft],
        round: GoalRound | None,
        request: GoalRequest,
    ) -> GoalRecord:
        with self._write() as connection:
            replay = self._replay(connection, record.namespace, record.session_id, request)
            if replay is not None:
                return replay
            current = self._read_goal(
                connection, record.namespace, record.session_id, record.goal_id
            )
            if current is None:
                raise GoalRefused("goal_not_found", f"goal {record.goal_id} does not exist")
            if current.control_version != expected_version:
                raise GoalRefused(
                    "version_conflict",
                    f"goal {record.goal_id} is at version {current.control_version}, "
                    f"not {expected_version}",
                )
            if record.control_version != expected_version + 1:
                raise ContractError(
                    "a replaced goal must advance control_version by exactly one"
                )
            self._check_live_conflict(connection, record)
            connection.execute(
                "UPDATE goal_records SET status = ?, control_version = ?, objective = ?, "
                "max_rounds = ?, rounds_started = ?, origin = ?, created_by = ?, "
                "created_at = ?, updated_at = ?, blocked_reason = ?, summary = ?, "
                "open_run_id = ?, last_run_id = ?, schema_version = ? "
                "WHERE namespace = ? AND session_id = ? AND goal_id = ? "
                "AND control_version = ?",
                (
                    record.status.value,
                    record.control_version,
                    record.objective,
                    record.max_rounds,
                    record.rounds_started,
                    record.origin,
                    record.created_by,
                    record.created_at,
                    record.updated_at,
                    record.blocked_reason,
                    record.summary,
                    record.open_run_id,
                    record.last_run_id,
                    record.schema_version,
                    record.namespace,
                    record.session_id,
                    record.goal_id,
                    expected_version,
                ),
            )
            if round is not None:
                self._apply_round(connection, record, round)
            self._append_events(connection, record, events)
            self._remember(connection, record, request)
            return record

    async def read_rounds(
        self,
        namespace: str,
        session_id: str,
        goal_id: str,
        *,
        limit: int = 50,
    ) -> tuple[GoalRound, ...]:
        if limit <= 0:
            raise ContractError("read_rounds needs a positive limit")
        with self._lock:
            rows = self._connection.execute(
                "SELECT " + ", ".join(_ROUND_COLUMNS) + " FROM goal_rounds "
                "WHERE namespace = ? AND session_id = ? AND goal_id = ? "
                "ORDER BY round DESC LIMIT ?",
                (namespace, session_id, goal_id, limit),
            ).fetchall()
            return tuple(self._round_row(row) for row in reversed(rows))

    async def read_events(
        self,
        namespace: str,
        session_id: str,
        goal_id: str,
        *,
        after: int = 0,
        limit: int = 200,
    ) -> tuple[GoalEvent, ...]:
        if limit <= 0:
            raise ContractError("read_events needs a positive limit")
        with self._lock:
            rows = self._connection.execute(
                "SELECT " + ", ".join(_EVENT_COLUMNS) + " FROM goal_events "
                "WHERE namespace = ? AND session_id = ? AND goal_id = ? AND sequence > ? "
                "ORDER BY sequence ASC LIMIT ?",
                (namespace, session_id, goal_id, int(after), limit),
            ).fetchall()
            return tuple(self._event_row(row) for row in rows)

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    def __enter__(self) -> "SqliteGoalStore":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()
