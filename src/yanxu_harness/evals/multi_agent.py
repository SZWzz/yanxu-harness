"""Offline multi-agent evaluation probes: leak rate, handoff integrity, deadlock, replay.

Reuses :func:`~yanxu_harness.testing.isolation.assert_no_scope_leak` and keeps every
probe strictly offline and deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..testing.isolation import LeakFinding, assert_no_scope_leak

__all__ = [
    "DeadlockFinding",
    "HandoffIntegrityReport",
    "ReplayComparison",
    "ScopeLeakProbeReport",
    "check_handoff_context_integrity",
    "compare_multi_agent_replay",
    "detect_deadlock_or_ping_pong",
    "run_scope_leak_probe",
]


@dataclass(frozen=True)
class ScopeLeakProbeReport:
    """Measured scope-leak rate across one or more actor surfaces."""

    total_probes: int
    leaked_probes: int
    findings: tuple[LeakFinding, ...]

    @property
    def leak_rate(self) -> float:
        return 0.0 if self.total_probes == 0 else self.leaked_probes / self.total_probes

    @property
    def clean(self) -> bool:
        return self.leaked_probes == 0


@dataclass(frozen=True)
class HandoffIntegrityReport:
    """Whether a handoff receipt preserved the expected context digest."""

    handoff_id: str
    intact: bool
    expected_digest: str
    actual_digest: str
    reason: str = ""


@dataclass(frozen=True)
class DeadlockFinding:
    """Detected stall or ping-pong loop in a group snapshot."""

    kind: str
    detail: str


@dataclass(frozen=True)
class ReplayComparison:
    """Deterministic comparison between baseline and candidate multi-agent traces."""

    matched: bool
    differences: tuple[str, ...]


def run_scope_leak_probe(
    surfaces: Sequence[tuple[str, Any, bool]],
    *,
    sentinels: Mapping[str, Mapping[str, Any] | str],
    reader_group_id: str | None = None,
) -> ScopeLeakProbeReport:
    """Scan ``(reader_actor_id, surface, is_coordinator)`` tuples for forbidden sentinels."""
    leaked = 0
    findings: list[LeakFinding] = []
    for reader_actor_id, surface, is_coordinator in surfaces:
        try:
            assert_no_scope_leak(
                surface,
                reader_actor_id=reader_actor_id,
                sentinels=sentinels,
                reader_group_id=reader_group_id,
                is_coordinator=is_coordinator,
            )
        except AssertionError as exc:
            leaked += 1
            findings.append(
                LeakFinding(
                    path=reader_actor_id,
                    sentinel="detected",
                    owner="probe",
                    excerpt=str(exc)[:240],
                )
            )
    return ScopeLeakProbeReport(
        total_probes=len(surfaces),
        leaked_probes=leaked,
        findings=tuple(findings),
    )


def check_handoff_context_integrity(
    receipt: Any,
    *,
    expected_context_digest: str,
    projected_fingerprint: str = "",
) -> HandoffIntegrityReport:
    """Check that a handoff receipt carries the expected context digest."""
    handoff_id = str(getattr(receipt, "handoff_id", "") or "")
    actual = str(getattr(receipt, "context_digest", "") or "")
    if not actual:
        return HandoffIntegrityReport(
            handoff_id=handoff_id,
            intact=False,
            expected_digest=expected_context_digest,
            actual_digest=actual,
            reason="handoff receipt is missing context_digest",
        )
    if actual != expected_context_digest:
        return HandoffIntegrityReport(
            handoff_id=handoff_id,
            intact=False,
            expected_digest=expected_context_digest,
            actual_digest=actual,
            reason="handoff context_digest drifted from expected digest",
        )
    if projected_fingerprint and projected_fingerprint != actual:
        return HandoffIntegrityReport(
            handoff_id=handoff_id,
            intact=False,
            expected_digest=expected_context_digest,
            actual_digest=projected_fingerprint,
            reason="receiver projected view fingerprint differs from handoff context_digest",
        )
    return HandoffIntegrityReport(
        handoff_id=handoff_id,
        intact=True,
        expected_digest=expected_context_digest,
        actual_digest=actual,
    )


def detect_deadlock_or_ping_pong(
    snapshot: Any,
    *,
    registered_actor_ids: Sequence[str],
    paused_actor_ids: Sequence[str] = (),
    stalled_barrier_rounds: int = 0,
    max_barrier_stall: int = 3,
) -> tuple[DeadlockFinding, ...]:
    """Detect all-paused deadlocks, stalled fanout barriers, and tripped ping-pong breakers."""
    findings: list[DeadlockFinding] = []
    breaker = getattr(snapshot, "breaker", None)
    if breaker is not None and getattr(breaker, "tripped", False):
        reason = str(getattr(breaker, "tripped_reason", ""))
        kind = "ping_pong" if "ping_pong" in reason else "circuit_breaker"
        findings.append(DeadlockFinding(kind=kind, detail=reason))
    reg_set = set(registered_actor_ids)
    paused_set = set(paused_actor_ids)
    status_val = getattr(getattr(snapshot, "status", None), "value", str(getattr(snapshot, "status", "")))
    if reg_set and reg_set.issubset(paused_set) and status_val == "active":
        findings.append(
            DeadlockFinding(
                kind="all_paused_deadlock",
                detail="all registered actors are paused while group remains active",
            )
        )
    if stalled_barrier_rounds >= max_barrier_stall:
        findings.append(
            DeadlockFinding(
                kind="barrier_deadlock",
                detail=f"fanout barrier stalled for {stalled_barrier_rounds} rounds (limit {max_barrier_stall})",
            )
        )
    return tuple(findings)


def compare_multi_agent_replay(
    baseline: Sequence[Mapping[str, Any]],
    candidate: Sequence[Mapping[str, Any]],
) -> ReplayComparison:
    """Compare two recorded multi-agent turn traces deterministically."""
    diffs: list[str] = []
    if len(baseline) != len(candidate):
        diffs.append(f"length mismatch: baseline={len(baseline)} candidate={len(candidate)}")
    for idx, (left, right) in enumerate(zip(baseline, candidate)):
        if dict(left) != dict(right):
            diffs.append(f"step {idx}: baseline={dict(left)} candidate={dict(right)}")
    return ReplayComparison(matched=not diffs, differences=tuple(diffs))
