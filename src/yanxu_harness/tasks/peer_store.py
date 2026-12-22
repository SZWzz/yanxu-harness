"""Atomic persistence for collaboration groups, named actors, and peer mailbox routing.

Like typed budgets and Plan orchestration, peer messaging is an explicit opt-in capability on
:class:`~yanxu_harness.tasks.inbox.SqliteControlStore` and
:class:`~yanxu_harness.tasks.inbox.MemoryControlStore`, with its own schema version
(:data:`PEER_STORE_SCHEMA_VERSION`) and safe refusal in read-only or disabled mode.

Every ``post_peer_message`` commits the message, its per-recipient delivery rows, its
``ControlOutboxEntry(kind=OUTBOX_PEER_MESSAGE)`` notifications, and any wake transition
(``WAITING_MESSAGE -> QUEUED``) in **one** transaction. Terminal tasks are never revived.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
import uuid
from typing import Any, Mapping, Sequence

from ..errors import ContractError
from ..versioning import fingerprint, require_version
from .types import (
    OUTBOX_PEER_MESSAGE,
    PEER_SCHEMA_VERSION,
    REASON_MESSAGE_RECEIVED,
    ActorSpec,
    ControlOutboxEntry,
    GroupRecord,
    GroupStatus,
    MessageVisibility,
    PeerMessage,
    PeerMessagePostResult,
    TaskStatus,
)

__all__ = [
    "PEER_STORE_SCHEMA_VERSION",
    "SUPPORTED_PEER_STORE_VERSIONS",
    "MemoryPeerMessagingMixin",
    "SqlitePeerMessagingMixin",
]

PEER_STORE_SCHEMA_VERSION = 1
SUPPORTED_PEER_STORE_VERSIONS: tuple[int, ...] = (1,)

_PEER_SCHEMA = """
CREATE TABLE IF NOT EXISTS peer_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS groups (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    topology_kind TEXT NOT NULL,
    status TEXT NOT NULL,
    coordinator_actor_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id)
);
CREATE TABLE IF NOT EXISTS group_actors (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    role TEXT NOT NULL,
    profile TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id, actor_id)
);
CREATE TABLE IF NOT EXISTS peer_message_counters (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    next_sequence INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id)
);
CREATE TABLE IF NOT EXISTS peer_messages (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    from_actor_id TEXT NOT NULL,
    to_actor_ids_json TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    visibility TEXT NOT NULL,
    idempotency_key TEXT NOT NULL DEFAULT '',
    idempotency_digest TEXT NOT NULL DEFAULT '',
    causation_event_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id, message_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS peer_messages_sequence
    ON peer_messages(namespace, group_id, sequence);
CREATE UNIQUE INDEX IF NOT EXISTS peer_messages_idempotency
    ON peer_messages(namespace, group_id, idempotency_key)
    WHERE idempotency_key != '';
CREATE TABLE IF NOT EXISTS peer_message_deliveries (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    recipient_actor_id TEXT NOT NULL,
    task_id TEXT NOT NULL DEFAULT '',
    consumed_at REAL,
    PRIMARY KEY (namespace, group_id, message_id, recipient_actor_id)
);
CREATE INDEX IF NOT EXISTS peer_deliveries_pending
    ON peer_message_deliveries(namespace, group_id, recipient_actor_id, consumed_at);
"""


def _message_digest(
    *,
    from_actor_id: str,
    to_actor_ids: Sequence[str],
    visibility: MessageVisibility,
    payload: Mapping[str, Any],
    causation_event_id: str,
) -> str:
    return fingerprint(
        {
            "from_actor_id": from_actor_id,
            "to_actor_ids": list(to_actor_ids),
            "visibility": visibility.value,
            "payload": dict(payload),
            "causation_event_id": causation_event_id,
        }
    )


def _resolve_targets(
    message: PeerMessage,
    group: GroupRecord,
    actors: Mapping[str, ActorSpec],
) -> tuple[ActorSpec, ...]:
    if message.from_actor_id not in actors:
        raise ContractError(
            f"sender actor {message.from_actor_id!r} is not registered in group {group.group_id!r}"
        )
    if message.visibility is MessageVisibility.COORDINATOR_ONLY:
        if not group.coordinator_actor_id:
            raise ContractError(
                f"group {group.group_id!r} has no coordinator_actor_id for coordinator_only message"
            )
        invalid = [
            target_id
            for target_id in message.to_actor_ids
            if target_id not in (group.coordinator_actor_id, "*")
        ]
        if invalid:
            raise ContractError(
                f"coordinator_only message can only target coordinator "
                f"{group.coordinator_actor_id!r}, got {invalid}"
            )
        coord = actors.get(group.coordinator_actor_id)
        if coord is None:
            raise ContractError(
                f"coordinator actor {group.coordinator_actor_id!r} is not registered in group "
                f"{group.group_id!r}"
            )
        return (coord,)
    targets: list[ActorSpec] = []
    if "*" in message.to_actor_ids:
        for actor_id in sorted(actors):
            if message.targets_actor(actor_id, coordinator_actor_id=group.coordinator_actor_id):
                targets.append(actors[actor_id])
        return tuple(targets)
    for target_id in message.to_actor_ids:
        spec = actors.get(target_id)
        if spec is None:
            raise ContractError(
                f"recipient actor {target_id!r} is not registered in group {group.group_id!r}"
            )
        if message.targets_actor(target_id, coordinator_actor_id=group.coordinator_actor_id):
            targets.append(spec)
    return tuple(targets)


def _group_from_row(row: tuple[Any, ...]) -> GroupRecord:
    return GroupRecord(
        namespace=str(row[0]),
        group_id=str(row[1]),
        topology_kind=str(row[2]),
        status=GroupStatus(str(row[3])),
        coordinator_actor_id=str(row[4]),
        created_at=float(row[5]),
        updated_at=float(row[6]),
        schema_version=int(row[7]),
    )


def _actor_from_row(row: tuple[Any, ...]) -> ActorSpec:
    return ActorSpec(
        namespace=str(row[0]),
        group_id=str(row[1]),
        actor_id=str(row[2]),
        role=str(row[3]),
        profile=str(row[4]),
        task_id=str(row[5]),
        created_at=float(row[6]),
        schema_version=int(row[7]),
    )


class SqlitePeerMessagingMixin:
    """SQLite implementation of :class:`~yanxu_harness.tasks.ports.PeerMessagingStore`."""

    peer_messaging_enabled: bool = False

    def initialize_peer_messaging_schema(self, *, enabled: bool) -> None:
        if type(enabled) is not bool:
            raise ContractError("enable_peer_messaging must be a bool")
        self.peer_messaging_enabled = False
        if self.read_only:
            try:
                row = self._connection.execute(
                    "SELECT value FROM peer_meta WHERE key = 'peer_schema_version'"
                ).fetchone()
            except sqlite3.OperationalError:
                row = None
            if row is not None:
                require_version(
                    "peer messaging schema", json.loads(row[0]), SUPPORTED_PEER_STORE_VERSIONS
                )
                self.peer_messaging_enabled = True
            elif enabled:
                raise ContractError(
                    f"{self.path} has no peer messaging schema; a read-only reader does not create one"
                )
            return
        if not enabled:
            # Still validate an existing peer_meta version if present so unknown layouts refuse.
            try:
                row = self._connection.execute(
                    "SELECT value FROM peer_meta WHERE key = 'peer_schema_version'"
                ).fetchone()
            except sqlite3.OperationalError:
                return
            if row is not None:
                require_version(
                    "peer messaging schema", json.loads(row[0]), SUPPORTED_PEER_STORE_VERSIONS
                )
            return
        self._connection.executescript(_PEER_SCHEMA)
        row = self._connection.execute(
            "SELECT value FROM peer_meta WHERE key = 'peer_schema_version'"
        ).fetchone()
        if row is None:
            self._connection.execute(
                "INSERT INTO peer_meta(key, value) VALUES ('peer_schema_version', ?)",
                (str(PEER_STORE_SCHEMA_VERSION),),
            )
        else:
            require_version(
                "peer messaging schema", json.loads(row[0]), SUPPORTED_PEER_STORE_VERSIONS
            )
        self.peer_messaging_enabled = True

    def _require_peer_enabled(self) -> None:
        if not self.peer_messaging_enabled:
            raise ContractError(
                "peer messaging is disabled on this store; open it with enable_peer_messaging=True"
            )

    def _load_group_locked(self, namespace: str, group_id: str) -> GroupRecord | None:
        row = self._connection.execute(
            "SELECT namespace, group_id, topology_kind, status, coordinator_actor_id, "
            "created_at, updated_at, schema_version "
            "FROM groups WHERE namespace = ? AND group_id = ?",
            (namespace, group_id),
        ).fetchone()
        return None if row is None else _group_from_row(row)

    def _load_actors_locked(self, namespace: str, group_id: str) -> dict[str, ActorSpec]:
        rows = self._connection.execute(
            "SELECT namespace, group_id, actor_id, role, profile, task_id, created_at, schema_version "
            "FROM group_actors WHERE namespace = ? AND group_id = ? ORDER BY actor_id ASC",
            (namespace, group_id),
        ).fetchall()
        return {str(row[2]): _actor_from_row(row) for row in rows}

    def _consumed_by_locked(self, namespace: str, group_id: str, message_id: str) -> tuple[str, ...]:
        rows = self._connection.execute(
            "SELECT recipient_actor_id FROM peer_message_deliveries "
            "WHERE namespace = ? AND group_id = ? AND message_id = ? AND consumed_at IS NOT NULL "
            "ORDER BY recipient_actor_id ASC",
            (namespace, group_id, message_id),
        ).fetchall()
        return tuple(str(row[0]) for row in rows)

    def _message_from_row_locked(self, row: tuple[Any, ...]) -> PeerMessage:
        ns, gid, mid = str(row[0]), str(row[1]), str(row[2])
        consumed = self._consumed_by_locked(ns, gid, mid)
        return PeerMessage(
            namespace=ns,
            group_id=gid,
            message_id=mid,
            sequence=int(row[3]),
            from_actor_id=str(row[4]),
            to_actor_ids=tuple(json.loads(row[5])),
            payload=json.loads(row[6]),
            visibility=MessageVisibility(str(row[7])),
            idempotency_key=str(row[8]),
            causation_event_id=str(row[9]),
            created_at=float(row[10]),
            consumed_by=consumed,
            schema_version=int(row[11]),
        )

    async def create_group(self, group: GroupRecord) -> GroupRecord:
        self._require_peer_enabled()

        def work() -> GroupRecord:
            existing = self._load_group_locked(group.namespace, group.group_id)
            if existing is not None:
                if (
                    existing.topology_kind == group.topology_kind
                    and existing.coordinator_actor_id == group.coordinator_actor_id
                ):
                    return existing
                raise ContractError(
                    f"group {group.group_id!r} already exists in namespace {group.namespace!r} "
                    "with a different definition"
                )
            now = group.created_at or time.time()
            stored = GroupRecord(
                group_id=group.group_id,
                namespace=group.namespace,
                topology_kind=group.topology_kind,
                status=group.status,
                coordinator_actor_id=group.coordinator_actor_id,
                created_at=now,
                updated_at=group.updated_at or now,
                schema_version=group.schema_version,
            )
            self._connection.execute(
                "INSERT INTO groups(namespace, group_id, topology_kind, status, "
                "coordinator_actor_id, created_at, updated_at, schema_version) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    stored.namespace,
                    stored.group_id,
                    stored.topology_kind,
                    stored.status.value,
                    stored.coordinator_actor_id,
                    stored.created_at,
                    stored.updated_at,
                    stored.schema_version,
                ),
            )
            return stored

        return await asyncio.to_thread(self._in_transaction, work)

    async def read_group(self, namespace: str, group_id: str) -> GroupRecord | None:
        self._require_peer_enabled()
        return await asyncio.to_thread(
            self._read, lambda: self._load_group_locked(namespace, group_id)
        )

    async def register_actor(self, actor: ActorSpec) -> ActorSpec:
        self._require_peer_enabled()

        def work() -> ActorSpec:
            if not actor.namespace:
                raise ContractError("register_actor requires a non-empty actor.namespace")
            if self._load_group_locked(actor.namespace, actor.group_id) is None:
                raise ContractError(
                    f"cannot register actor {actor.actor_id!r}: unknown group {actor.group_id!r}"
                )
            if actor.task_id:
                bound_task = self._load_task_locked(actor.task_id)
                if bound_task is not None and bound_task.namespace != actor.namespace:
                    raise ContractError(
                        f"cannot bind actor {actor.actor_id!r} in namespace {actor.namespace!r} "
                        f"to task {actor.task_id!r} in namespace {bound_task.namespace!r}"
                    )
            existing = self._load_actors_locked(actor.namespace, actor.group_id).get(actor.actor_id)
            if existing is not None:
                if existing.role == actor.role and existing.task_id == actor.task_id:
                    return existing
                raise ContractError(
                    f"actor {actor.actor_id!r} is already registered in group {actor.group_id!r} "
                    "with different role or task_id"
                )
            now = actor.created_at or time.time()
            stored = ActorSpec(
                group_id=actor.group_id,
                actor_id=actor.actor_id,
                role=actor.role,
                profile=actor.profile,
                task_id=actor.task_id,
                namespace=actor.namespace,
                created_at=now,
                schema_version=actor.schema_version,
            )
            self._connection.execute(
                "INSERT INTO group_actors(namespace, group_id, actor_id, role, profile, task_id, "
                "created_at, schema_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    stored.namespace,
                    stored.group_id,
                    stored.actor_id,
                    stored.role,
                    stored.profile,
                    stored.task_id,
                    stored.created_at,
                    stored.schema_version,
                ),
            )
            return stored

        return await asyncio.to_thread(self._in_transaction, work)

    async def read_actors(self, namespace: str, group_id: str) -> tuple[ActorSpec, ...]:
        self._require_peer_enabled()
        return await asyncio.to_thread(
            self._read, lambda: tuple(self._load_actors_locked(namespace, group_id).values())
        )

    async def read_actor(
        self, namespace: str, group_id: str, actor_id: str
    ) -> ActorSpec | None:
        self._require_peer_enabled()
        return await asyncio.to_thread(
            self._read, lambda: self._load_actors_locked(namespace, group_id).get(actor_id)
        )

    def _post_peer_message_locked(
        self,
        *,
        namespace: str,
        group_id: str,
        from_actor_id: str,
        to_actor_ids: Sequence[str],
        payload: Mapping[str, Any],
        visibility: MessageVisibility | str = MessageVisibility.PUBLIC,
        idempotency_key: str = "",
        causation_event_id: str = "",
        message_id: str = "",
        at: float,
    ) -> PeerMessagePostResult:
        """Persist message, deliveries, outbox entries, and wake transitions inside a transaction."""
        vis = visibility if isinstance(visibility, MessageVisibility) else MessageVisibility(visibility)
        candidate = PeerMessage(
            message_id=message_id or f"pm-{uuid.uuid4().hex}",
            namespace=namespace,
            group_id=group_id,
            from_actor_id=from_actor_id,
            to_actor_ids=tuple(to_actor_ids),
            payload=dict(payload),
            visibility=vis,
            idempotency_key=idempotency_key,
            sequence=0,
            causation_event_id=causation_event_id,
            created_at=at,
        )
        digest = _message_digest(
            from_actor_id=candidate.from_actor_id,
            to_actor_ids=candidate.to_actor_ids,
            visibility=candidate.visibility,
            payload=candidate.payload,
            causation_event_id=candidate.causation_event_id,
        )
        group = self._load_group_locked(namespace, group_id)
        if group is None:
            raise ContractError(f"unknown group {group_id!r} in namespace {namespace!r}")
        if group.status is GroupStatus.CLOSED:
            raise ContractError(f"group {group_id!r} is closed; refusing new peer message")
        if idempotency_key:
            dup = self._connection.execute(
                "SELECT namespace, group_id, message_id, sequence, from_actor_id, "
                "to_actor_ids_json, payload_json, visibility, idempotency_key, "
                "causation_event_id, created_at, schema_version, idempotency_digest "
                "FROM peer_messages WHERE namespace = ? AND group_id = ? AND idempotency_key = ?",
                (namespace, group_id, idempotency_key),
            ).fetchone()
            if dup is not None:
                if str(dup[12]) != digest:
                    raise ContractError(
                        f"idempotency_key {idempotency_key!r} already used with different "
                        "message content"
                    )
                return PeerMessagePostResult(
                    message=self._message_from_row_locked(dup[:12]),
                    duplicate=True,
                )
        actors = self._load_actors_locked(namespace, group_id)
        targets = _resolve_targets(candidate, group, actors)
        counter_row = self._connection.execute(
            "SELECT next_sequence FROM peer_message_counters "
            "WHERE namespace = ? AND group_id = ?",
            (namespace, group_id),
        ).fetchone()
        sequence = 1 if counter_row is None else int(counter_row[0])
        self._connection.execute(
            "INSERT INTO peer_message_counters(namespace, group_id, next_sequence) "
            "VALUES (?, ?, ?) ON CONFLICT(namespace, group_id) "
            "DO UPDATE SET next_sequence = excluded.next_sequence",
            (namespace, group_id, sequence + 1),
        )
        stored = PeerMessage(
            message_id=candidate.message_id,
            namespace=candidate.namespace,
            group_id=candidate.group_id,
            from_actor_id=candidate.from_actor_id,
            to_actor_ids=candidate.to_actor_ids,
            payload=candidate.payload,
            visibility=candidate.visibility,
            idempotency_key=candidate.idempotency_key,
            sequence=sequence,
            causation_event_id=candidate.causation_event_id,
            created_at=at,
        )
        self._connection.execute(
            "INSERT INTO peer_messages(namespace, group_id, message_id, sequence, from_actor_id, "
            "to_actor_ids_json, payload_json, visibility, idempotency_key, idempotency_digest, "
            "causation_event_id, created_at, schema_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                stored.namespace,
                stored.group_id,
                stored.message_id,
                stored.sequence,
                stored.from_actor_id,
                json.dumps(list(stored.to_actor_ids), ensure_ascii=False),
                json.dumps(dict(stored.payload), ensure_ascii=False, sort_keys=True),
                stored.visibility.value,
                stored.idempotency_key,
                digest,
                stored.causation_event_id,
                stored.created_at,
                stored.schema_version,
            ),
        )
        woken_tasks: list[str] = []
        outbox_ids: list[str] = []
        for target in targets:
            self._connection.execute(
                "INSERT INTO peer_message_deliveries(namespace, group_id, message_id, "
                "recipient_actor_id, task_id, consumed_at) VALUES (?, ?, ?, ?, ?, NULL)",
                (namespace, group_id, stored.message_id, target.actor_id, target.task_id),
            )
            if not target.task_id:
                continue
            outbox_id = f"ob-pm-{stored.message_id}-{target.actor_id}"
            self._insert_outbox_locked(
                ControlOutboxEntry(
                    outbox_id=outbox_id,
                    kind=OUTBOX_PEER_MESSAGE,
                    target_task_id=target.task_id,
                    namespace=namespace,
                    payload={
                        "group_id": group_id,
                        "message_id": stored.message_id,
                        "sequence": stored.sequence,
                        "from_actor_id": stored.from_actor_id,
                        "to_actor_id": target.actor_id,
                        "visibility": stored.visibility.value,
                    },
                    created_at=at,
                )
            )
            outbox_ids.append(outbox_id)
            task = self._load_task_locked(target.task_id)
            if task is not None and task.namespace != group.namespace:
                raise ContractError(
                    f"cross-namespace task binding refused: actor {target.actor_id!r} in "
                    f"namespace {group.namespace!r} points to task {target.task_id!r} in "
                    f"namespace {task.namespace!r}"
                )
            if (
                task is not None
                and task.status is TaskStatus.WAITING_MESSAGE
                and task.cancel_requested_at is None
            ):
                woken = task.transition(
                    TaskStatus.QUEUED, reason=REASON_MESSAGE_RECEIVED, at=at
                )
                self._save_task_locked(woken)
                woken_tasks.append(target.task_id)
        return PeerMessagePostResult(
            message=stored,
            duplicate=False,
            woken_task_ids=tuple(woken_tasks),
            outbox_ids=tuple(outbox_ids),
        )

    async def post_peer_message(
        self,
        *,
        namespace: str,
        group_id: str,
        from_actor_id: str,
        to_actor_ids: Sequence[str],
        payload: Mapping[str, Any],
        visibility: MessageVisibility = MessageVisibility.PUBLIC,
        idempotency_key: str = "",
        causation_event_id: str = "",
        message_id: str = "",
        now: float | None = None,
    ) -> PeerMessagePostResult:
        self._require_peer_enabled()
        at = time.time() if now is None else float(now)
        return await asyncio.to_thread(
            self._in_transaction,
            lambda: self._post_peer_message_locked(
                namespace=namespace,
                group_id=group_id,
                from_actor_id=from_actor_id,
                to_actor_ids=to_actor_ids,
                payload=payload,
                visibility=visibility,
                idempotency_key=idempotency_key,
                causation_event_id=causation_event_id,
                message_id=message_id,
                at=at,
            ),
        )

    async def consume_peer_messages(
        self,
        namespace: str,
        group_id: str,
        actor_id: str,
        *,
        limit: int = 50,
        now: float | None = None,
    ) -> tuple[PeerMessage, ...]:
        self._require_peer_enabled()
        if limit <= 0:
            raise ContractError("limit must be positive")
        at = time.time() if now is None else float(now)

        def work() -> tuple[PeerMessage, ...]:
            rows = self._connection.execute(
                "SELECT m.namespace, m.group_id, m.message_id, m.sequence, m.from_actor_id, "
                "m.to_actor_ids_json, m.payload_json, m.visibility, m.idempotency_key, "
                "m.causation_event_id, m.created_at, m.schema_version "
                "FROM peer_message_deliveries AS d "
                "JOIN peer_messages AS m ON m.namespace = d.namespace "
                "AND m.group_id = d.group_id AND m.message_id = d.message_id "
                "WHERE d.namespace = ? AND d.group_id = ? AND d.recipient_actor_id = ? "
                "AND d.consumed_at IS NULL "
                "ORDER BY m.sequence ASC LIMIT ?",
                (namespace, group_id, actor_id, limit),
            ).fetchall()
            messages: list[PeerMessage] = []
            for row in rows:
                mid = str(row[2])
                self._connection.execute(
                    "UPDATE peer_message_deliveries SET consumed_at = ? "
                    "WHERE namespace = ? AND group_id = ? AND message_id = ? "
                    "AND recipient_actor_id = ?",
                    (at, namespace, group_id, mid, actor_id),
                )
                messages.append(self._message_from_row_locked(row))
            return tuple(messages)

        return await asyncio.to_thread(self._in_transaction, work)

    async def read_peer_messages(
        self,
        namespace: str,
        group_id: str,
        *,
        reader_actor_id: str,
        is_coordinator: bool = False,
        after_sequence: int = -1,
        limit: int = 200,
    ) -> tuple[PeerMessage, ...]:
        self._require_peer_enabled()
        if limit <= 0:
            raise ContractError("limit must be positive")

        def work() -> tuple[PeerMessage, ...]:
            rows = self._connection.execute(
                "SELECT namespace, group_id, message_id, sequence, from_actor_id, "
                "to_actor_ids_json, payload_json, visibility, idempotency_key, "
                "causation_event_id, created_at, schema_version "
                "FROM peer_messages WHERE namespace = ? AND group_id = ? AND sequence > ? "
                "ORDER BY sequence ASC",
                (namespace, group_id, after_sequence),
            ).fetchall()
            visible: list[PeerMessage] = []
            for row in rows:
                message = self._message_from_row_locked(row)
                if message.is_visible_to(reader_actor_id, is_coordinator=is_coordinator):
                    visible.append(message)
                    if len(visible) >= limit:
                        break
            return tuple(visible)

        return await asyncio.to_thread(self._read, work)


class MemoryPeerMessagingMixin:
    """In-memory reference implementation of :class:`~yanxu_harness.tasks.ports.PeerMessagingStore`."""

    peer_messaging_enabled: bool = False

    def initialize_peer_messaging_state(self, *, enabled: bool) -> None:
        if type(enabled) is not bool:
            raise ContractError("enable_peer_messaging must be a bool")
        self.peer_messaging_enabled = enabled
        self._groups: dict[tuple[str, str], GroupRecord] = {}
        self._group_actors: dict[tuple[str, str], dict[str, ActorSpec]] = {}
        self._peer_counters: dict[tuple[str, str], int] = {}
        self._peer_messages: dict[tuple[str, str], list[PeerMessage]] = {}
        self._peer_idem: dict[tuple[str, str, str], tuple[str, PeerMessage]] = {}
        self._peer_deliveries: dict[tuple[str, str, str, str], float | None] = {}

    def _require_peer_enabled(self) -> None:
        if not self.peer_messaging_enabled:
            raise ContractError(
                "peer messaging is disabled on this store; open it with enable_peer_messaging=True"
            )

    def _hydrate_consumed(self, message: PeerMessage) -> PeerMessage:
        consumed = tuple(
            sorted(
                recipient
                for (ns, gid, mid, recipient), at in self._peer_deliveries.items()
                if ns == message.namespace
                and gid == message.group_id
                and mid == message.message_id
                and at is not None
            )
        )
        return PeerMessage(
            message_id=message.message_id,
            namespace=message.namespace,
            group_id=message.group_id,
            from_actor_id=message.from_actor_id,
            to_actor_ids=message.to_actor_ids,
            payload=message.payload,
            visibility=message.visibility,
            idempotency_key=message.idempotency_key,
            sequence=message.sequence,
            causation_event_id=message.causation_event_id,
            created_at=message.created_at,
            consumed_by=consumed,
            schema_version=message.schema_version,
        )

    async def create_group(self, group: GroupRecord) -> GroupRecord:
        self._require_peer_enabled()
        with self._lock:
            key = (group.namespace, group.group_id)
            existing = self._groups.get(key)
            if existing is not None:
                if (
                    existing.topology_kind == group.topology_kind
                    and existing.coordinator_actor_id == group.coordinator_actor_id
                ):
                    return existing
                raise ContractError(
                    f"group {group.group_id!r} already exists in namespace {group.namespace!r} "
                    "with a different definition"
                )
            now = group.created_at or time.time()
            stored = GroupRecord(
                group_id=group.group_id,
                namespace=group.namespace,
                topology_kind=group.topology_kind,
                status=group.status,
                coordinator_actor_id=group.coordinator_actor_id,
                created_at=now,
                updated_at=group.updated_at or now,
                schema_version=group.schema_version,
            )
            self._groups[key] = stored
            return stored

    async def read_group(self, namespace: str, group_id: str) -> GroupRecord | None:
        self._require_peer_enabled()
        with self._lock:
            return self._groups.get((namespace, group_id))

    async def register_actor(self, actor: ActorSpec) -> ActorSpec:
        self._require_peer_enabled()
        with self._lock:
            if not actor.namespace:
                raise ContractError("register_actor requires a non-empty actor.namespace")
            key = (actor.namespace, actor.group_id)
            if key not in self._groups:
                raise ContractError(
                    f"cannot register actor {actor.actor_id!r}: unknown group {actor.group_id!r}"
                )
            if actor.task_id:
                bound_task = self._tasks.get(actor.task_id)
                if bound_task is not None and bound_task.namespace != actor.namespace:
                    raise ContractError(
                        f"cannot bind actor {actor.actor_id!r} in namespace {actor.namespace!r} "
                        f"to task {actor.task_id!r} in namespace {bound_task.namespace!r}"
                    )
            actors = self._group_actors.setdefault(key, {})
            existing = actors.get(actor.actor_id)
            if existing is not None:
                if existing.role == actor.role and existing.task_id == actor.task_id:
                    return existing
                raise ContractError(
                    f"actor {actor.actor_id!r} is already registered in group {actor.group_id!r} "
                    "with different role or task_id"
                )
            now = actor.created_at or time.time()
            stored = ActorSpec(
                group_id=actor.group_id,
                actor_id=actor.actor_id,
                role=actor.role,
                profile=actor.profile,
                task_id=actor.task_id,
                namespace=actor.namespace,
                created_at=now,
                schema_version=actor.schema_version,
            )
            actors[actor.actor_id] = stored
            return stored

    async def read_actors(self, namespace: str, group_id: str) -> tuple[ActorSpec, ...]:
        self._require_peer_enabled()
        with self._lock:
            actors = self._group_actors.get((namespace, group_id), {})
            return tuple(actors[aid] for aid in sorted(actors))

    async def read_actor(
        self, namespace: str, group_id: str, actor_id: str
    ) -> ActorSpec | None:
        self._require_peer_enabled()
        with self._lock:
            return self._group_actors.get((namespace, group_id), {}).get(actor_id)

    async def post_peer_message(
        self,
        *,
        namespace: str,
        group_id: str,
        from_actor_id: str,
        to_actor_ids: Sequence[str],
        payload: Mapping[str, Any],
        visibility: MessageVisibility = MessageVisibility.PUBLIC,
        idempotency_key: str = "",
        causation_event_id: str = "",
        message_id: str = "",
        now: float | None = None,
    ) -> PeerMessagePostResult:
        self._require_peer_enabled()
        at = time.time() if now is None else float(now)
        vis = visibility if isinstance(visibility, MessageVisibility) else MessageVisibility(visibility)
        candidate = PeerMessage(
            message_id=message_id or f"pm-{uuid.uuid4().hex}",
            namespace=namespace,
            group_id=group_id,
            from_actor_id=from_actor_id,
            to_actor_ids=tuple(to_actor_ids),
            payload=dict(payload),
            visibility=vis,
            idempotency_key=idempotency_key,
            sequence=0,
            causation_event_id=causation_event_id,
            created_at=at,
        )
        digest = _message_digest(
            from_actor_id=candidate.from_actor_id,
            to_actor_ids=candidate.to_actor_ids,
            visibility=candidate.visibility,
            payload=candidate.payload,
            causation_event_id=candidate.causation_event_id,
        )
        with self._lock:
            key = (namespace, group_id)
            group = self._groups.get(key)
            if group is None:
                raise ContractError(f"unknown group {group_id!r} in namespace {namespace!r}")
            if group.status is GroupStatus.CLOSED:
                raise ContractError(f"group {group_id!r} is closed; refusing new peer message")
            if idempotency_key:
                dup = self._peer_idem.get((namespace, group_id, idempotency_key))
                if dup is not None:
                    old_digest, old_msg = dup
                    if old_digest != digest:
                        raise ContractError(
                            f"idempotency_key {idempotency_key!r} already used with different "
                            "message content"
                        )
                    return PeerMessagePostResult(
                        message=self._hydrate_consumed(old_msg),
                        duplicate=True,
                    )
            actors = self._group_actors.get(key, {})
            targets = _resolve_targets(candidate, group, actors)
            sequence = self._peer_counters.get(key, 1)
            self._peer_counters[key] = sequence + 1
            stored = PeerMessage(
                message_id=candidate.message_id,
                namespace=candidate.namespace,
                group_id=candidate.group_id,
                from_actor_id=candidate.from_actor_id,
                to_actor_ids=candidate.to_actor_ids,
                payload=candidate.payload,
                visibility=candidate.visibility,
                idempotency_key=candidate.idempotency_key,
                sequence=sequence,
                causation_event_id=candidate.causation_event_id,
                created_at=at,
            )
            self._peer_messages.setdefault(key, []).append(stored)
            if idempotency_key:
                self._peer_idem[(namespace, group_id, idempotency_key)] = (digest, stored)
            woken_tasks: list[str] = []
            outbox_ids: list[str] = []
            for target in targets:
                self._peer_deliveries[(namespace, group_id, stored.message_id, target.actor_id)] = None
                if not target.task_id:
                    continue
                outbox_id = f"ob-pm-{stored.message_id}-{target.actor_id}"
                self._outbox[outbox_id] = ControlOutboxEntry(
                    outbox_id=outbox_id,
                    kind=OUTBOX_PEER_MESSAGE,
                    target_task_id=target.task_id,
                    namespace=namespace,
                    payload={
                        "group_id": group_id,
                        "message_id": stored.message_id,
                        "sequence": stored.sequence,
                        "from_actor_id": stored.from_actor_id,
                        "to_actor_id": target.actor_id,
                        "visibility": stored.visibility.value,
                    },
                    created_at=at,
                )
                outbox_ids.append(outbox_id)
                task = self._tasks.get(target.task_id)
                if task is not None and task.namespace != group.namespace:
                    raise ContractError(
                        f"cross-namespace task binding refused: actor {target.actor_id!r} in "
                        f"namespace {group.namespace!r} points to task {target.task_id!r} in "
                        f"namespace {task.namespace!r}"
                    )
                if (
                    task is not None
                    and task.status is TaskStatus.WAITING_MESSAGE
                    and task.cancel_requested_at is None
                ):
                    self._tasks[target.task_id] = task.transition(
                        TaskStatus.QUEUED, reason=REASON_MESSAGE_RECEIVED, at=at
                    )
                    woken_tasks.append(target.task_id)
            return PeerMessagePostResult(
                message=stored,
                duplicate=False,
                woken_task_ids=tuple(woken_tasks),
                outbox_ids=tuple(outbox_ids),
            )

    async def consume_peer_messages(
        self,
        namespace: str,
        group_id: str,
        actor_id: str,
        *,
        limit: int = 50,
        now: float | None = None,
    ) -> tuple[PeerMessage, ...]:
        self._require_peer_enabled()
        if limit <= 0:
            raise ContractError("limit must be positive")
        at = time.time() if now is None else float(now)
        with self._lock:
            messages: list[PeerMessage] = []
            for stored in self._peer_messages.get((namespace, group_id), []):
                dkey = (namespace, group_id, stored.message_id, actor_id)
                if dkey not in self._peer_deliveries or self._peer_deliveries[dkey] is not None:
                    continue
                self._peer_deliveries[dkey] = at
                messages.append(self._hydrate_consumed(stored))
                if len(messages) >= limit:
                    break
            return tuple(messages)

    async def read_peer_messages(
        self,
        namespace: str,
        group_id: str,
        *,
        reader_actor_id: str,
        is_coordinator: bool = False,
        after_sequence: int = -1,
        limit: int = 200,
    ) -> tuple[PeerMessage, ...]:
        self._require_peer_enabled()
        if limit <= 0:
            raise ContractError("limit must be positive")
        with self._lock:
            visible: list[PeerMessage] = []
            for stored in self._peer_messages.get((namespace, group_id), []):
                if stored.sequence <= after_sequence:
                    continue
                if stored.is_visible_to(reader_actor_id, is_coordinator=is_coordinator):
                    visible.append(self._hydrate_consumed(stored))
                    if len(visible) >= limit:
                        break
            return tuple(visible)
