"""Neutral, versioned events and the ports that publish and replay them.

An event is the durable record of something that already happened. Two rules
follow from that and are enforced here rather than in documentation:

* **Public payloads are public.** Credentials, provider-internal frames,
  signatures and transport headers must never reach an event payload. A host
  that wants to keep private material keeps it in its own storage, keyed by the
  event, and never in the payload that is fanned out to clients and backups.
* **Ordering is explicit.** Events carry a monotonically increasing
  ``sequence`` per stream. Readers resume from a cursor, so a dropped fanout
  can be repaired by replay instead of by re-running the work.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from .errors import ContractError
from .versioning import SUPPORTED_EVENT_VERSIONS, require_version

__all__ = [
    "EVENT_SCHEMA_VERSION",
    "Event",
    "EventKind",
    "EventSink",
    "EventReader",
    "EventVisibility",
    "assert_public_event",
    "assert_public_payload",
    "PRIVATE_PAYLOAD_KEYS",
]

#: Schema version written for new events. Readers must accept every version in
#: :data:`yanxu_harness.versioning.SUPPORTED_EVENT_VERSIONS`.
EVENT_SCHEMA_VERSION = 2


class EventVisibility(str, Enum):
    """Who may observe a committed event.

    ``PUBLIC`` events are eligible for broad fanout once their payload passes
    :func:`assert_public_payload`. ``PRIVATE`` events belong to one actor's
    compartment and ``HOST_ONLY`` events stay inside the embedding host.
    """

    PUBLIC = "public"
    PRIVATE = "private"
    HOST_ONLY = "host_only"

#: Key names that never belong in a public payload. Matched case-insensitively
#: against every mapping key, at any depth.
PRIVATE_PAYLOAD_KEYS = frozenset(
    {
        "access_token",
        "api_key",
        "apikey",
        "authorization",
        "auth_header",
        "bearer",
        "cookie",
        "credentials",
        "credential",
        "encrypted_content",
        "headers",
        "password",
        "provider_raw",
        "raw_frames",
        "raw_response",
        "reasoning_details",
        "refresh_token",
        "secret",
        "set_cookie",
        "signature",
        # The core's private continuation fields: a public event payload must not carry
        # them under any spelling, because one escaping is enough to leak a provider's
        # private reasoning material into a stored event.
        "text_signature",
        "thinking_signature",
        "thought_signature",
    }
)


class EventKind(str, Enum):
    """The neutral event vocabulary.

    The host projects these into its own names; this enum is not a product
    contract and hosts must not be forced to rename their public events.
    """

    RUN_STARTED = "run_started"
    TURN_STARTED = "turn_started"
    TEXT_DELTA = "text_delta"
    THINKING_DELTA = "thinking_delta"
    TOOL_CALL_STARTED = "tool_call_started"
    TOOL_CALL_FINISHED = "tool_call_finished"
    APPROVAL_REQUESTED = "approval_requested"
    RUN_SUSPENDED = "run_suspended"
    #: A cancellation the run observed (requested while it was paused, or delivered to a
    #: live driver). Distinct from ``RUN_FINISHED``: the run ended *because* someone asked
    #: it to, and that reason is what a reader must not have to infer from a status alone.
    RUN_CANCELLED = "run_cancelled"
    USAGE_REPORTED = "usage_reported"
    RUN_FINISHED = "run_finished"
    ERROR = "error"
    #: A *real* model request reached the dispatch window. Committed before the send, so a
    #: request that never comes back is still visible as started — which is a different
    #: fact from "the request was allowed to be sent", and from "the provider received it".
    MODEL_REQUEST_DISPATCHED = "model_request_dispatched"
    #: One tool call was observed: the driver knows what happened to it, and (when the
    #: handler ran in this process) how long it took. Committed with the observation, so the
    #: timing survives the turn that clears the batch partition. It says what the *driver*
    #: learned, which for a call stuck in a dispatch window is "unknown", not "done".
    TOOL_CALL_OBSERVED = "tool_call_observed"
    #: The response to one real request instance was accepted, with the measurements the
    #: driver took at the I/O boundary (monotonic duration, request-body size and whatever
    #: usage the provider reported). Keyed by the request instance, not by the logical model
    #: action: a retry is a second request with its own cost.
    MODEL_REQUEST_COMPLETED = "model_request_completed"


def _reject_private_keys(value: Any, path: str) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ContractError(f"{path}: event payload keys must be strings, got {key!r}")
            if key.lower() in PRIVATE_PAYLOAD_KEYS:
                raise ContractError(
                    f"{path}.{key}: private material is not allowed in a public event payload"
                )
            _reject_private_keys(item, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _reject_private_keys(item, f"{path}[{index}]")
    elif isinstance(value, (str, int, float, bool)) or value is None:
        return
    else:
        raise ContractError(
            f"{path}: event payloads must be JSON-serialisable, got {type(value).__name__}"
        )


def assert_public_payload(payload: Mapping[str, Any]) -> None:
    """Raise :class:`ContractError` if ``payload`` carries private or unusable data."""
    if not isinstance(payload, Mapping):
        raise ContractError(f"event payload must be a mapping, got {type(payload).__name__}")
    _reject_private_keys(payload, "payload")


def _optional_causal_id(value: str | None, name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"event {name} must be a non-empty string or None")
    return value


@dataclass(frozen=True)
class Event:
    """One durable event. ``payload`` is public by construction."""

    kind: EventKind
    payload: Mapping[str, Any] = field(default_factory=dict)
    sequence: int = 0
    run_id: str | None = None
    schema_version: int = EVENT_SCHEMA_VERSION
    at: float = field(default_factory=time.time)
    #: Optional multi-agent causal metadata (introduced in schema version 2).
    group_id: str | None = None
    actor_id: str | None = None
    causation_event_id: str | None = None
    visibility: EventVisibility = EventVisibility.PUBLIC

    def __post_init__(self) -> None:
        require_version("event", self.schema_version, SUPPORTED_EVENT_VERSIONS)
        if self.sequence < 0:
            raise ContractError(f"event sequence must be >= 0, got {self.sequence}")
        if not isinstance(self.kind, EventKind):
            raise ContractError(f"event kind must be an EventKind, got {self.kind!r}")
        if not isinstance(self.visibility, EventVisibility):
            raise ContractError(
                f"event visibility must be an EventVisibility, got {self.visibility!r}"
            )
        object.__setattr__(self, "group_id", _optional_causal_id(self.group_id, "group_id"))
        object.__setattr__(self, "actor_id", _optional_causal_id(self.actor_id, "actor_id"))
        object.__setattr__(
            self,
            "causation_event_id",
            _optional_causal_id(self.causation_event_id, "causation_event_id"),
        )
        assert_public_payload(self.payload)

    @property
    def is_public(self) -> bool:
        """True only when this event is marked eligible for public fanout."""
        return self.visibility is EventVisibility.PUBLIC

    def to_record(self) -> Mapping[str, Any]:
        """Serialise this event according to its declared ``schema_version``."""
        record: dict[str, Any] = {
            "schema_version": self.schema_version,
            "kind": self.kind.value,
            "payload": dict(self.payload),
            "sequence": self.sequence,
            "run_id": self.run_id,
            "at": self.at,
        }
        if self.schema_version >= 2:
            record["group_id"] = self.group_id
            record["actor_id"] = self.actor_id
            record["causation_event_id"] = self.causation_event_id
            record["visibility"] = self.visibility.value
        return record

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "Event":
        """Read a v1 or v2 event record; refuse missing or unknown schema versions."""
        if not isinstance(record, Mapping):
            raise ContractError(f"event record must be a mapping, got {type(record).__name__}")
        if "schema_version" not in record:
            raise ContractError(
                "an event record without a schema_version cannot be interpreted; refusing "
                "instead of guessing"
            )
        version = require_version("event", record["schema_version"], SUPPORTED_EVENT_VERSIONS)
        try:
            kind = EventKind(str(record.get("kind") or ""))
        except ValueError as exc:
            raise ContractError(f"unknown event kind {record.get('kind')!r}") from exc
        if version == 1:
            visibility = EventVisibility.PUBLIC
            group_id = None
            actor_id = None
            causation_event_id = None
        else:
            raw_visibility = record.get("visibility", EventVisibility.PUBLIC.value)
            try:
                visibility = EventVisibility(raw_visibility)
            except ValueError as exc:
                raise ContractError(f"unknown event visibility {raw_visibility!r}") from exc
            group_id = record.get("group_id")
            actor_id = record.get("actor_id")
            causation_event_id = record.get("causation_event_id")
        return cls(
            kind=kind,
            payload=dict(record.get("payload") or {}),
            sequence=int(record.get("sequence") or 0),
            run_id=record.get("run_id"),
            schema_version=version,
            at=float(record.get("at") or 0.0),
            group_id=group_id,
            actor_id=actor_id,
            causation_event_id=causation_event_id,
            visibility=visibility,
        )


def assert_public_event(event: Event) -> None:
    """Raise :class:`ContractError` if ``event`` is not safe for public fanout.

    Checks both the envelope ``visibility`` and the payload contents so private
    actor reasoning or host-only diagnostics can never enter a public stream.
    """
    if not isinstance(event, Event):
        raise ContractError(f"expected an Event, got {type(event).__name__}")
    if event.visibility is not EventVisibility.PUBLIC:
        raise ContractError(
            f"event with visibility {event.visibility.value!r} cannot enter a public fanout stream"
        )
    assert_public_payload(event.payload)


@runtime_checkable
class EventSink(Protocol):
    """Publish events. Publishing must not be able to undo committed facts."""

    async def emit(self, event: Event) -> None:
        """Persist (when durable) and fan out ``event``."""


@runtime_checkable
class EventReader(Protocol):
    """Replay events from a cursor so a lost fanout can be repaired."""

    async def read_after(self, cursor: int, limit: int = 100) -> Sequence[Event]:
        """Return events with ``sequence > cursor``, oldest first."""
