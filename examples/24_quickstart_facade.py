#!/usr/bin/env python3
"""Quickstart: the twelve-name top-level facade and the no-run effect boundary.

    python examples/24_quickstart_facade.py

Everything the host wires here comes from ``import yanxu_harness`` — the
twelve facade names (plus ``__version__``): ``Harness``, ``RunRequest``,
``RunContext``, ``Principal``, ``tool``, ``ToolDefinition``,
``EffectBoundary``, ``ApprovalStatus``, ``Store``, ``provider``,
``RunOutcome``, ``HarnessError``. The module-level typed API
(``yanxu_harness.runtime``, ``yanxu_harness.tools``, ``yanxu_harness.storage``
and the rest of the tree) is untouched: it is the advanced surface, not a
second facade.

What is real and what is simulated:

* **Real**: the harness, the single Runner, the tool gateway (policy,
  approval binding, intent, receipt), the three SQLite ledgers, the effect
  boundary and its owner barrier.
* **Simulated, and clearly labelled**: the model. ``Script`` is a
  deterministic ``stream_fn`` double (the same shape ``examples/21_goal_rounds.py``
  uses): it answers from a fixed script, not from a provider. No API key and
  no network are involved; see ``yanxu_harness.provider`` for the real-model
  variant.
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
import yanxu_harness  # noqa: E402

NOTES_PATH = "notes.txt"


class Script:
    """One assistant message per model request (the scripted-model double)."""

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


def _append_note(state: Path):
    """The one tool: append a line to the notes file, with a preview."""

    @yanxu_harness.tool(
        name="notes.append",
        description="append one note to the deployment's notes file",
        writes=True,
        preview=lambda context, arguments: {
            "file": NOTES_PATH,
            "line_to_append": arguments["line"],
        },
    )
    def append_note(context, arguments):
        """append one note"""

        path = state / NOTES_PATH
        with path.open("a", encoding="utf-8") as handle:
            handle.write(arguments["line"] + "\n")
        return {
            "content": [TextContent(text=f"appended line {path.read_text(encoding='utf-8').count(chr(10))} to {NOTES_PATH}")],
            "details": {"file": str(path)},
        }

    return append_note


async def run_path(state: Path) -> None:
    """start -> pause for approval -> approve -> resume, with the facade's Harness."""
    store = yanxu_harness.Store.sqlite(state / "state")
    try:
        script = Script(
            AssistantMessage(
                content=[
                    ToolCall(id="call-1", name="notes.append", arguments={"line": "ship the facade"})
                ],
                stop_reason=StopReason.TOOL_USE,
            ),
            AssistantMessage(
                content=[TextContent(text="Done: the note is in the file.")],
                stop_reason=StopReason.STOP,
            ),
        )
        harness = yanxu_harness.Harness(
            stream_fn=script,
            tools=[_append_note(state)],
            store=store,
            persistence=store.runs,
            system_prompt="Append notes; use the tool; do not describe the write.",
        )

        # The host establishes identity and authority; the model never does.
        context = yanxu_harness.RunContext.server(
            namespace="facade-demo",
            session_id="s1",
            run_id="run-1",
            subject="operator",
            attempt_id="a1",
        )
        started = await harness.start(yanxu_harness.RunRequest(prompt="Add one note"), context)
        print(
            json.dumps(
                {
                    "stage": "start",
                    "status": started.status.value,
                    "turns_used": started.turns_used,
                    "pending": started.pending_interaction,
                    "notes_lines": (state / NOTES_PATH).exists()
                    and (state / NOTES_PATH).read_text(encoding="utf-8").count("\n"),
                },
                default=str,
            )
        )
        assert started.status.value == "suspended", started
        interaction = started.pending_interaction or {}
        assert interaction.get("kind") == "approval", interaction
        assert not (state / NOTES_PATH).exists(), "the pause must not have written anything"

        # The operator's decision is a trusted local entry into the approval ledger.
        await store.approvals.decide(
            interaction["approval_binding_key"],
            yanxu_harness.ApprovalStatus.APPROVED,
            decided_by="operator",
        )
        # A resume runs under the next attempt: a new context, the same run.
        context_a2 = yanxu_harness.RunContext.server(
            namespace="facade-demo",
            session_id="s1",
            run_id=started.run_id,
            subject="operator",
            attempt_id="a2",
        )
        resumed = await harness.resume(started.run_id, {}, context_a2)
        print(
            json.dumps(
                {
                    "stage": "resume",
                    "status": resumed.status.value,
                    "attempt": "a2",
                    "final_text": resumed.final_text,
                    "notes_lines": (state / NOTES_PATH).read_text(encoding="utf-8").count("\n"),
                },
                default=str,
            )
        )
        assert resumed.status.value == "completed", resumed
        lines = (state / NOTES_PATH).read_text(encoding="utf-8").count("\n")
        assert lines == 1, f"the handler must have run exactly once, not {lines} times"
    finally:
        store.close()


async def boundary_path(state: Path) -> None:
    """One tool call outside a run: the ledger, the approval, the owner barrier.

    The facade covers the call itself; the crash-window below uses the module-level
    ledger API (``yanxu_harness.tools``, ``yanxu_harness.versioning``) — the
    advanced surface, labelled as such — to represent what a dead process left
    behind. Reconciliation is the host's decision, and the example makes it one.
    """
    from yanxu_harness.tools import EffectState, ToolIntent, ToolReceipt
    from yanxu_harness.versioning import fingerprint

    state = state / "boundary-state"
    store = yanxu_harness.Store.sqlite(state)
    try:
        boundary = yanxu_harness.EffectBoundary(
            [_append_note(state)],
            namespace="facade-demo",
            store=store,
        )
        owner = "job-42"

        # op-1: invoke, get the approval back, record the decision, invoke again —
        # the decision is a fact; the call still has to be (re)invoked to run.
        waiting = await boundary.invoke(
            "notes.append",
            {"line": "reconcile op-1"},
            operation_id="op-1",
            owner=owner,
        )
        print(
            json.dumps(
                {
                    "stage": "boundary-invoke",
                    "status": waiting.status.value,
                    "operation_id": waiting.operation_id,
                    "waiting_on_approval": waiting.approval is not None,
                }
            )
        )
        assert waiting.status.value == "awaiting_approval", waiting
        assert waiting.receipt is None, "nothing ran before the decision"

        decided = await boundary.approve(waiting)
        print(
            json.dumps(
                {
                    "stage": "boundary-approve",
                    "approval": decided.status.value,
                    "decided_by": decided.decided_by,
                }
            )
        )

        executed = await boundary.invoke(
            "notes.append",
            {"line": "reconcile op-1"},
            operation_id="op-1",
            owner=owner,
        )
        print(
            json.dumps(
                {
                    "stage": "boundary-executed",
                    "status": executed.status.value,
                    "receipt_state": executed.receipt.state.value if executed.receipt else None,
                }
            )
        )
        assert executed.status.value in {"executed", "replayed"}, executed
        assert executed.receipt is not None, "a finished call carries its receipt"

        # The crash window: a previous process admitted op-0 and died mid-handler —
        # the ledger's intent has no receipt, so it proves nothing about the effect.
        await store.operations.admit(
            ToolIntent(
                operation_id="op-0",
                namespace="facade-demo",
                tool_name="notes.append",
                tool_version="1",
                args_hash=fingerprint({"line": "the line op-0 wrote, maybe"}),
                run_id=owner,
            )
        )

        # Owner barrier: while op-0 is unsettled, no other operation of this owner is
        # dispatched. Nothing is written and no intent is recorded for op-3.
        try:
            await boundary.invoke(
                "notes.append",
                {"line": "op-3"},
                operation_id="op-3",
                owner=owner,
            )
            raise AssertionError("the owner barrier must refuse while op-0 is unsettled")
        except yanxu_harness.HarnessError as exc:
            print(json.dumps({"stage": "owner-barrier", "refused": str(exc)}))

        # The host's reconciliation: the business system confirms op-0's effect landed.
        # Evidence is stored with the receipt, so a reader can see why the state moved.
        await store.operations.promote(
            ToolReceipt(
                operation_id="op-0",
                state=EffectState.SUCCEEDED,
                result={"line": "the line op-0 wrote, maybe"},
            ),
            evidence={"source": "business-db", "note": "the external dedup key shows the write"},
        )

        # The barrier is over: the same call now proceeds to its approval.
        cleared = await boundary.invoke(
            "notes.append",
            {"line": "op-3"},
            operation_id="op-3",
            owner=owner,
        )
        print(
            json.dumps(
                {
                    "stage": "barrier-cleared",
                    "status": cleared.status.value,
                    "notes_lines": state.joinpath(NOTES_PATH).read_text(encoding="utf-8").count("\n")
                    if state.joinpath(NOTES_PATH).exists()
                    else 0,
                }
            )
        )
        assert cleared.status.value == "awaiting_approval", cleared
    finally:
        store.close()


async def main() -> int:
    with tempfile.TemporaryDirectory(prefix="yanxu-facade-example-") as directory:
        state = Path(directory)
        await run_path(state)
        await boundary_path(state)
    print()
    print("OK: the facade's run path paused for approval, ran the write exactly once and the")
    print("    model saw the result; the no-run boundary enforced its owner barrier and settled")
    print("    one call with a receipt. (The model is a scripted double, clearly not a real model.)")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
