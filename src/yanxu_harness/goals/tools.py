"""Reference goal tools: create, read and update one session's objective.

The tools are deliberately thin. They read identity from ``RunContext`` — never
from arguments — and call :class:`~yanxu_harness.goals.service.GoalService`.
Every write still goes through ``ToolGateway``: validation, policy, approval,
intent and receipt are the gateway's, and a refusal is returned as an explicit
``FAILED`` result rather than raised.

That last point is important. The gateway classifies an unexpected exception as
``UNKNOWN`` (it cannot prove whether an effect happened), and ``UNKNOWN`` stops
the run for manual reconciliation. A stale goal version is not an unknown
external effect, so the handler answers it as a failed call the model can retry.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..errors import ContractError
from ..tools.definition import ExecutionMode, ToolDefinition, ToolEffect
from ..tools.execution import EffectState, ToolExecutionResult
from ..tools.outcomes import ToolArgsInvalid
from .service import GoalService
from .types import (
    GOAL_MAX_OBJECTIVE_BYTES,
    GOAL_MAX_REASON_BYTES,
    GOAL_MAX_ROUNDS,
    GOAL_MAX_SUMMARY_BYTES,
    GoalRecord,
    GoalRefused,
)

__all__ = [
    "GOAL_CREATE_TOOL",
    "GOAL_GET_TOOL",
    "GOAL_TOOL_NAMES",
    "GOAL_UPDATE_TOOL",
    "goal_definitions",
]

GOAL_CREATE_TOOL = "create_goal"
GOAL_GET_TOOL = "get_goal"
GOAL_UPDATE_TOOL = "update_goal"
GOAL_TOOL_NAMES = frozenset({GOAL_CREATE_TOOL, GOAL_GET_TOOL, GOAL_UPDATE_TOOL})

_ACTIONS = ("edit", "pause", "resume", "complete", "blocked")

_CREATE_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "properties": {
        "objective": {"type": "string", "description": "The concrete objective to pursue."},
        "max_rounds": {
            "type": "integer",
            "minimum": 1,
            "maximum": GOAL_MAX_ROUNDS,
            "description": "Optional automatic continuation bound.",
        },
    },
    "required": ["objective"],
    "additionalProperties": False,
}

_GET_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "properties": {},
    "additionalProperties": False,
}

_UPDATE_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": list(_ACTIONS)},
        "objective": {"type": "string"},
        "summary": {"type": "string"},
        "blocked_reason": {"type": "string"},
        "expected_version": {"type": "integer", "minimum": 1},
    },
    "required": ["action"],
    "additionalProperties": False,
}


def _mapping(arguments: Any) -> Mapping[str, Any]:
    if not isinstance(arguments, Mapping):
        raise ToolArgsInvalid("goal tool arguments must be an object")
    return arguments


def _no_args(arguments: Mapping[str, Any]) -> dict[str, Any]:
    data = _mapping(arguments)
    if data:
        raise ToolArgsInvalid(f"get_goal accepts no arguments; got {sorted(data)}")
    return {}


def _objective(value: Any, name: str = "objective", *, required: bool = True) -> str | None:
    if value is None:
        if required:
            raise ToolArgsInvalid(f"{name} is required")
        return None
    if not isinstance(value, str) or not value.strip():
        raise ToolArgsInvalid(f"{name} must be a non-empty string")
    if len(value.strip().encode("utf-8")) > GOAL_MAX_OBJECTIVE_BYTES:
        raise ToolArgsInvalid(f"{name} exceeds {GOAL_MAX_OBJECTIVE_BYTES} UTF-8 bytes")
    return value.strip()


def _create_args(arguments: Mapping[str, Any]) -> dict[str, Any]:
    data = _mapping(arguments)
    extra = sorted(set(data) - {"objective", "max_rounds"})
    if extra:
        raise ToolArgsInvalid(f"create_goal does not accept {extra}")
    objective = _objective(data.get("objective"))
    resolved: dict[str, Any] = {"objective": objective}
    if data.get("max_rounds") is not None:
        value = data["max_rounds"]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ToolArgsInvalid("max_rounds must be an integer")
        if not 1 <= value <= GOAL_MAX_ROUNDS:
            raise ToolArgsInvalid(f"max_rounds must be between 1 and {GOAL_MAX_ROUNDS}")
        resolved["max_rounds"] = value
    return resolved


def _update_args(arguments: Mapping[str, Any]) -> dict[str, Any]:
    data = _mapping(arguments)
    extra = sorted(
        set(data) - {"action", "objective", "summary", "blocked_reason", "expected_version"}
    )
    if extra:
        raise ToolArgsInvalid(f"update_goal does not accept {extra}")
    action = data.get("action")
    if action not in _ACTIONS:
        raise ToolArgsInvalid(f"action must be one of {list(_ACTIONS)}, got {action!r}")
    resolved: dict[str, Any] = {"action": action}
    if data.get("objective") is not None:
        resolved["objective"] = _objective(data["objective"], required=False)
    if action == "edit" and not resolved.get("objective"):
        raise ToolArgsInvalid("edit requires objective")
    if data.get("summary") is not None:
        summary = data["summary"]
        if not isinstance(summary, str):
            raise ToolArgsInvalid("summary must be a string")
        if len(summary.strip().encode("utf-8")) > GOAL_MAX_SUMMARY_BYTES:
            raise ToolArgsInvalid(f"summary exceeds {GOAL_MAX_SUMMARY_BYTES} UTF-8 bytes")
        resolved["summary"] = summary.strip()
    if data.get("blocked_reason") is not None:
        reason = data["blocked_reason"]
        if not isinstance(reason, str) or not reason.strip():
            raise ToolArgsInvalid("blocked_reason must be a non-empty string")
        if len(reason.strip().encode("utf-8")) > GOAL_MAX_REASON_BYTES:
            raise ToolArgsInvalid(f"blocked_reason exceeds {GOAL_MAX_REASON_BYTES} UTF-8 bytes")
        resolved["blocked_reason"] = reason.strip()
    if data.get("expected_version") is not None:
        version = data["expected_version"]
        if isinstance(version, bool) or not isinstance(version, int) or version <= 0:
            raise ToolArgsInvalid("expected_version must be a positive integer")
        resolved["expected_version"] = version
    if action == "blocked" and not resolved.get("blocked_reason"):
        raise ToolArgsInvalid("blocked requires blocked_reason")
    return resolved


def _request_id(context: Any, action: str) -> str:
    identity = context.identity
    call_id = getattr(context, "tool_call_id", None) or identity.operation_id or ""
    if not call_id:
        raise ToolArgsInvalid(
            "the goal tool requires a tool-call id; the gateway did not provide one"
        )
    return f"goal-tool:{identity.run_id}:{call_id}:{action}"


def _failed(exc: GoalRefused) -> ToolExecutionResult:
    return ToolExecutionResult(
        state=EffectState.FAILED,
        detail=str(exc),
        details={"reason_code": exc.reason_code},
    )


def _success(text: str, details: Mapping[str, Any]) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "details": dict(details)}


def _goal_text(record: GoalRecord) -> str:
    lines = [
        f"Goal {record.goal_id}: {record.status.value} "
        f"(rounds {record.rounds_started}/{record.max_rounds})",
        f"Objective: {record.objective}",
    ]
    if record.blocked_reason:
        lines.append(f"Blocked: {record.blocked_reason}")
    if record.summary:
        lines.append(f"Summary: {record.summary}")
    if record.open_run_id:
        lines.append(f"Open run: {record.open_run_id}")
    return "\n".join(lines)


def _goal_details(record: GoalRecord) -> dict[str, Any]:
    return {
        "goal_id": record.goal_id,
        "status": record.status.value,
        "control_version": record.control_version,
        "rounds_started": record.rounds_started,
        "max_rounds": record.max_rounds,
        "open_run_id": record.open_run_id,
        "last_run_id": record.last_run_id,
        "blocked_reason": record.blocked_reason,
        "summary": record.summary,
    }


def _create_handler(service: GoalService):
    async def handler(context: Any, arguments: Mapping[str, Any]) -> Any:
        identity = context.identity
        try:
            record = await service.create_goal(
                namespace=identity.namespace,
                session_id=identity.session_id,
                objective=arguments["objective"],
                principal=context.principal.subject,
                request_id=_request_id(context, "create"),
                max_rounds=arguments.get("max_rounds"),
                origin="model",
            )
        except GoalRefused as exc:
            return _failed(exc)
        return _success(_goal_text(record), _goal_details(record))

    return handler


def _get_handler(service: GoalService):
    async def handler(context: Any, _arguments: Mapping[str, Any]) -> Any:
        identity = context.identity
        snapshot = await service.read_goal(identity.namespace, identity.session_id)
        if snapshot is None:
            return _success("No active goal for this session.", {"goal": None})
        return _success(_goal_text(snapshot.goal), _goal_details(snapshot.goal))

    return handler


def _update_handler(service: GoalService):
    async def handler(context: Any, arguments: Mapping[str, Any]) -> Any:
        identity = context.identity
        record = await service.read_live_goal(identity.namespace, identity.session_id)
        if record is None:
            action = arguments["action"]
            if action == "resume":
                return ToolExecutionResult(
                    state=EffectState.FAILED,
                    detail=(
                        "no live goal to resume; a blocked goal may only be resumed by a "
                        "trusted host action"
                    ),
                    details={"reason_code": "model_cannot_resume_blocked"},
                )
            return ToolExecutionResult(
                state=EffectState.FAILED,
                detail="no active goal exists for this session",
                details={"reason_code": "goal_not_found"},
            )
        expected = arguments.get("expected_version")
        if expected is not None and expected != record.control_version:
            return ToolExecutionResult(
                state=EffectState.FAILED,
                detail=(
                    f"goal {record.goal_id} is at version {record.control_version}, "
                    f"not {expected}; read it again"
                ),
                details={"reason_code": "version_conflict"},
            )
        try:
            updated = await service.update_goal(
                identity.namespace,
                identity.session_id,
                goal_id=record.goal_id,
                action=arguments["action"],
                expected_version=record.control_version,
                principal=context.principal.subject,
                request_id=_request_id(context, "update"),
                objective=arguments.get("objective"),
                summary=arguments.get("summary"),
                blocked_reason=arguments.get("blocked_reason"),
                origin="model",
            )
        except GoalRefused as exc:
            return _failed(exc)
        return _success(_goal_text(updated), _goal_details(updated))

    return handler


def _create_preview(context: Any, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
    return {
        "action": "create",
        "objective": arguments.get("objective", ""),
        "max_rounds": arguments.get("max_rounds"),
        "session_id": context.identity.session_id,
    }


def _update_preview(_context: Any, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
    return {
        "action": arguments.get("action", ""),
        "expected_version": arguments.get("expected_version"),
        "objective": arguments.get("objective"),
        "summary": arguments.get("summary"),
        "blocked_reason": arguments.get("blocked_reason"),
    }


def goal_definitions(service: GoalService) -> tuple[ToolDefinition, ...]:
    """Return the three reference goal tools bound to ``service``."""
    if service is None:
        raise ContractError("goal_definitions requires a GoalService")
    return (
        ToolDefinition(
            GOAL_CREATE_TOOL,
            (
                "Create one persistent objective for this session and keep working toward it "
                "across bounded rounds. Refused when the session already has a live goal."
            ),
            effects=frozenset({ToolEffect.WRITE}),
            args_validator=_create_args,
            handler=_create_handler(service),
            preview=_create_preview,
            execution_mode=ExecutionMode.SEQUENTIAL,
            args_schema=_CREATE_SCHEMA,
            capability="goals",
        ),
        ToolDefinition(
            GOAL_GET_TOOL,
            "Read the session's current live goal, its status and its round progress.",
            effects=frozenset({ToolEffect.READ}),
            args_validator=_no_args,
            handler=_get_handler(service),
            execution_mode=ExecutionMode.PARALLEL,
            args_schema=_GET_SCHEMA,
            capability="goals",
        ),
        ToolDefinition(
            GOAL_UPDATE_TOOL,
            (
                "Edit, pause, resume, complete or block the session's active goal. "
                "Resuming a blocked goal is a host decision and is refused here."
            ),
            effects=frozenset({ToolEffect.WRITE}),
            args_validator=_update_args,
            handler=_update_handler(service),
            preview=_update_preview,
            execution_mode=ExecutionMode.SEQUENTIAL,
            args_schema=_UPDATE_SCHEMA,
            capability="goals",
        ),
    )
