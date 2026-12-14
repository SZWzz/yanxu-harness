#!/usr/bin/env python3
"""Run a two-round goal through the real harness, gateway and SQLite store.

    python examples/21_goal_rounds.py

The model is scripted. The harness, the single Runner, the tool gateway, its
receipts, the goal store and the round accounting are the real implementations.
Round 1 answers without finishing the goal; round 2 calls ``update_goal`` and
ends it. No API key and no network are involved.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from yanxu_harness.core.types import (  # noqa: E402
    AssistantMessage,
    StopReason,
    TextContent,
    ToolCall,
)
from yanxu_harness.goals import (  # noqa: E402
    GoalControlPolicy,
    GoalDriver,
    GoalService,
    GoalStop,
    HarnessRoundLauncher,
    SqliteGoalStore,
    goal_definitions,
)
from yanxu_harness.runtime import (  # noqa: E402
    DefaultHarness,
    Principal,
    RunContext,
    RunIdentity,
)
from yanxu_harness.storage import InMemoryPersistence  # noqa: E402
from yanxu_harness.testing import RecordingExecutionBackend  # noqa: E402
from yanxu_harness.tools import (  # noqa: E402
    ConservativePolicy,
    GatewayBindings,
    InMemoryApprovalStore,
    ToolGateway,
    ToolRegistry,
    core_tool,
)


class Script:
    """One assistant message per model request."""

    def __init__(self, *messages: AssistantMessage) -> None:
        self.messages = list(messages)
        self.calls = 0

    async def __call__(self, model: Any, context: Any, options: Any = None):
        self.calls += 1
        self._final = self.messages[min(self.calls - 1, len(self.messages) - 1)]
        return self

    def __aiter__(self):
        return self

    async def __anext__(self) -> Mapping[str, Any]:
        raise StopAsyncIteration

    async def result(self) -> AssistantMessage:
        return self._final


def _default_context() -> RunContext:
    return RunContext(
        identity=RunIdentity(
            namespace="example-project",
            session_id="goal-session",
            run_id="example-run",
            attempt_id="example-attempt",
        ),
        principal=Principal("example-author"),
    )


async def main() -> int:
    with tempfile.TemporaryDirectory(prefix="yanxu-goal-example-") as directory:
        store = SqliteGoalStore(Path(directory) / "goals.sqlite3")
        try:
            service = GoalService(store)
            script = Script(
                AssistantMessage(
                    content=[TextContent(text="Round one: drafting the report.")],
                    stop_reason=StopReason.STOP,
                ),
                AssistantMessage(
                    content=[
                        ToolCall(
                            id="call-complete",
                            name="update_goal",
                            arguments={"action": "complete", "summary": "report shipped"},
                        )
                    ],
                    stop_reason=StopReason.TOOL_USE,
                ),
                AssistantMessage(
                    content=[TextContent(text="The goal is complete.")],
                    stop_reason=StopReason.STOP,
                ),
            )
            gateway = ToolGateway(
                registry=ToolRegistry(goal_definitions(service)),
                policy=GoalControlPolicy(ConservativePolicy()),
                approvals=InMemoryApprovalStore(),
                backend=RecordingExecutionBackend(),
            )
            bindings = GatewayBindings(gateway=gateway, context=_default_context)
            tools = [core_tool(definition, bindings) for definition in goal_definitions(service)]
            harness = DefaultHarness(
                stream_fn=script,
                tools=tools,
                persistence=InMemoryPersistence(),
            )
            launcher = HarnessRoundLauncher(harness, principal=Principal("example-author"))
            driver = GoalDriver(service, launcher)

            goal = await service.create_goal(
                namespace="example-project",
                session_id="goal-session",
                objective="write and ship the quarterly report",
                principal="example-author",
                request_id="example-create",
                goal_id="example-goal",
                max_rounds=4,
            )
            print(json.dumps({"stage": "created", "goal_id": goal.goal_id, "status": goal.status.value}))

            report = await driver.drive(
                namespace="example-project",
                session_id="goal-session",
                principal="example-author",
            )
            print(
                json.dumps(
                    {
                        "stage": "driven",
                        "stop": report.stop.value,
                        "status": report.goal.status.value if report.goal else None,
                        "rounds_started": report.goal.rounds_started if report.goal else 0,
                        "model_calls": script.calls,
                        "rounds": [row.status.value for row in report.rounds],
                    }
                )
            )
            if report.stop is not GoalStop.GOAL_COMPLETED:
                return 1
            if report.goal is None or report.goal.rounds_started != 2:
                return 1
            if script.calls != 3:
                return 1
            print("OK: two bounded rounds completed one goal through the real gateway")
            return 0
        finally:
            store.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
