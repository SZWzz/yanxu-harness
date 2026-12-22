"""Events carry versions, refuse private payloads, and replay from a cursor."""

from __future__ import annotations

import pytest

from yanxu_harness.errors import ContractError, VersionRefused
from yanxu_harness.events import EVENT_SCHEMA_VERSION, Event, EventKind, assert_public_payload
from yanxu_harness.versioning import (
    canonical_json,
    fingerprint,
    fingerprint_value,
    require_version,
)


def test_an_event_round_trips_its_public_payload() -> None:
    event = Event(kind=EventKind.TEXT_DELTA, payload={"text": "海边的信号塔"}, sequence=3, run_id="r1")
    assert event.schema_version == EVENT_SCHEMA_VERSION
    assert event.payload["text"] == "海边的信号塔"


@pytest.mark.parametrize(
    "payload",
    [
        {"api_key": "sk-live"},
        {"Authorization": "Bearer abc"},
        {"nested": {"headers": {"x": "y"}}},
        {"frames": [{"signature": "sig"}]},
        {"reasoning_details": [{"blob": "..."}]},
    ],
)
def test_private_material_is_refused_at_any_depth(payload: dict) -> None:
    with pytest.raises(ContractError) as excinfo:
        assert_public_payload(payload)
    assert "private material" in str(excinfo.value)


def test_a_non_serialisable_payload_is_refused() -> None:
    """An event that cannot be persisted must fail at construction, not at write time."""
    with pytest.raises(ContractError):
        assert_public_payload({"handle": object()})


def test_a_future_event_version_is_refused_not_guessed() -> None:
    with pytest.raises(VersionRefused) as excinfo:
        Event(kind=EventKind.RUN_STARTED, schema_version=EVENT_SCHEMA_VERSION + 1)
    assert excinfo.value.version == EVENT_SCHEMA_VERSION + 1


def test_require_version_refuses_bool_and_non_ints() -> None:
    for bogus in (True, "1", 1.0, None):
        with pytest.raises(VersionRefused):
            require_version("checkpoint", bogus)


def test_fingerprints_are_canonical_and_stable() -> None:
    left = {"b": [1, 2], "a": "海"}
    right = {"a": "海", "b": [1, 2]}
    assert fingerprint(left) == fingerprint(right)
    assert fingerprint(left).startswith("sha256:")
    assert canonical_json(left) == '{"a":"海","b":[1,2]}'
    # Set ordering must not leak into the digest: two equal sets fingerprint alike.
    assert fingerprint({"s": {"x", "y"}}) == fingerprint({"s": {"y", "x"}})


def test_different_values_produce_different_fingerprints() -> None:
    assert fingerprint({"a": 1}) != fingerprint({"a": 2})
    assert fingerprint_value("1") != fingerprint_value(1)


def test_fingerprint_refuses_unserialisable_values() -> None:
    with pytest.raises(TypeError):
        fingerprint({"handle": object()})


def test_event_kind_must_be_a_member() -> None:
    with pytest.raises(ContractError):
        Event(kind="text_delta")  # type: ignore[arg-type]


def test_negative_sequence_is_refused() -> None:
    with pytest.raises(ContractError):
        Event(kind=EventKind.RUN_STARTED, sequence=-1)


def test_event_v2_causal_metadata_and_v1_backward_read() -> None:
    from yanxu_harness.events import EventVisibility, assert_public_event
    from yanxu_harness.runtime.envelope import EventEnvelope
    from yanxu_harness.versioning import SUPPORTED_EVENT_VERSIONS

    assert EVENT_SCHEMA_VERSION == 2
    assert SUPPORTED_EVENT_VERSIONS == (1, 2)

    event = Event(
        kind=EventKind.TURN_STARTED,
        payload={"turn": 1},
        sequence=4,
        run_id="r1",
        group_id="g1",
        actor_id="critic",
        causation_event_id="evt-3",
        visibility=EventVisibility.PUBLIC,
    )
    assert event.schema_version == 2
    assert event.group_id == "g1"
    assert event.actor_id == "critic"
    assert event.causation_event_id == "evt-3"
    assert event.visibility is EventVisibility.PUBLIC
    assert event.is_public is True
    assert_public_event(event)

    record = event.to_record()
    assert Event.from_record(record) == event

    # v1 record without causal metadata remains readable without guessing future fields
    v1_record = {
        "schema_version": 1,
        "kind": EventKind.TEXT_DELTA.value,
        "payload": {"text": "legacy"},
        "sequence": 1,
        "run_id": "r0",
        "at": 12.5,
    }
    legacy = Event.from_record(v1_record)
    assert legacy.schema_version == 1
    assert legacy.group_id is None
    assert legacy.actor_id is None
    assert legacy.causation_event_id is None
    assert legacy.visibility is EventVisibility.PUBLIC
    assert legacy.payload == {"text": "legacy"}

    # Non-public events are refused by assert_public_event
    private_event = Event(
        kind=EventKind.THINKING_DELTA,
        payload={"text": "internal draft"},
        group_id="g1",
        actor_id="writer",
        visibility=EventVisibility.PRIVATE,
    )
    assert private_event.is_public is False
    with pytest.raises(ContractError, match="public"):
        assert_public_event(private_event)

    host_event = Event(
        kind=EventKind.ERROR,
        payload={"code": "policy"},
        visibility=EventVisibility.HOST_ONLY,
    )
    with pytest.raises(ContractError, match="public"):
        assert_public_event(host_event)

    # Whitespace-only causal metadata is refused
    with pytest.raises(ContractError):
        Event(kind=EventKind.TURN_STARTED, group_id="   ")
    with pytest.raises(ContractError):
        Event(kind=EventKind.TURN_STARTED, actor_id="")
    with pytest.raises(ContractError):
        Event(kind=EventKind.TURN_STARTED, causation_event_id=" ")

    # Unknown version / missing schema_version refused
    with pytest.raises(VersionRefused):
        Event.from_record({**v1_record, "schema_version": 3})
    with pytest.raises(ContractError):
        Event.from_record({"kind": EventKind.TEXT_DELTA.value, "payload": {}})

    # EventEnvelope optionally preserves causal metadata while keeping v1 records compact
    plain_env = EventEnvelope(namespace="ns", run_id="r1", attempt_id="a1", kind="turn_started")
    assert "group_id" not in plain_env.to_record()
    causal_env = EventEnvelope(
        namespace="ns",
        run_id="r1",
        attempt_id="a1",
        kind="turn_started",
        group_id="g1",
        actor_id="critic",
        causation_event_id="evt-3",
        visibility="private",
    )
    assert EventEnvelope.from_record(causal_env.to_record()) == causal_env
    retagged = causal_env.for_attempt("a2", sequence=2)
    assert retagged.group_id == "g1"
    assert retagged.actor_id == "critic"
    assert retagged.causation_event_id == "evt-3"
    assert retagged.visibility == "private"
    with pytest.raises(ContractError):
        EventEnvelope(
            namespace="ns", run_id="r1", attempt_id="a1", kind="x", visibility="secret"
        )


def test_event_v2_causal_metadata_persists_in_memory_and_sqlite(tmp_path) -> None:
    import asyncio
    import sqlite3

    from yanxu_harness.events import EventVisibility
    from yanxu_harness.storage.memory import InMemoryPersistence
    from yanxu_harness.storage.ports import StoredEvent
    from yanxu_harness.storage.sqlite import SqlitePersistence

    async def roundtrip(store) -> None:
        written = await store.append_events(
            [
                StoredEvent(
                    sequence=0,
                    kind=EventKind.TURN_STARTED.value,
                    payload={"turn": 2},
                    run_id="r1",
                    at=100.0,
                    group_id="g1",
                    actor_id="critic",
                    causation_event_id="evt-1",
                    visibility=EventVisibility.PRIVATE.value,
                )
            ]
        )
        assert written[0].group_id == "g1"
        assert written[0].actor_id == "critic"
        assert written[0].causation_event_id == "evt-1"
        assert written[0].visibility == "private"
        replayed = await store.read_events(after=-1, limit=10)
        assert len(replayed) == 1
        assert replayed[0].group_id == "g1"
        assert replayed[0].actor_id == "critic"
        assert replayed[0].causation_event_id == "evt-1"
        assert replayed[0].visibility == "private"

    asyncio.run(roundtrip(InMemoryPersistence()))

    db = tmp_path / "runs.db"
    sqlite_store = SqlitePersistence(db)
    asyncio.run(roundtrip(sqlite_store))
    sqlite_store.close()

    # Legacy 5-column events table remains readable in read_only=True mode without migration
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.executescript(
        """
        CREATE TABLE harness_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO harness_meta VALUES ('schema_version', '1');
        CREATE TABLE runs (run_id TEXT PRIMARY KEY, version INTEGER NOT NULL, state TEXT NOT NULL, updated_at REAL NOT NULL);
        CREATE TABLE leases (resource TEXT PRIMARY KEY, holder TEXT NOT NULL, token TEXT NOT NULL, fencing_token INTEGER NOT NULL, expires_at REAL NOT NULL);
        CREATE TABLE events (sequence INTEGER PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL, run_id TEXT, at REAL NOT NULL);
        INSERT INTO events VALUES (0, 'run_started', '{}', 'r0', 1.0);
        """
    )
    conn.commit()
    conn.close()

    reader = SqlitePersistence(legacy_db, read_only=True)
    events = asyncio.run(reader.read_events(after=-1, limit=10))
    reader.close()
    assert len(events) == 1
    assert events[0].group_id is None
    assert events[0].visibility == "public"
