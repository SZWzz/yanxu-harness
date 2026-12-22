"""The effect boundary facade: one call through ledger, approval and receipt, no run.

The assertions are about what the facade adds on top of :class:`ToolGateway` and what
it refuses to guess:

* the first call executes, a second with the same ``operation_id`` replays the receipt
  and never re-runs the handler;
* the tool ``call_id`` is the ``operation_id``, because approvals are keyed by
  namespace + call id + tool name (no run, no attempt);
* an owner with an unsettled operation is refused *before* anything is dispatched, and
  a different owner is unaffected;
* the reference ledger's ``unsettled(run_id=...)`` read is what the barrier uses, so a
  ledger without it is refused at the first invoke rather than silently unguarded.
"""

from __future__ import annotations

import asyncio

import pytest

from yanxu_harness import ApprovalStatus, EffectBoundary, Store, tool
from yanxu_harness.effect_boundary import OwnerBarrierBlocked
from yanxu_harness.errors import ContractError
from yanxu_harness.tools import (
    AdmissionDecision,
    ConservativePolicy,
    InvocationStatus,
    ToolIntent,
)
from yanxu_harness.tools.gateway import _args_fingerprint_payload
from yanxu_harness.versioning import fingerprint


def run(coro):
    return asyncio.run(coro)


def _read_tool(calls: list[str]):
    @tool(description="look something up")
    def lookup(context, arguments):
        calls.append(str(arguments["query"]))
        return {"content": [{"type": "text", "text": "ok"}]}

    return lookup


def _admit_open(store: Store, definition, *, namespace: str, owner: str, operation_id: str, arguments) -> None:
    """Record an intent with no receipt: the crash window the ledger is built for."""

    validated = definition.validate(arguments)
    args_hash = fingerprint(_args_fingerprint_payload(definition, validated))
    intent = ToolIntent(
        operation_id=operation_id,
        namespace=namespace,
        tool_name=definition.name,
        tool_version=definition.version,
        args_hash=args_hash,
        session_id="effect-boundary",
        run_id=owner,
        call_id=operation_id,
        model_action_id="effect-boundary",
        raw_arguments=dict(arguments),
    )
    admitted = run(store.operations.admit(intent))
    assert admitted.decision is AdmissionDecision.ADMITTED


def test_the_first_call_executes_and_the_second_replays_the_same_receipt(tmp_path) -> None:
    calls: list[str] = []
    definition = _read_tool(calls)
    store = Store.sqlite(tmp_path / "state")
    try:
        boundary = EffectBoundary(
            [definition], namespace="tenant-a", store=store, policy=ConservativePolicy(auto_write=True)
        )
        first = run(boundary.invoke("lookup", {"query": "q1"}, operation_id="op-1", owner="job-1"))
        assert first.status is InvocationStatus.EXECUTED
        second = run(boundary.invoke("lookup", {"query": "q1"}, operation_id="op-1", owner="job-1"))
        assert second.status is InvocationStatus.REPLAYED
        assert calls == ["q1"], "the handler ran once for the logical call"
    finally:
        store.close()


def test_a_write_waits_for_an_approval_keyed_by_the_operation_id(tmp_path) -> None:
    calls: list[str] = []

    @tool(writes=True, preview=lambda context, arguments: {"text": arguments["text"]})
    def append_note(context, arguments):
        """append text to a note"""

        calls.append(str(arguments["text"]))
        return {"content": [{"type": "text", "text": "wrote"}]}

    store = Store.sqlite(tmp_path / "state")
    try:
        boundary = EffectBoundary([append_note], namespace="tenant-a", store=store)
        pending = run(
            boundary.invoke("append_note", {"text": "hello"}, operation_id="op-w-1", owner="job-w")
        )
        assert pending.status is InvocationStatus.AWAITING_APPROVAL
        assert pending.approval is not None
        # The approval key is namespace + call_id + tool_name; call_id is the operation id.
        assert pending.approval.binding.call_id == "op-w-1"
        assert pending.approval.status is ApprovalStatus.PENDING

        decided = run(boundary.approve(pending, decided_by="test-operator"))
        assert decided.status is ApprovalStatus.APPROVED

        done = run(
            boundary.invoke("append_note", {"text": "hello"}, operation_id="op-w-1", owner="job-w")
        )
        assert done.status is InvocationStatus.EXECUTED
        assert calls == ["hello"]

        with pytest.raises(ContractError):  # a settled call has no waiting approval to decide
            run(boundary.approve(done))
    finally:
        store.close()


def test_an_owner_with_an_unsettled_operation_blocks_other_dispatches(tmp_path) -> None:
    calls: list[str] = []
    definition = _read_tool(calls)
    store = Store.sqlite(tmp_path / "state")
    try:
        boundary = EffectBoundary(
            [definition], namespace="tenant-a", store=store, policy=ConservativePolicy(auto_write=True)
        )
        _admit_open(
            store,
            definition,
            namespace="tenant-a",
            owner="job-blocked",
            operation_id="op-open",
            arguments={"query": "q-open"},
        )

        with pytest.raises(OwnerBarrierBlocked) as excinfo:
            run(boundary.invoke("lookup", {"query": "q-next"}, operation_id="op-next", owner="job-blocked"))
        assert excinfo.value.blocking == ("op-open",)
        assert excinfo.value.code == "owner_barrier_blocked"
        assert calls == [], "the barrier refuses before anything is dispatched"

        # A different owner is not blocked by someone else's open operation.
        allowed = run(
            boundary.invoke("lookup", {"query": "q-other"}, operation_id="op-other", owner="job-other")
        )
        assert allowed.status is InvocationStatus.EXECUTED
        assert calls == ["q-other"]

        # Re-invoking the *same* operation id is not blocked by its own open intent;
        # the ledger reports it as unproven and the handler still does not run again.
        retry = run(
            boundary.invoke(
                "lookup", {"query": "q-open"}, operation_id="op-open", owner="job-blocked"
            )
        )
        assert retry.status is InvocationStatus.UNKNOWN
        assert calls == ["q-other"], "an open intent is never re-executed"
    finally:
        store.close()


def test_a_ledger_without_the_read_capability_is_refused(tmp_path) -> None:
    class BareLedger:
        ownership = "harness"
        durable = True

        async def admit(self, intent):  # pragma: no cover - never reached
            raise AssertionError("the barrier must run before an admission")

        async def settle(self, receipt):  # pragma: no cover - never reached
            raise AssertionError("nothing may settle")

    calls: list[str] = []
    definition = _read_tool(calls)
    store = Store.sqlite(tmp_path / "state")
    try:
        boundary = EffectBoundary(
            [definition],
            namespace="tenant-a",
            backend=BareLedger(),
            approvals=store.approvals,
            policy=ConservativePolicy(auto_write=True),
        )
        with pytest.raises(ContractError) as excinfo:
            run(boundary.invoke("lookup", {"query": "q"}, operation_id="op-1", owner="job-1"))
        assert "unsettled" in str(excinfo.value)
        assert calls == []
    finally:
        store.close()


def test_invoke_requires_the_caller_supplied_identity(tmp_path) -> None:
    calls: list[str] = []
    definition = _read_tool(calls)
    store = Store.sqlite(tmp_path / "state")
    try:
        boundary = EffectBoundary(
            [definition], namespace="tenant-a", store=store, policy=ConservativePolicy(auto_write=True)
        )
        with pytest.raises(ContractError):
            run(boundary.invoke("lookup", {"query": "q"}, operation_id="", owner="job-1"))
        with pytest.raises(ContractError):
            run(boundary.invoke("lookup", {"query": "q"}, operation_id="op-1", owner=""))
        assert calls == []
    finally:
        store.close()
