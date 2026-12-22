"""Cross-compartment leak assertion fixtures and blackboard contract suite."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from ..context.compartments import (
    ActorViewProjection,
    BlackboardEntry,
    BlackboardStore,
    VisibilityScope,
)
from ..errors import ContractError
from ..events import Event
from ..storage.ports import StorageConflict

__all__ = [
    "LeakFinding",
    "ScopeLeakReport",
    "assert_no_scope_leak",
    "check_blackboard_contract",
]


@dataclass(frozen=True)
class LeakFinding:
    """One sentinel detected in a surface that must not carry it."""

    path: str
    sentinel: str
    owner: str
    excerpt: str


@dataclass(frozen=True)
class ScopeLeakReport:
    """Outcome of scanning a projected view, event stream, or payload."""

    actor_id: str
    findings: tuple[LeakFinding, ...]
    checked_count: int

    @property
    def clean(self) -> bool:
        return not self.findings


def _sentinel_allowed(
    spec: Mapping[str, Any],
    *,
    reader_actor_id: str,
    reader_group_id: str | None,
    is_coordinator: bool,
) -> bool:
    group_id = spec.get("group_id")
    if group_id is not None and reader_group_id is not None and group_id != reader_group_id:
        return False
    visibility = str(spec.get("visibility") or VisibilityScope.PRIVATE.value)
    owner = str(spec.get("owner") or "")
    allowed = tuple(spec.get("allowed_actors") or ())
    if visibility == VisibilityScope.PUBLIC.value:
        if group_id is not None and reader_group_id is None:
            return False
        return True
    if visibility == VisibilityScope.COORDINATOR_ONLY.value:
        return bool(is_coordinator)
    return reader_actor_id == owner or reader_actor_id in allowed


def _scan_value(
    value: Any,
    path: str,
    forbidden: Mapping[str, Mapping[str, Any]],
    findings: list[LeakFinding],
    seen: set[int],
) -> int:
    checked = 0
    if isinstance(value, str):
        checked += 1
        for sentinel, spec in forbidden.items():
            if sentinel in value:
                findings.append(
                    LeakFinding(
                        path=path,
                        sentinel=sentinel,
                        owner=str(spec.get("owner") or ""),
                        excerpt=value[:120],
                    )
                )
        return checked
    obj_id = id(value)
    if obj_id in seen:
        return 0
    if isinstance(value, ActorViewProjection):
        seen.add(obj_id)
        return _scan_value(value.messages, f"{path}.messages", forbidden, findings, seen)
    if isinstance(value, BlackboardEntry):
        seen.add(obj_id)
        return _scan_value(value.value, f"{path}.value", forbidden, findings, seen)
    if isinstance(value, Event):
        seen.add(obj_id)
        return _scan_value(value.payload, f"{path}.payload", forbidden, findings, seen)
    if isinstance(value, Mapping):
        seen.add(obj_id)
        for key, item in value.items():
            checked += _scan_value(item, f"{path}.{key}", forbidden, findings, seen)
        return checked
    if isinstance(value, (list, tuple)):
        seen.add(obj_id)
        for index, item in enumerate(value):
            checked += _scan_value(item, f"{path}[{index}]", forbidden, findings, seen)
        return checked
    # Scan PeerMessage, EventEnvelope, GroupRecord, ActorSpec, TaskRecord, etc.
    for method_name in ("to_record", "as_dict"):
        projector = getattr(value, method_name, None)
        if callable(projector):
            seen.add(obj_id)
            return _scan_value(projector(), f"{path}.{method_name}()", forbidden, findings, seen)
    return checked


def assert_no_scope_leak(
    surface: Any,
    *,
    reader_actor_id: str,
    sentinels: Mapping[str, Mapping[str, Any] | str],
    reader_group_id: str | None = None,
    is_coordinator: bool = False,
) -> ScopeLeakReport:
    """Assert that ``surface`` carries no sentinel belonging to another compartment.

    ``sentinels`` maps a unique marker string to either an owner actor id or a metadata
    mapping with keys ``owner``, ``visibility`` (``public|private|coordinator_only``),
    optional ``group_id`` and optional ``allowed_actors``.
    """
    forbidden: dict[str, Mapping[str, Any]] = {}
    for sentinel, raw_spec in sentinels.items():
        spec = (
            {"owner": raw_spec, "visibility": VisibilityScope.PRIVATE.value}
            if isinstance(raw_spec, str)
            else dict(raw_spec)
        )
        if not _sentinel_allowed(
            spec,
            reader_actor_id=reader_actor_id,
            reader_group_id=reader_group_id,
            is_coordinator=is_coordinator,
        ):
            forbidden[sentinel] = spec
    findings: list[LeakFinding] = []
    checked = _scan_value(surface, "surface", forbidden, findings, set())
    report = ScopeLeakReport(
        actor_id=reader_actor_id,
        findings=tuple(findings),
        checked_count=checked,
    )
    if findings:
        details = "; ".join(
            f"{item.path} leaked {item.sentinel!r} (owner={item.owner!r})"
            for item in findings
        )
        raise AssertionError(
            f"cross-compartment scope leak detected for actor {reader_actor_id!r}: {details}"
        )
    return report


async def check_blackboard_contract(factory: Callable[[], BlackboardStore]) -> None:
    """Shared contract test suite for any :class:`BlackboardStore` implementation."""
    store = factory()
    try:
        # Create with CAS expected_revision=None
        e1 = await store.put(
            "summary",
            {"text": "v1"},
            namespace="ns",
            group_id="g1",
            author_actor_id="alice",
        )
        assert e1.revision == 1

        # Duplicate create refused
        try:
            await store.put(
                "summary",
                {"text": "dup"},
                namespace="ns",
                group_id="g1",
                author_actor_id="bob",
                expected_revision=None,
            )
        except StorageConflict:
            pass
        else:
            raise AssertionError("expected StorageConflict on duplicate create")

        # Update with matching revision succeeds; stale revision fails
        e2 = await store.put(
            "summary",
            {"text": "v2"},
            namespace="ns",
            group_id="g1",
            author_actor_id="bob",
            expected_revision=1,
        )
        assert e2.revision == 2
        try:
            await store.put(
                "summary",
                {"text": "stale"},
                namespace="ns",
                group_id="g1",
                author_actor_id="alice",
                expected_revision=1,
            )
        except StorageConflict:
            pass
        else:
            raise AssertionError("expected StorageConflict on stale revision")

        # History is immutable and ordered
        hist = await store.history(
            "summary", namespace="ns", group_id="g1", reader_actor_id="carol"
        )
        assert [item.revision for item in hist] == [1, 2]
        assert [item.value for item in hist] == [{"text": "v1"}, {"text": "v2"}]

        # Cross-group and cross-namespace isolation
        assert (
            await store.get("summary", namespace="ns", group_id="g2", reader_actor_id="alice")
            is None
        )
        assert (
            await store.get("summary", namespace="other", group_id="g1", reader_actor_id="alice")
            is None
        )

        # Private entry visible only to owner and allowed_actors (not coordinator implicitly)
        await store.put(
            "alice_note",
            {"note": "ALICE_PRIVATE_SENTINEL"},
            namespace="ns",
            group_id="g1",
            author_actor_id="alice",
            visibility=VisibilityScope.PRIVATE,
            allowed_actors=("alice", "dave"),
        )
        assert (
            await store.get("alice_note", namespace="ns", group_id="g1", reader_actor_id="alice")
            is not None
        )
        assert (
            await store.get("alice_note", namespace="ns", group_id="g1", reader_actor_id="dave")
            is not None
        )
        assert (
            await store.get("alice_note", namespace="ns", group_id="g1", reader_actor_id="bob")
            is None
        )
        assert (
            await store.get(
                "alice_note",
                namespace="ns",
                group_id="g1",
                reader_actor_id="lead",
                is_coordinator=True,
            )
            is None
        )

        # Coordinator-only entry visible only to coordinator
        await store.put(
            "coord_state",
            {"phase": "review"},
            namespace="ns",
            group_id="g1",
            author_actor_id="lead",
            visibility=VisibilityScope.COORDINATOR_ONLY,
        )
        assert (
            await store.get("coord_state", namespace="ns", group_id="g1", reader_actor_id="alice")
            is None
        )
        assert (
            await store.get(
                "coord_state",
                namespace="ns",
                group_id="g1",
                reader_actor_id="lead",
                is_coordinator=True,
            )
            is not None
        )

        # Private list_entries never leaks hidden entries to Bob
        bob_entries = await store.list_entries(
            namespace="ns", group_id="g1", reader_actor_id="bob"
        )
        assert [item.key for item in bob_entries] == ["summary"]
        assert_no_scope_leak(
            bob_entries,
            reader_actor_id="bob",
            sentinels={"ALICE_PRIVATE_SENTINEL": {"owner": "alice", "visibility": "private"}},
        )

        # Credential-shaped keys refused even on private entries
        try:
            await store.put(
                "bad",
                {"api_key": "sk-nope"},
                namespace="ns",
                group_id="g1",
                author_actor_id="alice",
                visibility=VisibilityScope.PRIVATE,
            )
        except ContractError:
            pass
        else:
            raise AssertionError("expected ContractError on private payload key")
    finally:
        closer = getattr(store, "close", None)
        if callable(closer):
            closer()
