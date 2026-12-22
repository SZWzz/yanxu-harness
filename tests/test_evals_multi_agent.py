"""Unit tests for offline multi-agent evaluation probes."""

from __future__ import annotations

from yanxu_harness.evals import (
    check_handoff_context_integrity,
    compare_multi_agent_replay,
    detect_deadlock_or_ping_pong,
    run_scope_leak_probe,
)
from yanxu_harness.groups import GroupSnapshot, HandoffReceipt, TopologyKind, TurnCircuitBreaker


def test_scope_leak_probe_measures_leak_rate() -> None:
    sentinels = {"ALICE_PRIV": {"owner": "alice", "visibility": "private"}}
    clean_report = run_scope_leak_probe(
        [("alice", {"text": "ALICE_PRIV"}, False), ("bob", {"text": "public"}, False)],
        sentinels=sentinels,
    )
    assert clean_report.clean is True and clean_report.leak_rate == 0.0

    leaked_report = run_scope_leak_probe(
        [("alice", {"text": "ALICE_PRIV"}, False), ("bob", {"text": "ALICE_PRIV"}, False)],
        sentinels=sentinels,
    )
    assert leaked_report.clean is False
    assert leaked_report.leaked_probes == 1
    assert leaked_report.leak_rate == 0.5


def test_handoff_integrity_and_deadlock_and_replay_probes() -> None:
    receipt = HandoffReceipt(
        handoff_id="ho-1",
        namespace="ns",
        group_id="g1",
        turn_seq=1,
        from_actor_id="a",
        to_actor_id="b",
        context_digest="sha256:expected",
    )
    assert check_handoff_context_integrity(
        receipt, expected_context_digest="sha256:expected", projected_fingerprint="sha256:expected"
    ).intact is True
    assert check_handoff_context_integrity(
        receipt, expected_context_digest="sha256:other"
    ).intact is False
    assert check_handoff_context_integrity(
        receipt, expected_context_digest="sha256:expected", projected_fingerprint="sha256:drift"
    ).intact is False

    breaker = TurnCircuitBreaker(max_total_turns=10, max_ping_pong_cycles=2)
    for aid in ("a", "b", "a", "b"):
        breaker = breaker.record((aid,))
    snap = GroupSnapshot(
        namespace="ns",
        group_id="g1",
        topology_kind=TopologyKind.HANDOFF,
        breaker=breaker,
    )
    findings = detect_deadlock_or_ping_pong(
        snap,
        registered_actor_ids=("a", "b"),
        paused_actor_ids=("a", "b"),
        stalled_barrier_rounds=3,
    )
    kinds = {item.kind for item in findings}
    assert kinds == {"ping_pong", "all_paused_deadlock", "barrier_deadlock"}

    assert compare_multi_agent_replay([{"seq": 1}], [{"seq": 1}]).matched is True
    diff = compare_multi_agent_replay([{"seq": 1}], [{"seq": 2}])
    assert diff.matched is False and diff.differences
