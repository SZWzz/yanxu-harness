"""Unit tests for groups types, ActorProfile, TurnCircuitBreaker, and four pure topologies."""

from __future__ import annotations

import pytest

from yanxu_harness.errors import ContractError, VersionRefused
from yanxu_harness.groups import (
    GROUP_SCHEMA_VERSION,
    ActorProfile,
    FanoutGatherTopology,
    HandoffTopology,
    RoundRobinTopology,
    RouterTopology,
    RoutingDecision,
    TurnCircuitBreaker,
    TurnOutcome,
    TurnStatus,
)
from yanxu_harness.tasks import ActorSpec


def _actors(*ids: str) -> tuple[ActorSpec, ...]:
    return tuple(
        ActorSpec(group_id="g1", actor_id=aid, role="member", namespace="ns") for aid in ids
    )


def test_actor_profile_rejects_secrets_and_intersects_tools() -> None:
    profile = ActorProfile(
        profile_id="reviewer",
        provider_route="default",
        model="logical-small",
        allowed_tools=frozenset({"read_file", "write_file"}),
        approval_mode="require_approval",
        max_output_tokens_per_turn=512,
    )
    assert ActorProfile.from_record(profile.to_record()) == profile
    # Never widens deployment tools
    assert profile.intersect_tools(["read_file", "search"]) == frozenset({"read_file"})

    with pytest.raises(ContractError):
        ActorProfile(profile_id="bad", provider_route="sk-live-123")
    with pytest.raises(ContractError):
        ActorProfile(profile_id="bad", model="Bearer abc")
    with pytest.raises(VersionRefused):
        ActorProfile.from_record({**profile.to_record(), "schema_version": GROUP_SCHEMA_VERSION + 1})


def test_turn_circuit_breaker_detects_limits_and_ping_pong() -> None:
    b = TurnCircuitBreaker(max_total_turns=3, max_consecutive_same_actor=2, max_ping_pong_cycles=2)
    b = b.record(("a",))
    b = b.record(("a",))
    assert not b.tripped
    b = b.record(("a",))
    assert b.tripped and "consecutive_same_actor" in b.tripped_reason

    pp = TurnCircuitBreaker(max_total_turns=20, max_ping_pong_cycles=2)
    for aid in ("a", "b", "a", "b"):
        pp = pp.record((aid,))
    assert pp.tripped and pp.tripped_reason == "ping_pong:a<->b"

    per_actor = TurnCircuitBreaker(max_total_turns=10, max_turns_per_actor=1)
    per_actor = per_actor.record(("a",)).record(("b",)).record(("a",))
    assert per_actor.tripped and per_actor.tripped_reason == "actor_turn_limit:a"


def test_round_robin_skips_paused_and_converges() -> None:
    actors = _actors("a", "b", "c")
    topo = RoundRobinTopology(max_rounds=2)
    state = topo.initial_state(actors)

    s1 = topo.advance(state, actors=actors)
    assert s1.status == "active" and s1.next_actor_ids == ("a",)
    # Pause b -> skips to c
    s2 = topo.advance(s1.next_state, actors=actors, paused_actors=frozenset({"b"}))
    assert s2.status == "active" and s2.next_actor_ids == ("c",)
    # All paused -> halted
    halted = topo.advance(s2.next_state, actors=actors, paused_actors=frozenset({"a", "b", "c"}))
    assert halted.status == "halted" and halted.reason == "all_actors_paused"
    # Continue to round 1 then converge
    s3 = topo.advance(s2.next_state, actors=actors)
    s4 = topo.advance(s3.next_state, actors=actors)
    s5 = topo.advance(s4.next_state, actors=actors)
    done = topo.advance(s5.next_state, actors=actors)
    assert done.status == "converged"


def test_router_topology_validates_decisions_and_caps_streaks() -> None:
    actors = _actors("lead", "a", "b")
    topo = RouterTopology(max_consecutive_same_actor=2)
    state = topo.initial_state(actors)

    with pytest.raises(ContractError):
        topo.advance(state, actors=actors)
    with pytest.raises(ContractError):
        topo.advance(state, actors=actors, routing=RoutingDecision(next_actors=("unknown",)))
    with pytest.raises(ContractError):
        topo.advance(
            state,
            actors=actors,
            paused_actors=frozenset({"a"}),
            routing=RoutingDecision(next_actors=("a",)),
        )

    s1 = topo.advance(state, actors=actors, routing=RoutingDecision(next_actors=("a",)))
    s2 = topo.advance(s1.next_state, actors=actors, routing=RoutingDecision(next_actors=("a",)))
    s3 = topo.advance(s2.next_state, actors=actors, routing=RoutingDecision(next_actors=("a",)))
    assert s3.status == "halted" and "max_consecutive_same_actor" in s3.reason

    conv = topo.advance(s1.next_state, actors=actors, routing=RoutingDecision(converge=True, reason="done"))
    assert conv.status == "converged"


def test_fanout_gather_ignores_stale_rounds_and_supports_multiple_rounds() -> None:
    actors = _actors("lead", "p1", "p2")
    topo = FanoutGatherTopology(participants=("p1", "p2"), gather_actor_id="lead", max_rounds=2)
    state = topo.initial_state(actors)

    fan0 = topo.advance(state, actors=actors)
    assert fan0.status == "waiting_barrier" and set(fan0.next_actor_ids) == {"p1", "p2"}

    # Stale outcome from wrong round is ignored
    still = topo.advance(
        fan0.next_state,
        actors=actors,
        outcomes=(TurnOutcome(actor_id="p1", round_index=99), TurnOutcome(actor_id="p1", round_index=0)),
    )
    assert still.status == "waiting_barrier" and still.barrier_actors == ("p2",)

    gather0 = topo.advance(
        still.next_state,
        actors=actors,
        outcomes=(TurnOutcome(actor_id="p2", round_index=0),),
    )
    assert gather0.status == "active" and gather0.next_actor_ids == ("lead",)

    # Round 1 fanout starts, then gather converges at max_rounds=2
    fan1 = topo.advance(gather0.next_state, actors=actors)
    assert fan1.status == "waiting_barrier" and fan1.next_state["round_index"] == 1
    gather1 = topo.advance(
        fan1.next_state,
        actors=actors,
        outcomes=(
            TurnOutcome(actor_id="p1", round_index=1),
            TurnOutcome(actor_id="p2", round_index=1),
        ),
    )
    assert gather1.status == "active" and gather1.next_actor_ids == ("lead",)
    done = topo.advance(gather1.next_state, actors=actors)
    assert done.status == "converged"


def test_handoff_topology_transfers_and_bounds_handoffs() -> None:
    actors = _actors("a", "b")
    topo = HandoffTopology(entry_actor_id="a", max_handoffs=1)
    state = topo.initial_state(actors)

    s0 = topo.advance(state, actors=actors)
    assert s0.next_actor_ids == ("a",)

    s1 = topo.advance(
        s0.next_state,
        actors=actors,
        outcomes=(TurnOutcome(actor_id="a", handoff_to="b", context_digest="sha256:abc"),),
    )
    assert s1.status == "active" and s1.handoff is not None
    assert s1.handoff.to_actor_id == "b" and s1.handoff.context_digest == "sha256:abc"

    # Second handoff exceeds max_handoffs=1
    s2 = topo.advance(
        s1.next_state,
        actors=actors,
        outcomes=(TurnOutcome(actor_id="b", handoff_to="a"),),
    )
    assert s2.status == "halted" and s2.reason == "max_handoffs_exceeded"

    # Completing without handoff converges cleanly
    done = topo.advance(s1.next_state, actors=actors, outcomes=(TurnOutcome(actor_id="b"),))
    assert done.status == "converged"
