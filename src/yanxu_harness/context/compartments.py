"""Compartments, versioned blackboards, private scratchpads, and view projection.

The raw transcript archive stays immutable and the control store stays authoritative.
This module generalizes the existing archive/projection split to multi-agent groups:

* :class:`CompartmentScope` names a shared, private, or coordinator-only boundary
  inside one ``(namespace, group_id)``.
* :class:`BlackboardStore` persists versioned, author-attributed key/value entries
  with compare-and-set ``revision`` checks and visibility filtering. Two reference
  backends ship here: :class:`InMemoryBlackboardStore` (volatile) and
  :class:`SqliteBlackboardStore` (durable, independent schema version, read-only safe).
* :class:`PrivateScratchpad` scopes :class:`~yanxu_harness.context.notes.NoteLedger`
  to one owner actor so provenance and verification stay intact without cross-actor reads.
* :class:`ActorViewProjector` derives a per-actor view before a request reaches a
  Provider, dropping entire tool-call/result fragments when hidden so no orphan
  ``toolResult`` can ever be sent.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping, Protocol, Sequence, runtime_checkable

from ..errors import ContractError
from ..events import assert_public_payload
from ..storage.ports import Durability, StorageConflict
from ..versioning import fingerprint, require_version
from .notes import NoteLedger, NoteSource, TaskNotes
from .projection import message_fragments, transcript_fingerprint

__all__ = [
    "BLACKBOARD_SCHEMA_VERSION",
    "COMPARTMENT_SCHEMA_VERSION",
    "ActorViewProjection",
    "ActorViewProjector",
    "BlackboardEntry",
    "BlackboardStore",
    "CompartmentScope",
    "CompartmentVisibilityPolicy",
    "InMemoryBlackboardStore",
    "PrivateScratchpad",
    "SqliteBlackboardStore",
    "VisibilityPolicy",
    "VisibilityScope",
    "put_and_post_peer_message",
]

COMPARTMENT_SCHEMA_VERSION = 1
SUPPORTED_COMPARTMENT_VERSIONS: tuple[int, ...] = (1,)

BLACKBOARD_SCHEMA_VERSION = 1
SUPPORTED_BLACKBOARD_VERSIONS: tuple[int, ...] = (1,)

_VALID_SCOPE_KINDS = frozenset({"shared", "private", "coordinator"})

_BLACKBOARD_SCHEMA = """
CREATE TABLE IF NOT EXISTS blackboard_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS blackboard_entries (
    namespace TEXT NOT NULL,
    group_id TEXT NOT NULL,
    entry_key TEXT NOT NULL,
    revision INTEGER NOT NULL,
    value_json TEXT NOT NULL,
    author_actor_id TEXT NOT NULL,
    visibility TEXT NOT NULL,
    allowed_actors_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    digest TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    PRIMARY KEY (namespace, group_id, entry_key, revision)
);
CREATE INDEX IF NOT EXISTS blackboard_latest
    ON blackboard_entries(namespace, group_id, entry_key, revision DESC);
"""


def _non_empty(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{name} must be a non-empty string")
    return value


def _validate_value_public(value: Any) -> Any:
    """Validate that a blackboard value is JSON-serialisable and carries no private keys."""
    if isinstance(value, Mapping):
        assert_public_payload(value)
    else:
        assert_public_payload({"value": value})
    return value


def _normalize_actors(actors: Iterable[str]) -> tuple[str, ...]:
    normalized: list[str] = []
    seen: set[str] = set()
    for item in actors:
        actor = _non_empty(item, "allowed actor id")
        if actor not in seen:
            seen.add(actor)
            normalized.append(actor)
    return tuple(normalized)


class VisibilityScope(str, Enum):
    """Visibility boundary for shared blackboard entries and projected messages."""

    PUBLIC = "public"
    PRIVATE = "private"
    COORDINATOR_ONLY = "coordinator_only"


@dataclass(frozen=True)
class CompartmentScope:
    """A named isolation boundary inside one ``(namespace, group_id)``."""

    namespace: str
    group_id: str
    actor_id: str = ""
    scope_kind: str = "shared"
    schema_version: int = COMPARTMENT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("compartment scope", self.schema_version, SUPPORTED_COMPARTMENT_VERSIONS)
        _non_empty(self.namespace, "compartment namespace")
        _non_empty(self.group_id, "compartment group_id")
        if self.scope_kind not in _VALID_SCOPE_KINDS:
            raise ContractError(
                f"compartment scope_kind must be one of {sorted(_VALID_SCOPE_KINDS)}, "
                f"got {self.scope_kind!r}"
            )
        if self.scope_kind == "private":
            _non_empty(self.actor_id, "private compartment actor_id")
        elif self.actor_id and not isinstance(self.actor_id, str):
            raise ContractError("compartment actor_id must be a string")

    @property
    def key(self) -> str:
        if self.scope_kind == "private":
            return f"{self.namespace}:{self.group_id}:private:{self.actor_id}"
        return f"{self.namespace}:{self.group_id}:{self.scope_kind}"

    def allows_actor(self, reader_actor_id: str, *, is_coordinator: bool = False) -> bool:
        if not isinstance(reader_actor_id, str) or not reader_actor_id.strip():
            return False
        if self.scope_kind == "shared":
            return True
        if self.scope_kind == "coordinator":
            return bool(is_coordinator)
        return reader_actor_id == self.actor_id

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "namespace": self.namespace,
            "group_id": self.group_id,
            "actor_id": self.actor_id,
            "scope_kind": self.scope_kind,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "CompartmentScope":
        if not isinstance(record, Mapping):
            raise ContractError(
                f"compartment scope record must be a mapping, got {type(record).__name__}"
            )
        if "schema_version" not in record:
            raise ContractError(
                "a compartment scope without a schema_version cannot be interpreted; refusing"
            )
        version = require_version(
            "compartment scope", record["schema_version"], SUPPORTED_COMPARTMENT_VERSIONS
        )
        return cls(
            namespace=str(record.get("namespace") or ""),
            group_id=str(record.get("group_id") or ""),
            actor_id=str(record.get("actor_id") or ""),
            scope_kind=str(record.get("scope_kind") or "shared"),
            schema_version=version,
        )


@dataclass(frozen=True)
class BlackboardEntry:
    """One immutable revision of a key on a group's shared blackboard."""

    namespace: str
    group_id: str
    key: str
    revision: int
    value: Any
    author_actor_id: str
    visibility: VisibilityScope = VisibilityScope.PUBLIC
    allowed_actors: tuple[str, ...] = ()
    created_at: float = 0.0
    digest: str = ""
    schema_version: int = BLACKBOARD_SCHEMA_VERSION

    def __post_init__(self) -> None:
        require_version("blackboard entry", self.schema_version, SUPPORTED_BLACKBOARD_VERSIONS)
        _non_empty(self.namespace, "blackboard namespace")
        _non_empty(self.group_id, "blackboard group_id")
        _non_empty(self.key, "blackboard key")
        _non_empty(self.author_actor_id, "blackboard author_actor_id")
        if isinstance(self.revision, bool) or not isinstance(self.revision, int) or self.revision < 1:
            raise ContractError(f"blackboard revision must be an int >= 1, got {self.revision!r}")
        if not isinstance(self.visibility, VisibilityScope):
            raise ContractError(
                f"blackboard visibility must be a VisibilityScope, got {self.visibility!r}"
            )
        _validate_value_public(self.value)
        actors = _normalize_actors(self.allowed_actors)
        if self.visibility is VisibilityScope.PRIVATE and not actors:
            actors = (self.author_actor_id,)
        object.__setattr__(self, "allowed_actors", actors)
        if not self.digest:
            computed = fingerprint(
                {
                    "namespace": self.namespace,
                    "group_id": self.group_id,
                    "key": self.key,
                    "revision": self.revision,
                    "value": self.value,
                    "author_actor_id": self.author_actor_id,
                    "visibility": self.visibility.value,
                    "allowed_actors": list(actors),
                }
            )
            object.__setattr__(self, "digest", computed)

    def to_record(self) -> Mapping[str, Any]:
        return {
            "schema_version": self.schema_version,
            "namespace": self.namespace,
            "group_id": self.group_id,
            "key": self.key,
            "revision": self.revision,
            "value": self.value,
            "author_actor_id": self.author_actor_id,
            "visibility": self.visibility.value,
            "allowed_actors": list(self.allowed_actors),
            "created_at": self.created_at,
            "digest": self.digest,
        }

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "BlackboardEntry":
        if not isinstance(record, Mapping):
            raise ContractError(
                f"blackboard entry record must be a mapping, got {type(record).__name__}"
            )
        if "schema_version" not in record:
            raise ContractError(
                "a blackboard entry without a schema_version cannot be interpreted; refusing"
            )
        version = require_version(
            "blackboard entry", record["schema_version"], SUPPORTED_BLACKBOARD_VERSIONS
        )
        try:
            visibility = VisibilityScope(str(record.get("visibility") or VisibilityScope.PUBLIC.value))
        except ValueError as exc:
            raise ContractError(f"unknown blackboard visibility {record.get('visibility')!r}") from exc
        return cls(
            namespace=str(record.get("namespace") or ""),
            group_id=str(record.get("group_id") or ""),
            key=str(record.get("key") or ""),
            revision=int(record.get("revision") or 0),
            value=record.get("value"),
            author_actor_id=str(record.get("author_actor_id") or ""),
            visibility=visibility,
            allowed_actors=tuple(record.get("allowed_actors") or ()),
            created_at=float(record.get("created_at") or 0.0),
            digest=str(record.get("digest") or ""),
            schema_version=version,
        )


@dataclass(frozen=True)
class CompartmentVisibilityPolicy:
    """Pure visibility gate evaluated before data reaches any actor or Provider.

    Named distinctly from :class:`yanxu_harness.tools.gateway.VisibilityPolicy`
    (which governs tool deployment exposure). ``VisibilityPolicy`` remains as a
    compatibility alias inside this module.
    """

    def allows_read(
        self,
        visibility: VisibilityScope | str,
        *,
        namespace: str,
        group_id: str,
        reader_namespace: str,
        reader_group_id: str,
        reader_actor_id: str,
        author_actor_id: str = "",
        allowed_actors: Sequence[str] = (),
        to_actor_ids: Sequence[str] = (),
        is_coordinator: bool = False,
    ) -> bool:
        """Return whether ``reader_actor_id`` may observe an item with the given metadata."""
        if namespace != reader_namespace or group_id != reader_group_id:
            return False
        if not isinstance(reader_actor_id, str) or not reader_actor_id.strip():
            return False
        try:
            scope = visibility if isinstance(visibility, VisibilityScope) else VisibilityScope(visibility)
        except ValueError as exc:
            raise ContractError(f"unknown visibility scope {visibility!r}") from exc
        if scope is VisibilityScope.COORDINATOR_ONLY:
            return bool(is_coordinator)
        if scope is VisibilityScope.PRIVATE:
            return (
                (bool(author_actor_id) and reader_actor_id == author_actor_id)
                or reader_actor_id in allowed_actors
                or reader_actor_id in to_actor_ids
            )
        # PUBLIC within the same (namespace, group_id)
        if to_actor_ids and "*" not in to_actor_ids:
            return (
                bool(is_coordinator)
                or (bool(author_actor_id) and reader_actor_id == author_actor_id)
                or reader_actor_id in to_actor_ids
            )
        return True

    def allows_entry(
        self,
        entry: BlackboardEntry,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
    ) -> bool:
        return self.allows_read(
            entry.visibility,
            namespace=entry.namespace,
            group_id=entry.group_id,
            reader_namespace=namespace,
            reader_group_id=group_id,
            reader_actor_id=reader_actor_id,
            author_actor_id=entry.author_actor_id,
            allowed_actors=entry.allowed_actors,
            is_coordinator=is_coordinator,
        )


#: Compatibility alias for callers written against ``0.7.0a1``.
#: Prefer :class:`CompartmentVisibilityPolicy` to avoid collision with
#: :class:`yanxu_harness.tools.gateway.VisibilityPolicy`.
VisibilityPolicy = CompartmentVisibilityPolicy


@runtime_checkable
class BlackboardStore(Protocol):
    """Versioned, CAS-protected blackboard shared within a ``(namespace, group_id)``."""

    @property
    def durability(self) -> Durability: ...

    async def put(
        self,
        key: str,
        value: Any,
        *,
        namespace: str,
        group_id: str,
        author_actor_id: str,
        expected_revision: int | None = None,
        visibility: VisibilityScope = VisibilityScope.PUBLIC,
        allowed_actors: Sequence[str] = (),
        now: float | None = None,
    ) -> BlackboardEntry: ...

    async def get(
        self,
        key: str,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
    ) -> BlackboardEntry | None: ...

    async def list_entries(
        self,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
        prefix: str = "",
        limit: int = 200,
    ) -> tuple[BlackboardEntry, ...]: ...

    async def history(
        self,
        key: str,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
        limit: int = 50,
    ) -> tuple[BlackboardEntry, ...]: ...


class InMemoryBlackboardStore:
    """Volatile reference implementation of :class:`BlackboardStore`."""

    def __init__(self, *, policy: CompartmentVisibilityPolicy | None = None) -> None:
        self._policy = policy or CompartmentVisibilityPolicy()
        self._history: dict[tuple[str, str, str], list[BlackboardEntry]] = {}
        self._lock = threading.RLock()

    @property
    def durability(self) -> Durability:
        return Durability.VOLATILE

    async def put(
        self,
        key: str,
        value: Any,
        *,
        namespace: str,
        group_id: str,
        author_actor_id: str,
        expected_revision: int | None = None,
        visibility: VisibilityScope = VisibilityScope.PUBLIC,
        allowed_actors: Sequence[str] = (),
        now: float | None = None,
    ) -> BlackboardEntry:
        slot = (
            _non_empty(namespace, "blackboard namespace"),
            _non_empty(group_id, "blackboard group_id"),
            _non_empty(key, "blackboard key"),
        )
        at = time.time() if now is None else float(now)
        with self._lock:
            versions = self._history.get(slot, [])
            current_rev = versions[-1].revision if versions else None
            if expected_revision is None:
                if current_rev is not None:
                    raise StorageConflict(
                        f"blackboard:{slot[0]}:{slot[1]}:{slot[2]}",
                        f"entry already exists at revision {current_rev}; expected None",
                    )
                next_rev = 1
            else:
                if current_rev != expected_revision:
                    raise StorageConflict(
                        f"blackboard:{slot[0]}:{slot[1]}:{slot[2]}",
                        f"stored revision {current_rev!r} does not match expected {expected_revision!r}",
                    )
                next_rev = expected_revision + 1
            entry = BlackboardEntry(
                namespace=slot[0],
                group_id=slot[1],
                key=slot[2],
                revision=next_rev,
                value=json.loads(json.dumps(value, ensure_ascii=False)),
                author_actor_id=author_actor_id,
                visibility=visibility,
                allowed_actors=tuple(allowed_actors),
                created_at=at,
            )
            self._history.setdefault(slot, []).append(entry)
            return entry

    async def get(
        self,
        key: str,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
    ) -> BlackboardEntry | None:
        with self._lock:
            versions = self._history.get((namespace, group_id, key))
            if not versions:
                return None
            latest = versions[-1]
            if not self._policy.allows_entry(
                latest,
                namespace=namespace,
                group_id=group_id,
                reader_actor_id=reader_actor_id,
                is_coordinator=is_coordinator,
            ):
                return None
            return latest

    async def list_entries(
        self,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
        prefix: str = "",
        limit: int = 200,
    ) -> tuple[BlackboardEntry, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")
        with self._lock:
            found: list[BlackboardEntry] = []
            for (ns, gid, key), versions in sorted(self._history.items()):
                if ns != namespace or gid != group_id:
                    continue
                if prefix and not key.startswith(prefix):
                    continue
                latest = versions[-1]
                if self._policy.allows_entry(
                    latest,
                    namespace=namespace,
                    group_id=group_id,
                    reader_actor_id=reader_actor_id,
                    is_coordinator=is_coordinator,
                ):
                    found.append(latest)
                    if len(found) >= limit:
                        break
            return tuple(found)

    async def history(
        self,
        key: str,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
        limit: int = 50,
    ) -> tuple[BlackboardEntry, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")
        with self._lock:
            versions = self._history.get((namespace, group_id, key), [])
            visible = [
                entry
                for entry in versions
                if self._policy.allows_entry(
                    entry,
                    namespace=namespace,
                    group_id=group_id,
                    reader_actor_id=reader_actor_id,
                    is_coordinator=is_coordinator,
                )
            ]
            return tuple(visible[-limit:])


class SqliteBlackboardStore:
    """Durable stdlib-SQLite reference implementation of :class:`BlackboardStore`."""

    def __init__(
        self,
        path: str | Path,
        *,
        timeout: float = 5.0,
        read_only: bool = False,
        policy: CompartmentVisibilityPolicy | None = None,
        _connection: sqlite3.Connection | None = None,
        _lock: threading.RLock | None = None,
        _owner: Any = None,
    ) -> None:
        self.path = Path(path)
        self.read_only = bool(read_only)
        self._policy = policy or CompartmentVisibilityPolicy()
        self._owner = _owner
        self._lock = _lock if _lock is not None else threading.RLock()
        if _connection is not None:
            self._connection = _connection
            if self.read_only:
                self._require_schema_version()
            else:
                with self._lock:
                    self._connection.executescript(_BLACKBOARD_SCHEMA)
                    self._register_schema_version()
            return
        if self.read_only:
            if str(self.path) == ":memory:" or not self.path.exists():
                raise ContractError(
                    f"no blackboard store at {self.path}; a reader does not create one"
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
        self._connection.executescript(_BLACKBOARD_SCHEMA)
        self._register_schema_version()

    @classmethod
    def attach(
        cls,
        control_store: Any,
        *,
        policy: CompartmentVisibilityPolicy | None = None,
    ) -> "SqliteBlackboardStore":
        """Attach a blackboard to an existing ``SqliteControlStore`` connection.

        Composition avoids adding another mixin to ``SqliteControlStore`` while
        letting :func:`put_and_post_peer_message` commit blackboard writes and
        peer-message wake transitions in a **single** SQLite transaction.
        Closing the returned adapter does not close ``control_store``.
        """
        connection = getattr(control_store, "_connection", None)
        lock = getattr(control_store, "_lock", None)
        path = getattr(control_store, "path", None)
        if connection is None or lock is None or path is None:
            raise ContractError(
                "SqliteBlackboardStore.attach requires a SqliteControlStore-compatible owner "
                "exposing path, _connection, and _lock"
            )
        return cls(
            path,
            read_only=bool(getattr(control_store, "read_only", False)),
            policy=policy,
            _connection=connection,
            _lock=lock,
            _owner=control_store,
        )

    @property
    def attached_to(self) -> Any:
        """The owning ``SqliteControlStore`` when attached, else ``None``."""
        return self._owner

    @property
    def durability(self) -> Durability:
        return Durability.DURABLE

    def close(self) -> None:
        if self._owner is not None:
            # The owning control store owns the shared SQLite connection lifecycle.
            return
        with self._lock:
            self._connection.close()

    def __enter__(self) -> "SqliteBlackboardStore":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _require_schema_version(self) -> None:
        try:
            row = self._connection.execute(
                "SELECT value FROM blackboard_meta WHERE key = 'blackboard_schema_version'"
            ).fetchone()
        except sqlite3.OperationalError:
            row = None
        if row is None:
            raise ContractError(
                f"{self.path} has no recorded blackboard schema version; refusing to guess"
            )
        require_version(
            "blackboard schema", json.loads(row[0]), SUPPORTED_BLACKBOARD_VERSIONS
        )

    def _register_schema_version(self) -> None:
        row = self._connection.execute(
            "SELECT value FROM blackboard_meta WHERE key = 'blackboard_schema_version'"
        ).fetchone()
        if row is None:
            self._connection.execute(
                "INSERT INTO blackboard_meta(key, value) VALUES ('blackboard_schema_version', ?)",
                (str(BLACKBOARD_SCHEMA_VERSION),),
            )
            return
        require_version(
            "blackboard schema", json.loads(row[0]), SUPPORTED_BLACKBOARD_VERSIONS
        )

    @staticmethod
    def _row_to_entry(row: tuple[Any, ...]) -> BlackboardEntry:
        return BlackboardEntry(
            namespace=str(row[0]),
            group_id=str(row[1]),
            key=str(row[2]),
            revision=int(row[3]),
            value=json.loads(row[4]),
            author_actor_id=str(row[5]),
            visibility=VisibilityScope(str(row[6])),
            allowed_actors=tuple(json.loads(row[7])),
            created_at=float(row[8]),
            digest=str(row[9]),
            schema_version=int(row[10]),
        )

    def _put_locked(
        self,
        key: str,
        value: Any,
        *,
        namespace: str,
        group_id: str,
        author_actor_id: str,
        expected_revision: int | None,
        visibility: VisibilityScope,
        allowed_actors: Sequence[str],
        now: float | None,
    ) -> BlackboardEntry:
        """Perform a CAS blackboard insert inside an already-open transaction."""
        ns = _non_empty(namespace, "blackboard namespace")
        gid = _non_empty(group_id, "blackboard group_id")
        ekey = _non_empty(key, "blackboard key")
        at = time.time() if now is None else float(now)
        row = self._connection.execute(
            "SELECT MAX(revision) FROM blackboard_entries "
            "WHERE namespace = ? AND group_id = ? AND entry_key = ?",
            (ns, gid, ekey),
        ).fetchone()
        current_rev = int(row[0]) if row is not None and row[0] is not None else None
        if expected_revision is None:
            if current_rev is not None:
                raise StorageConflict(
                    f"blackboard:{ns}:{gid}:{ekey}",
                    f"entry already exists at revision {current_rev}; expected None",
                )
            next_rev = 1
        else:
            if current_rev != expected_revision:
                raise StorageConflict(
                    f"blackboard:{ns}:{gid}:{ekey}",
                    f"stored revision {current_rev!r} does not match expected {expected_revision!r}",
                )
            next_rev = expected_revision + 1
        entry = BlackboardEntry(
            namespace=ns,
            group_id=gid,
            key=ekey,
            revision=next_rev,
            value=json.loads(json.dumps(value, ensure_ascii=False)),
            author_actor_id=author_actor_id,
            visibility=visibility,
            allowed_actors=tuple(allowed_actors),
            created_at=at,
        )
        self._connection.execute(
            "INSERT INTO blackboard_entries("
            "namespace, group_id, entry_key, revision, value_json, author_actor_id, "
            "visibility, allowed_actors_json, created_at, digest, schema_version"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entry.namespace,
                entry.group_id,
                entry.key,
                entry.revision,
                json.dumps(entry.value, ensure_ascii=False, sort_keys=True),
                entry.author_actor_id,
                entry.visibility.value,
                json.dumps(list(entry.allowed_actors), ensure_ascii=False),
                entry.created_at,
                entry.digest,
                entry.schema_version,
            ),
        )
        return entry

    def _put_sync(
        self,
        key: str,
        value: Any,
        *,
        namespace: str,
        group_id: str,
        author_actor_id: str,
        expected_revision: int | None,
        visibility: VisibilityScope,
        allowed_actors: Sequence[str],
        now: float | None,
    ) -> BlackboardEntry:
        if self.read_only:
            raise ContractError(
                f"{self.path} was opened read-only: a reader must not write to what it reads"
            )
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                entry = self._put_locked(
                    key,
                    value,
                    namespace=namespace,
                    group_id=group_id,
                    author_actor_id=author_actor_id,
                    expected_revision=expected_revision,
                    visibility=visibility,
                    allowed_actors=allowed_actors,
                    now=now,
                )
            except BaseException:
                self._connection.execute("ROLLBACK")
                raise
            self._connection.execute("COMMIT")
            return entry

    def _get_sync(
        self,
        key: str,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool,
    ) -> BlackboardEntry | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT namespace, group_id, entry_key, revision, value_json, author_actor_id, "
                "visibility, allowed_actors_json, created_at, digest, schema_version "
                "FROM blackboard_entries WHERE namespace = ? AND group_id = ? AND entry_key = ? "
                "ORDER BY revision DESC LIMIT 1",
                (namespace, group_id, key),
            ).fetchone()
            if row is None:
                return None
            entry = self._row_to_entry(row)
            if not self._policy.allows_entry(
                entry,
                namespace=namespace,
                group_id=group_id,
                reader_actor_id=reader_actor_id,
                is_coordinator=is_coordinator,
            ):
                return None
            return entry

    def _list_sync(
        self,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool,
        prefix: str,
        limit: int,
    ) -> tuple[BlackboardEntry, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")
        with self._lock:
            rows = self._connection.execute(
                "SELECT e.namespace, e.group_id, e.entry_key, e.revision, e.value_json, "
                "e.author_actor_id, e.visibility, e.allowed_actors_json, e.created_at, "
                "e.digest, e.schema_version "
                "FROM blackboard_entries AS e "
                "JOIN (SELECT entry_key, MAX(revision) AS max_rev FROM blackboard_entries "
                "WHERE namespace = ? AND group_id = ? GROUP BY entry_key) AS m "
                "ON e.entry_key = m.entry_key AND e.revision = m.max_rev "
                "WHERE e.namespace = ? AND e.group_id = ? "
                "ORDER BY e.entry_key ASC",
                (namespace, group_id, namespace, group_id),
            ).fetchall()
            found: list[BlackboardEntry] = []
            for row in rows:
                entry = self._row_to_entry(row)
                if prefix and not entry.key.startswith(prefix):
                    continue
                if self._policy.allows_entry(
                    entry,
                    namespace=namespace,
                    group_id=group_id,
                    reader_actor_id=reader_actor_id,
                    is_coordinator=is_coordinator,
                ):
                    found.append(entry)
                    if len(found) >= limit:
                        break
            return tuple(found)

    def _history_sync(
        self,
        key: str,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool,
        limit: int,
    ) -> tuple[BlackboardEntry, ...]:
        if limit <= 0:
            raise ContractError("limit must be positive")
        with self._lock:
            rows = self._connection.execute(
                "SELECT namespace, group_id, entry_key, revision, value_json, author_actor_id, "
                "visibility, allowed_actors_json, created_at, digest, schema_version "
                "FROM blackboard_entries WHERE namespace = ? AND group_id = ? AND entry_key = ? "
                "ORDER BY revision ASC",
                (namespace, group_id, key),
            ).fetchall()
            visible = [
                entry
                for entry in (self._row_to_entry(row) for row in rows)
                if self._policy.allows_entry(
                    entry,
                    namespace=namespace,
                    group_id=group_id,
                    reader_actor_id=reader_actor_id,
                    is_coordinator=is_coordinator,
                )
            ]
            return tuple(visible[-limit:])

    async def put(
        self,
        key: str,
        value: Any,
        *,
        namespace: str,
        group_id: str,
        author_actor_id: str,
        expected_revision: int | None = None,
        visibility: VisibilityScope = VisibilityScope.PUBLIC,
        allowed_actors: Sequence[str] = (),
        now: float | None = None,
    ) -> BlackboardEntry:
        return await asyncio.to_thread(
            lambda: self._put_sync(
                key,
                value,
                namespace=namespace,
                group_id=group_id,
                author_actor_id=author_actor_id,
                expected_revision=expected_revision,
                visibility=visibility,
                allowed_actors=allowed_actors,
                now=now,
            )
        )

    async def get(
        self,
        key: str,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
    ) -> BlackboardEntry | None:
        return await asyncio.to_thread(
            lambda: self._get_sync(
                key,
                namespace=namespace,
                group_id=group_id,
                reader_actor_id=reader_actor_id,
                is_coordinator=is_coordinator,
            )
        )

    async def list_entries(
        self,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
        prefix: str = "",
        limit: int = 200,
    ) -> tuple[BlackboardEntry, ...]:
        return await asyncio.to_thread(
            lambda: self._list_sync(
                namespace=namespace,
                group_id=group_id,
                reader_actor_id=reader_actor_id,
                is_coordinator=is_coordinator,
                prefix=prefix,
                limit=limit,
            )
        )

    async def history(
        self,
        key: str,
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
        limit: int = 50,
    ) -> tuple[BlackboardEntry, ...]:
        return await asyncio.to_thread(
            lambda: self._history_sync(
                key,
                namespace=namespace,
                group_id=group_id,
                reader_actor_id=reader_actor_id,
                is_coordinator=is_coordinator,
                limit=limit,
            )
        )


class PrivateScratchpad:
    """Owner-only note ledger bound to one private :class:`CompartmentScope`."""

    def __init__(self, scope: CompartmentScope, *, ledger: NoteLedger | None = None) -> None:
        if scope.scope_kind != "private":
            raise ContractError("PrivateScratchpad requires a compartment with scope_kind='private'")
        self.scope = scope
        self._ledger = ledger if ledger is not None else NoteLedger()

    def _require_owner(self, actor_id: str) -> None:
        if actor_id != self.scope.actor_id:
            raise ContractError(
                f"actor {actor_id!r} cannot access private scratchpad owned by {self.scope.actor_id!r}"
            )

    def goal(
        self,
        text: str,
        *,
        actor_id: str,
        source: NoteSource = NoteSource.USER,
        evidence: Sequence[str] = (),
    ) -> None:
        self._require_owner(actor_id)
        self._ledger.goal(text, source=source, evidence=evidence)

    def record(
        self,
        section: str,
        text: str,
        *,
        actor_id: str,
        source: NoteSource,
        evidence: Sequence[str] = (),
    ) -> None:
        self._require_owner(actor_id)
        self._ledger.record(section, text, source=source, evidence=evidence)

    def notes(self, *, actor_id: str) -> TaskNotes:
        self._require_owner(actor_id)
        return self._ledger.notes

    def view(
        self,
        *,
        actor_id: str,
        available_evidence: Iterable[str] | None = None,
        max_chars: int = 4000,
    ) -> str:
        self._require_owner(actor_id)
        return self._ledger.view(available_evidence=available_evidence, max_chars=max_chars)


@dataclass(frozen=True)
class ActorViewProjection:
    """The visibility-filtered message view produced for one actor before dispatch."""

    namespace: str
    group_id: str
    actor_id: str
    messages: tuple[Any, ...]
    dropped_count: int
    dropped_reasons: tuple[str, ...] = ()
    source_head: str = ""
    projected_fingerprint: str = ""


class ActorViewProjector:
    """Filter messages and blackboard entries by visibility without mutating sources.

    Messages are grouped using :func:`~yanxu_harness.context.projection.message_fragments`
    so hiding any part of a tool-call/result roundtrip drops the whole fragment atomically,
    preserving protocol validity.
    """

    def __init__(self, policy: CompartmentVisibilityPolicy | None = None) -> None:
        self._policy = policy or CompartmentVisibilityPolicy()

    @staticmethod
    def _metadata_of(
        message: Any,
        position: int,
        metadata_by_index: Mapping[int, Mapping[str, Any]] | None,
    ) -> Mapping[str, Any]:
        if metadata_by_index is not None and position in metadata_by_index:
            return metadata_by_index[position]
        if isinstance(message, Mapping):
            meta = message.get("metadata")
            return meta if isinstance(meta, Mapping) else {}
        meta = getattr(message, "metadata", None)
        return meta if isinstance(meta, Mapping) else {}

    def project_messages(
        self,
        messages: Sequence[Any],
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
        metadata_by_index: Mapping[int, Mapping[str, Any]] | None = None,
        allow_drop_instructions: bool = False,
    ) -> ActorViewProjection:
        """Return a derived view containing only fragments visible to ``reader_actor_id``.

        Refuses to drop system/instruction fragments unless ``allow_drop_instructions=True``
        so a visibility tag cannot silently wipe out system constraints or tool baselines.
        """
        _non_empty(namespace, "projection namespace")
        _non_empty(group_id, "projection group_id")
        _non_empty(reader_actor_id, "projection reader_actor_id")
        fragments = message_fragments(messages)
        kept: list[Any] = []
        dropped_count = 0
        dropped_reasons: list[str] = []
        for fragment in fragments:
            blocked_reason = ""
            for position, message in zip(fragment.positions, fragment.messages):
                meta = self._metadata_of(message, position, metadata_by_index)
                if not meta:
                    continue
                visibility = meta.get("visibility", VisibilityScope.PUBLIC.value)
                msg_ns = str(meta.get("namespace") or namespace)
                msg_gid = str(meta.get("group_id") or group_id)
                author = str(meta.get("author_actor_id") or meta.get("actor_id") or "")
                allowed = tuple(meta.get("allowed_actors") or ())
                to_actors = tuple(meta.get("to_actor_ids") or ())
                if not self._policy.allows_read(
                    visibility,
                    namespace=msg_ns,
                    group_id=msg_gid,
                    reader_namespace=namespace,
                    reader_group_id=group_id,
                    reader_actor_id=reader_actor_id,
                    author_actor_id=author,
                    allowed_actors=allowed,
                    to_actor_ids=to_actors,
                    is_coordinator=is_coordinator,
                ):
                    blocked_reason = (
                        f"fragment@{fragment.positions[0]} hidden "
                        f"(visibility={visibility}, group={msg_gid}, author={author or 'none'})"
                    )
                    break
            if blocked_reason:
                has_instructions = fragment.kind == "instructions" or any(
                    (
                        msg.get("role")
                        if isinstance(msg, Mapping)
                        else getattr(msg, "role", None)
                    )
                    in {"system", "instructions"}
                    for msg in fragment.messages
                )
                if has_instructions and not allow_drop_instructions:
                    raise ContractError(
                        "refusing to drop a system/instructions fragment under visibility filtering "
                        f"({blocked_reason}); pass allow_drop_instructions=True only when the "
                        "caller supplies a replacement baseline"
                    )
                dropped_count += len(fragment.messages)
                dropped_reasons.append(blocked_reason)
            else:
                kept.extend(fragment.messages)
        return ActorViewProjection(
            namespace=namespace,
            group_id=group_id,
            actor_id=reader_actor_id,
            messages=tuple(kept),
            dropped_count=dropped_count,
            dropped_reasons=tuple(dropped_reasons),
            source_head=transcript_fingerprint(messages),
            projected_fingerprint=transcript_fingerprint(kept),
        )

    def filter_blackboard(
        self,
        entries: Sequence[BlackboardEntry],
        *,
        namespace: str,
        group_id: str,
        reader_actor_id: str,
        is_coordinator: bool = False,
    ) -> tuple[BlackboardEntry, ...]:
        """Filter an already-loaded sequence of blackboard entries for one actor."""
        return tuple(
            entry
            for entry in entries
            if self._policy.allows_entry(
                entry,
                namespace=namespace,
                group_id=group_id,
                reader_actor_id=reader_actor_id,
                is_coordinator=is_coordinator,
            )
        )


async def put_and_post_peer_message(
    blackboard: SqliteBlackboardStore,
    control: Any,
    *,
    namespace: str,
    group_id: str,
    key: str,
    value: Any,
    from_actor_id: str,
    to_actor_ids: Sequence[str],
    payload: Mapping[str, Any],
    expected_revision: int | None = None,
    blackboard_visibility: VisibilityScope = VisibilityScope.PUBLIC,
    allowed_actors: Sequence[str] = (),
    message_visibility: Any = "public",
    idempotency_key: str = "",
    causation_event_id: str = "",
    message_id: str = "",
    now: float | None = None,
) -> tuple[BlackboardEntry, Any]:
    """Atomically write a blackboard revision and post a peer message in ONE transaction.

    Refuses loudly unless ``blackboard`` was created via
    :meth:`SqliteBlackboardStore.attach` on the exact same ``control`` store —
    preventing a silent two-database split write.
    """
    if not isinstance(blackboard, SqliteBlackboardStore) or blackboard.attached_to is not control:
        raise ContractError(
            "put_and_post_peer_message requires a SqliteBlackboardStore attached to the exact "
            "same SqliteControlStore via SqliteBlackboardStore.attach(control); refusing to "
            "split a blackboard write and peer wake across two databases"
        )
    if blackboard.read_only:
        raise ContractError(
            f"{blackboard.path} was opened read-only: a reader must not write to what it reads"
        )
    post_locked = getattr(control, "_post_peer_message_locked", None)
    in_tx = getattr(control, "_in_transaction", None)
    require_peer = getattr(control, "_require_peer_enabled", None)
    if not callable(post_locked) or not callable(in_tx) or not callable(require_peer):
        raise ContractError(
            "put_and_post_peer_message requires a SqliteControlStore with peer messaging support"
        )
    require_peer()
    at = time.time() if now is None else float(now)

    def work() -> tuple[BlackboardEntry, Any]:
        entry = blackboard._put_locked(
            key,
            value,
            namespace=namespace,
            group_id=group_id,
            author_actor_id=from_actor_id,
            expected_revision=expected_revision,
            visibility=blackboard_visibility,
            allowed_actors=allowed_actors,
            now=at,
        )
        post_result = post_locked(
            namespace=namespace,
            group_id=group_id,
            from_actor_id=from_actor_id,
            to_actor_ids=to_actor_ids,
            payload=payload,
            visibility=message_visibility,
            idempotency_key=idempotency_key,
            causation_event_id=causation_event_id,
            message_id=message_id,
            at=at,
        )
        return entry, post_result

    return await asyncio.to_thread(in_tx, work)
