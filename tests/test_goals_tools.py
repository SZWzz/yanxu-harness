"""Reference goal tools and the goal-control policy (G4)."""

from __future__ import annotations

import pytest

from yanxu_harness.goals import (
    GoalControlPolicy,
    GoalRefused,
    GoalService,
    GoalStatus,
    MemoryGoalStore,
    goal_definitions,
)
from yanxu_harness.runtime import Cancellation, Principal, RunContext, RunIdentity
from yanxu_harness.tools import (
    ConservativePolicy,
    InMemoryApprovalStore,
    InvocationStatus,
    PolicyKind,
    ToolDefinition,
    ToolEffect,
    ToolGateway,
    ToolInvocation,
    ToolRegistry,
)
from yanxu_harness.tools.execution import ToolExecutionResult
from yanxu_harness.tools.outcomes import ToolArgsInvalid
from yanxu_harness.testing import RecordingExecutionBackend


def service() -> GoalService:
    return GoalService(MemoryGoalStore(), clock=lambda: 100.0)


def context(call_id: str = "call-1", *, session_id: str = "session-1") -> RunContext:
    return RunContext(
        identity=RunIdentity(
            namespace="project-a",
            session_id=session_id,
            run_id="run-1",
            attempt_id="attempt-1",
        ),
        principal=Principal("author"),
        cancellation=Cancellation(),
    ).for_tool_call(call_id)


def definitions(svc: GoalService) -> dict[str, ToolDefinition]:
    return {definition.name: definition for definition in goal_definitions(svc)}


async def test_definitions_declare_effects_previews_and_serial_writes() -> None:
    tools = definitions(service())
    assert set(tools) == {"create_goal", "get_goal", "update_goal"}
    assert tools["create_goal"].writes
    assert tools["update_goal"].writes
    assert not tools["get_goal"].writes
    assert tools["create_goal"].preview is not None
    assert tools["update_goal"].preview is not None
    assert tools["get_goal"].runs_in_parallel
    assert not tools["create_goal"].runs_in_parallel
    assert not tools["update_goal"].runs_in_parallel


async def test_validators_refuse_unknown_keys_and_forged_identity() -> None:
    tools = definitions(service())
    create = tools["create_goal"]
    with pytest.raises(ToolArgsInvalid):
        create.validate({"objective": "x", "session_id": "another-session"})
    with pytest.raises(ToolArgsInvalid):
        create.validate({"objective": "   "})
    with pytest.raises(ToolArgsInvalid):
        create.validate({"objective": "x", "max_rounds": 0})
    with pytest.raises(ToolArgsInvalid):
        tools["get_goal"].validate({"anything": 1})
    with pytest.raises(ToolArgsInvalid):
        tools["update_goal"].validate({"action": "invented"})
    with pytest.raises(ToolArgsInvalid):
        tools["update_goal"].validate({"action": "blocked"})


async def test_create_then_get_then_complete_through_the_handlers() -> None:
    svc = service()
    tools = definitions(svc)

    created = await tools["create_goal"].call(
        context("call-create"), tools["create_goal"].validate({"objective": "ship the report"})
    )
    assert isinstance(created, dict)
    assert "ship the report" in created["content"][0]["text"]
    goal_id = created["details"]["goal_id"]
    assert goal_id

    read = await tools["get_goal"].call(context("call-get"), {})
    assert read["details"]["goal_id"] == goal_id
    assert read["details"]["status"] == "active"

    # The tool omits expected_version: the handler reads the current revision.
    completed = await tools["update_goal"].call(
        context("call-complete"),
        tools["update_goal"].validate({"action": "complete", "summary": "done"}),
    )
    assert isinstance(completed, dict)
    assert completed["details"]["status"] == "completed"
    assert await svc.read_live_goal("project-a", "session-1") is None


async def test_create_refuses_a_second_live_goal() -> None:
    svc = service()
    tools = definitions(svc)
    await tools["create_goal"].call(
        context("call-create"), tools["create_goal"].validate({"objective": "one"})
    )
    second = await tools["create_goal"].call(
        context("call-create-2"), tools["create_goal"].validate({"objective": "two"})
    )
    assert isinstance(second, ToolExecutionResult)
    assert second.state.value == "failed"
    assert second.details["reason_code"] == "goal_conflict"


async def test_model_cannot_resume_blocked() -> None:
    svc = service()
    record = await svc.create_goal(
        namespace="project-a",
        session_id="session-1",
        objective="ship",
        principal="author",
        request_id="req-create",
        goal_id="goal-1",
    )
    blocked = await svc.update_goal(
        "project-a",
        "session-1",
        goal_id=record.goal_id,
        action="blocked",
        blocked_reason="needs a decision",
        expected_version=record.control_version,
        principal="author",
        request_id="req-block",
        origin="model",
    )
    tools = definitions(svc)
    refused = await tools["update_goal"].call(
        context("call-resume"), tools["update_goal"].validate({"action": "resume"})
    )
    assert isinstance(refused, ToolExecutionResult)
    assert refused.details["reason_code"] == "model_cannot_resume_blocked"
    assert (await svc.read_live_goal("project-a", "session-1")) is None
    # A host can still resume the same blocked goal.
    resumed = await svc.update_goal(
        "project-a",
        "session-1",
        goal_id=blocked.goal_id,
        action="resume",
        expected_version=blocked.control_version,
        principal="author",
        request_id="req-resume",
        origin="host",
    )
    assert resumed.status is GoalStatus.ACTIVE


async def test_gateway_executes_a_goal_write_and_records_a_receipt() -> None:
    svc = service()
    gateway = ToolGateway(
        registry=ToolRegistry(goal_definitions(svc)),
        policy=GoalControlPolicy(ConservativePolicy()),
        approvals=InMemoryApprovalStore(),
        backend=RecordingExecutionBackend(),
    )
    invocation = ToolInvocation(
        call_id="call-create",
        namespace="project-a",
        tool_name="create_goal",
        arguments={"objective": "ship through the gateway"},
        session_id="session-1",
        run_id="run-1",
        operation_id="op-create",
    )
    result = await gateway.invoke(invocation, context("call-create"))
    assert result.status is InvocationStatus.EXECUTED
    assert result.receipt is not None
    assert result.receipt.result is not None
    assert "ship through the gateway" in result.receipt.result["content"][0]["text"]
    assert await svc.read_live_goal("project-a", "session-1") is not None


async def test_goal_control_policy_only_relaxes_goal_tools() -> None:
    svc = service()
    goal_write = definitions(svc)["create_goal"]
    other_write = ToolDefinition(
        "other.write",
        "a non-goal write",
        effects=frozenset({ToolEffect.WRITE}),
        args_validator=lambda arguments: dict(arguments),
        handler=lambda _context, _arguments: {},
        preview=lambda _context, _arguments: {},
    )
    policy = GoalControlPolicy(ConservativePolicy())
    assert policy.decide(definition=goal_write, context=None, exposed=True).kind is PolicyKind.ALLOW
    delegated = policy.decide(definition=other_write, context=None, exposed=True)
    assert delegated.kind is PolicyKind.REQUIRE_APPROVAL
    denied = policy.decide(definition=goal_write, context=None, exposed=False)
    assert denied.kind is PolicyKind.DENY
    strict = GoalControlPolicy(ConservativePolicy(), allow_writes=False)
    assert (
        strict.decide(definition=goal_write, context=None, exposed=True).kind
        is PolicyKind.REQUIRE_APPROVAL
    )
