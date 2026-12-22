"""Volatile and SQLite reference implementations of :class:`~yanxu_harness.groups.ports.GroupStore`.

``SqliteGroupStore`` supports two explicit modes — never mixing them silently:

* **Standalone** (``SqliteGroupStore(path)``): owns its own SQLite file and lock for
  pure topology/evaluation/inspection workloads.
* **Attached** (``SqliteGroupStore.attach(control_store)``): composes over an existing
  :class:`~yanxu_harness.tasks.inbox.SqliteControlStore` connection and lock without
  adding a fifth mixin, enabling single-transaction commits with ``PeerMessagingStore``.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from ..errors import ContractError
from ..storage.ports import Durability, StorageConflict
from ..tasks.types import GroupStatus
from ..versioning import require_version
from .types import (
    GROUP_SCHEMA_VERSION,
    ActorProfile,
    GroupSnapshot,
    GroupTurnRecord,
    HandoffReceipt,
    ModeratorInstruction,
    TopologyKind,
    TurnCircuitBreaker,
)

__all__ = [
    "GROUP_STORE_SCHEMA_VERSION",
    "SUPPORTED_GROUP_STORE_VERSIONS",
    "MemoryGroupStore",
    "SqliteGroupStore",
]

GROUP_STORE_SCHEMA_VERSION = 1
SUPPORTED_GROUP_STORE_VERSIONS: tuple[int, ...] = (1,)

_GROUP_SCHEMA = """
CREATE TABLE IF NOT EXISTS group_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS group_profiles (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    profile_id TEXT NOT NULL,
    profile_digest TEXT NOT NULL,
    record_json TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id, profile_id)
);
CREATE TABLE IF NOT EXISTS group_snapshots (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    control_version INTEGER NOT NULL,
    topology_kind TEXT NOT NULL,
    status TEXT NOT NULL,
    turn_seq INTEGER NOT NULL,
    branch_epoch INTEGER NOT NULL DEFAULT 0,
    stop_code TEXT NOT NULL DEFAULT '',
    state_json TEXT NOT NULL,
    breaker_json TEXT NOT NULL,
    updated_at REAL NOT NULL,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id)
);
CREATE TABLE IF NOT EXISTS group_turns (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    turn_seq INTEGER NOT NULL,
    round_index INTEGER NOT NULL,
    actor_ids_json TEXT NOT NULL,
    topology_status TEXT NOT NULL,
    input_digest TEXT NOT NULL DEFAULT '',
    output_digest TEXT NOT NULL DEFAULT '',
    causation_event_id TEXT NOT NULL DEFAULT '',
    branch_epoch INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id, turn_seq)
);
CREATE TABLE IF NOT EXISTS group_handoffs (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    handoff_id TEXT NOT NULL,
    turn_seq INTEGER NOT NULL,
    from_actor_id TEXT NOT NULL,
    to_actor_id TEXT NOT NULL,
    context_digest TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    created_at REAL NOT NULL,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id, handoff_id)
);
CREATE TABLE IF NOT EXISTS group_interventions (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    intervention_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    kind TEXT NOT NULL,
    actor TEXT NOT NULL,
    reason TEXT NOT NULL,
    target_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id, intervention_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS group_interventions_idem
    ON group_interventions(namespace, group_id, idempotency_key);
"""


class MemoryGroupStore:
    """Volatile reference implementation of :class:`GroupStore`."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._profiles: dict[tuple[str, str, str], ActorProfile] = {}
        self._snapshots: dict[tuple[str, str], GroupSnapshot] = {}
        self._turns: dict[tuple[str, str], list[GroupTurnRecord]] = {}
        self._handoffs: dict[tuple[str, str], list[HandoffReceipt]] = {}
        self._interventions: dict[tuple[str, str], list[ModeratorInstruction]] = {}
        self._intervention_idem: dict[tuple[str, str, str], ModeratorInstruction] = {}

    @property
    def durability(self) -> Durability:
        return Durability.VOLATILE

    @property
    def attached_to(self) -> Any:
        return None

    async def put_profile(
        self, namespace: str, group_id: str, profile: ActorProfile
    ) -> ActorProfile:
        with self._lock:
            self._profiles[(namespace, group_id, profile.profile_id)] = profile
            return profile

    async def read_profile(
        self, namespace: str, group_id: str, profile_id: str
    ) -> ActorProfile | None:
        with self._lock:
            return self._profiles.get((namespace, group_id, profile_id))

    async def save_snapshot(
        self, snapshot: GroupSnapshot, *, expected_control_version: int | None
    ) -> GroupSnapshot:
        with self._lock:
            key = (snapshot.namespace, snapshot.group_id)
            current = self._snapshots.get(key)
            current_ver = None if current is None else current.control_version
            if expected_control_version is None:
                if current_ver is not None:
                    raise StorageConflict(
                        f"group:{snapshot.namespace}:{snapshot.group_id}",
                        f"snapshot exists at control_version {current_ver}; expected None",
                    )
            elif current_ver != expected_control_version:
                raise StorageConflict(
                    f"group:{snapshot.namespace}:{snapshot.group_id}",
                    f"stored control_version {current_ver!r} != expected {expected_control_version!r}",
                )
            self._snapshots[key] = snapshot
            return snapshot

    async def read_snapshot(self, namespace: str, group_id: str) -> GroupSnapshot | None:
        with self._lock:
            return self._snapshots.get((namespace, group_id))

    async def append_turn(self, turn: GroupTurnRecord) -> GroupTurnRecord:
        with self._lock:
            key = (turn.namespace, turn.group_id)
            turns = self._turns.setdefault(key, [])
            if any(item.turn_seq == turn.turn_seq for item in turns):
                raise StorageConflict(
                    f"group_turn:{turn.namespace}:{turn.group_id}:{turn.turn_seq}",
                    "turn_seq already exists",
                )
            turns.append(turn)
            turns.sort(key=lambda item: item.turn_seq)
            return turn

    async def read_turns(
        self, namespace: str, group_id: str, *, after_turn_seq: int = -1, limit: int = 200
    ) -> tuple[GroupTurnRecord, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")
        with self._lock:
            return tuple(
                item
                for item in self._turns.get((namespace, group_id), [])
                if item.turn_seq > after_turn_seq
            )[:limit]

    async def record_handoff(self, receipt: HandoffReceipt) -> HandoffReceipt:
        with self._lock:
            items = self._handoffs.setdefault((receipt.namespace, receipt.group_id), [])
            for existing in items:
                if existing.handoff_id == receipt.handoff_id:
                    return existing
            items.append(receipt)
            return receipt

    async def read_handoffs(
        self, namespace: str, group_id: str, *, limit: int = 200
    ) -> tuple[HandoffReceipt, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")
        with self._lock:
            return tuple(self._handoffs.get((namespace, group_id), [])[:limit])

    async def record_intervention(
        self, instruction: ModeratorInstruction
    ) -> tuple[ModeratorInstruction, bool]:
        with self._lock:
            ikey = (instruction.namespace, instruction.group_id, instruction.idempotency_key)
            existing = self._intervention_idem.get(ikey)
            if existing is not None:
                if existing.kind != instruction.kind or existing.target != instruction.target:
                    raise ContractError(
                        f"intervention idempotency_key {instruction.idempotency_key!r} reused "
                        "with different content"
                    )
                return existing, True
            self._intervention_idem[ikey] = instruction
            self._interventions.setdefault(
                (instruction.namespace, instruction.group_id), []
            ).append(instruction)
            return instruction, False

    async def read_interventions(
        self, namespace: str, group_id: str, *, limit: int = 200
    ) -> tuple[ModeratorInstruction, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")
        with self._lock:
            return tuple(self._interventions.get((namespace, group_id), [])[:limit])


class SqliteGroupStore:
    """Durable SQLite :class:`GroupStore`, standalone or composed onto ``SqliteControlStore``."""

    def __init__(
        self,
        path: str | Path,
        *,
        timeout: float = 5.0,
        read_only: bool = False,
        _connection: sqlite3.Connection | None = None,
        _lock: threading.RLock | None = None,
        _owner: Any = None,
    ) -> None:
        self.path = Path(path)
        self.read_only = bool(read_only)
        self._owner = _owner
        self._lock = _lock if _lock is not None else threading.RLock()
        if _connection is not None:
            self._connection = _connection
            if self.read_only:
                self._require_schema_version()
            else:
                with self._lock:
                    self._connection.executescript(_GROUP_SCHEMA)
                    self._register_schema_version()
            return
        if self.read_only:
            if str(self.path) == ":memory:" or not self.path.exists():
                raise ContractError(
                    f"no group store at {self.path}; a reader does not create one"
                )
            self._connection = sqlite3.connect(
                f"file:{self.path}?mode=ro",
                uri=True,
                timeout=timeout,
                isolation_level=None,
                check_same_thread=False,
            )
            self._require_schema_version()
            return
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(
            str(self.path), timeout=timeout, isolation_level=None, check_same_thread=False
        )
        self._connection.execute("PRAGMA journal_mode=WAL")
        self._connection.execute("PRAGMA synchronous=FULL")
        self._connection.executescript(_GROUP_SCHEMA)
        self._register_schema_version()

    @classmethod
    def attach(cls, control_store: Any) -> "SqliteGroupStore":
        """Compose onto an existing ``SqliteControlStore`` connection (no extra mixin)."""
        connection = getattr(control_store, "_connection", None)
        lock = getattr(control_store, "_lock", None)
        path = getattr(control_store, "path", None)
        if connection is None or lock is None or path is None:
            raise ContractError(
                "SqliteGroupStore.attach requires a SqliteControlStore-compatible owner "
                "exposing path, _connection, and _lock"
            )
        return cls(
            path,
            read_only=bool(getattr(control_store, "read_only", False)),
            _connection=connection,
            _lock=lock,
            _owner=control_store,
        )

    @property
    def attached_to(self) -> Any:
        return self._owner

    @property
    def durability(self) -> Durability:
        return Durability.DURABLE

    def close(self) -> None:
        if self._owner is not None:
            return
        with self._lock:
            self._connection.close()

    def __enter__(self) -> "SqliteGroupStore":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _require_schema_version(self) -> None:
        try:
            row = self._connection.execute(
                "SELECT value FROM group_meta WHERE key = 'group_schema_version'"
            ).fetchone()
        except sqlite3.OperationalError:
            row = None
        if row is None:
            raise ContractError(
                f"{self.path} has no recorded group schema version; refusing to guess"
            )
        require_version("group store schema", json.loads(row[0]), SUPPORTED_GROUP_STORE_VERSIONS)

    def _register_schema_version(self) -> None:
        row = self._connection.execute(
            "SELECT value FROM group_meta WHERE key = 'group_schema_version'"
        ).fetchone()
        if row is None:
            self._connection.execute(
                "INSERT INTO group_meta(key, value) VALUES ('group_schema_version', ?)",
                (str(GROUP_STORE_SCHEMA_VERSION),),
            )
            return
        require_version("group store schema", json.loads(row[0]), SUPPORTED_GROUP_STORE_VERSIONS)

    def _in_tx(self, work: Any) -> Any:
        if self.read_only:
            raise ContractError(f"{self.path} was opened read-only; writes are refused")
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                result = work()
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
            self._connection.execute("COMMIT")
            return result

    def _read(self, work: Any) -> Any:
        with self._lock:
            return work()

    # -- locked helpers (shared with GroupDriver single-tx commits) --------------------

    def _read_snapshot_locked(self, namespace: str, group_id: str) -> GroupSnapshot | None:
        row = self._connection.execute(
            "SELECT namespace, group_id, control_version, topology_kind, status, turn_seq, "
            "branch_epoch, stop_code, state_json, breaker_json, updated_at, schema_version "
            "FROM group_snapshots WHERE namespace = ? AND group_id = ?",
            (namespace, group_id),
        ).fetchone()
        if row is None:
            return None
        return GroupSnapshot(
            namespace=str(row[0]),
            group_id=str(row[1]),
            control_version=int(row[2]),
            topology_kind=TopologyKind(str(row[3])),
            status=GroupStatus(str(row[4])),
            turn_seq=int(row[5]),
            branch_epoch=int(row[6]),
            stop_code=str(row[7]),
            topology_state=json.loads(row[8]),
            breaker=TurnCircuitBreaker.from_record(json.loads(row[9])),
            updated_at=float(row[10]),
            schema_version=int(row[11]),
        )

    def _save_snapshot_locked(
        self, snapshot: GroupSnapshot, *, expected_control_version: int | None
    ) -> GroupSnapshot:
        current = self._read_snapshot_locked(snapshot.namespace, snapshot.group_id)
        current_ver = None if current is None else current.control_version
        if expected_control_version is None:
            if current_ver is not None:
                raise StorageConflict(
                    f"group:{snapshot.namespace}:{snapshot.group_id}",
                    f"snapshot exists at control_version {current_ver}; expected None",
                )
        elif current_ver != expected_control_version:
            raise StorageConflict(
                f"group:{snapshot.namespace}:{snapshot.group_id}",
                f"stored control_version {current_ver!r} != expected {expected_control_version!r}",
            )
        self._connection.execute(
            "INSERT INTO group_snapshots(namespace, group_id, control_version, topology_kind, "
            "status, turn_seq, branch_epoch, stop_code, state_json, breaker_json, updated_at, "
            "schema_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(namespace, group_id) DO UPDATE SET "
            "control_version=excluded.control_version, topology_kind=excluded.topology_kind, "
            "status=excluded.status, turn_seq=excluded.turn_seq, branch_epoch=excluded.branch_epoch, "
            "stop_code=excluded.stop_code, state_json=excluded.state_json, "
            "breaker_json=excluded.breaker_json, updated_at=excluded.updated_at, "
            "schema_version=excluded.schema_version",
            (
                snapshot.namespace,
                snapshot.group_id,
                snapshot.control_version,
                snapshot.topology_kind.value,
                snapshot.status.value,
                snapshot.turn_seq,
                snapshot.branch_epoch,
                snapshot.stop_code,
                json.dumps(dict(snapshot.topology_state), ensure_ascii=False, sort_keys=True),
                json.dumps(dict(snapshot.breaker.to_record()), ensure_ascii=False, sort_keys=True),
                snapshot.updated_at or time.time(),
                snapshot.schema_version,
            ),
        )
        return snapshot

    def _append_turn_locked(self, turn: GroupTurnRecord) -> GroupTurnRecord:
        try:
            self._connection.execute(
                "INSERT INTO group_turns(namespace, group_id, turn_seq, round_index, actor_ids_json, "
                "topology_status, input_digest, output_digest, causation_event_id, branch_epoch, "
                "created_at, schema_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    turn.namespace,
                    turn.group_id,
                    turn.turn_seq,
                    turn.round_index,
                    json.dumps(list(turn.actor_ids), ensure_ascii=False),
                    turn.topology_status,
                    turn.input_digest,
                    turn.output_digest,
                    turn.causation_event_id,
                    turn.branch_epoch,
                    turn.created_at or time.time(),
                    turn.schema_version,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise StorageConflict(
                f"group_turn:{turn.namespace}:{turn.group_id}:{turn.turn_seq}",
                "turn_seq already exists",
            ) from exc
        return turn

    def _record_handoff_locked(self, receipt: HandoffReceipt) -> HandoffReceipt:
        row = self._connection.execute(
            "SELECT handoff_id, namespace, group_id, turn_seq, from_actor_id, to_actor_id, "
            "context_digest, status, created_at, schema_version FROM group_handoffs "
            "WHERE namespace = ? AND group_id = ? AND handoff_id = ?",
            (receipt.namespace, receipt.group_id, receipt.handoff_id),
        ).fetchone()
        if row is not None:
            return HandoffReceipt(
                handoff_id=str(row[0]),
                namespace=str(row[1]),
                group_id=str(row[2]),
                turn_seq=int(row[3]),
                from_actor_id=str(row[4]),
                to_actor_id=str(row[5]),
                context_digest=str(row[6]),
                status=str(row[7]),
                created_at=float(row[8]),
                schema_version=int(row[9]),
            )
        self._connection.execute(
            "INSERT INTO group_handoffs(namespace, group_id, handoff_id, turn_seq, from_actor_id, "
            "to_actor_id, context_digest, status, created_at, schema_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                receipt.namespace,
                receipt.group_id,
                receipt.handoff_id,
                receipt.turn_seq,
                receipt.from_actor_id,
                receipt.to_actor_id,
                receipt.context_digest,
                receipt.status,
                receipt.created_at or time.time(),
                receipt.schema_version,
            ),
        )
        return receipt

    def _record_intervention_locked(
        self, instruction: ModeratorInstruction
    ) -> tuple[ModeratorInstruction, bool]:
        row = self._connection.execute(
            "SELECT intervention_id, namespace, group_id, idempotency_key, kind, actor, reason, "
            "target_json, created_at, schema_version FROM group_interventions "
            "WHERE namespace = ? AND group_id = ? AND idempotency_key = ?",
            (instruction.namespace, instruction.group_id, instruction.idempotency_key),
        ).fetchone()
        if row is not None:
            existing = ModeratorInstruction(
                intervention_id=str(row[0]),
                namespace=str(row[1]),
                group_id=str(row[2]),
                idempotency_key=str(row[3]),
                kind=str(row[4]),
                actor=str(row[5]),
                reason=str(row[6]),
                target=json.loads(row[7]),
                created_at=float(row[8]),
                schema_version=int(row[9]),
            )
            if existing.kind != instruction.kind or existing.target != instruction.target:
                raise ContractError(
                    f"intervention idempotency_key {instruction.idempotency_key!r} reused "
                    "with different content"
                )
            return existing, True
        self._connection.execute(
            "INSERT INTO group_interventions(namespace, group_id, intervention_id, idempotency_key, "
            "kind, actor, reason, target_json, created_at, schema_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                instruction.namespace,
                instruction.group_id,
                instruction.intervention_id,
                instruction.idempotency_key,
                instruction.kind,
                instruction.actor,
                instruction.reason,
                json.dumps(dict(instruction.target), ensure_ascii=False, sort_keys=True),
                instruction.created_at or time.time(),
                instruction.schema_version,
            ),
        )
        return instruction, False

    # -- async GroupStore port ---------------------------------------------------------

    async def put_profile(
        self, namespace: str, group_id: str, profile: ActorProfile
    ) -> ActorProfile:
        def work() -> ActorProfile:
            self._connection.execute(
                "INSERT INTO group_profiles(namespace, group_id, profile_id, profile_digest, "
                "record_json, schema_version) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(namespace, group_id, profile_id) DO UPDATE SET "
                "profile_digest=excluded.profile_digest, record_json=excluded.record_json, "
                "schema_version=excluded.schema_version",
                (
                    namespace,
                    group_id,
                    profile.profile_id,
                    profile.digest,
                    json.dumps(dict(profile.to_record()), ensure_ascii=False, sort_keys=True),
                    profile.schema_version,
                ),
            )
            return profile

        return await asyncio.to_thread(self._in_tx, work)

    async def read_profile(
        self, namespace: str, group_id: str, profile_id: str
    ) -> ActorProfile | None:
        def work() -> ActorProfile | None:
            row = self._connection.execute(
                "SELECT record_json FROM group_profiles "
                "WHERE namespace = ? AND group_id = ? AND profile_id = ?",
                (namespace, group_id, profile_id),
            ).fetchone()
            return None if row is None else ActorProfile.from_record(json.loads(row[0]))

        return await asyncio.to_thread(self._read, work)

    async def save_snapshot(
        self, snapshot: GroupSnapshot, *, expected_control_version: int | None
    ) -> GroupSnapshot:
        return await asyncio.to_thread(
            self._in_tx,
            lambda: self._save_snapshot_locked(
                snapshot, expected_control_version=expected_control_version
            ),
        )

    async def read_snapshot(self, namespace: str, group_id: str) -> GroupSnapshot | None:
        return await asyncio.to_thread(
            self._read, lambda: self._read_snapshot_locked(namespace, group_id)
        )

    async def append_turn(self, turn: GroupTurnRecord) -> GroupTurnRecord:
        return await asyncio.to_thread(self._in_tx, lambda: self._append_turn_locked(turn))

    async def read_turns(
        self, namespace: str, group_id: str, *, after_turn_seq: int = -1, limit: int = 200
    ) -> tuple[GroupTurnRecord, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")

        def work() -> tuple[GroupTurnRecord, ...]:
            rows = self._connection.execute(
                "SELECT namespace, group_id, turn_seq, round_index, actor_ids_json, "
                "topology_status, input_digest, output_digest, causation_event_id, branch_epoch, "
                "created_at, schema_version FROM group_turns "
                "WHERE namespace = ? AND group_id = ? AND turn_seq > ? "
                "ORDER BY turn_seq ASC LIMIT ?",
                (namespace, group_id, after_turn_seq, limit),
            ).fetchall()
            return tuple(
                GroupTurnRecord(
                    namespace=str(row[0]),
                    group_id=str(row[1]),
                    turn_seq=int(row[2]),
                    round_index=int(row[3]),
                    actor_ids=tuple(json.loads(row[4])),
                    topology_status=str(row[5]),
                    input_digest=str(row[6]),
                    output_digest=str(row[7]),
                    causation_event_id=str(row[8]),
                    branch_epoch=int(row[9]),
                    created_at=float(row[10]),
                    schema_version=int(row[11]),
                )
                for row in rows
            )

        return await asyncio.to_thread(self._read, work)

    async def record_handoff(self, receipt: HandoffReceipt) -> HandoffReceipt:
        return await asyncio.to_thread(self._in_tx, lambda: self._record_handoff_locked(receipt))

    async def read_handoffs(
        self, namespace: str, group_id: str, *, limit: int = 200
    ) -> tuple[HandoffReceipt, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")

        def work() -> tuple[HandoffReceipt, ...]:
            rows = self._connection.execute(
                "SELECT handoff_id, namespace, group_id, turn_seq, from_actor_id, to_actor_id, "
                "context_digest, status, created_at, schema_version FROM group_handoffs "
                "WHERE namespace = ? AND group_id = ? ORDER BY turn_seq ASC, handoff_id ASC LIMIT ?",
                (namespace, group_id, limit),
            ).fetchall()
            return tuple(
                HandoffReceipt(
                    handoff_id=str(row[0]),
                    namespace=str(row[1]),
                    group_id=str(row[2]),
                    turn_seq=int(row[3]),
                    from_actor_id=str(row[4]),
                    to_actor_id=str(row[5]),
                    context_digest=str(row[6]),
                    status=str(row[7]),
                    created_at=float(row[8]),
                    schema_version=int(row[9]),
                )
                for row in rows
            )

        return await asyncio.to_thread(self._read, work)

    async def record_intervention(
        self, instruction: ModeratorInstruction
    ) -> tuple[ModeratorInstruction, bool]:
        return await asyncio.to_thread(
            self._in_tx, lambda: self._record_intervention_locked(instruction)
        )

    async def read_interventions(
        self, namespace: str, group_id: str, *, limit: int = 200
    ) -> tuple[ModeratorInstruction, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")

        def work() -> tuple[ModeratorInstruction, ...]:
            rows = self._connection.execute(
                "SELECT intervention_id, namespace, group_id, idempotency_key, kind, actor, reason, "
                "target_json, created_at, schema_version FROM group_interventions "
                "WHERE namespace = ? AND group_id = ? ORDER BY created_at ASC, intervention_id ASC LIMIT ?",
                (namespace, group_id, limit),
            ).fetchall()
            return tuple(
                ModeratorInstruction(
                    intervention_id=str(row[0]),
                    namespace=str(row[1]),
                    group_id=str(row[2]),
                    idempotency_key=str(row[3]),
                    kind=str(row[4]),
                    actor=str(row[5]),
                    reason=str(row[6]),
                    target=json.loads(row[7]),
                    created_at=float(row[8]),
                    schema_version=int(row[9]),
                )
                for row in rows
            )

        return await asyncio.to_thread(self._read, work)
