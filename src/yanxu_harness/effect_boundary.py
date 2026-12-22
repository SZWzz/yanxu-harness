"""The effect boundary without a run: ledger, approval, receipt, one call at a time.

:class:`ToolGateway` already owns this path, but a host that wants it has to supply a
``ToolInvocation`` and a ``RunContext`` and wire a batch of stores. :class:`EffectBoundary`
is the facade for the case the contract calls the *effect boundary*: a tool that changes
external data, called from an application that is not running the model loop.

It adds **no** semantics the gateway does not have and touches no core module:

* ``owner`` is the caller's stable identity for a stream of work (a job id, a workflow id)
  and is persisted as the operation's ``run_id`` — that is the column the reference ledger
  indexes and filters on;
* ``operation_id`` is required and is also used as the tool-``call_id``. Approvals are
  keyed by ``namespace + call_id + tool_name`` without a run or attempt, so an auto-derived
  call id that two unrelated flows happen to reuse would let one flow supersede the
  other's approval;
* before dispatching anything it asks the ledger for unsettled operations of this owner
  and refuses if another one is still open. This is the *owner barrier*: "do not dispatch
  C while B's outcome is unproven" holds for the facade without the reducer's
  ``pending_work_of`` projection, and no work is dispatched when it refuses;
* no lease and no ``dispatch_budget``. The reference harness's lease lives in
  ``DefaultHarness`` (``_claim``); the ledger's admission is an independent
  ``BEGIN IMMEDIATE`` transaction. With two concurrent callers for the same
  ``operation_id`` the ledger admits one and reports ``EXISTING_OPEN`` / ``UNKNOWN`` to the
  other — it never runs the handler twice, but it also cannot tell "the first caller is
  still running" from "the first caller crashed". Deciding when an unknown operation is
  reconciled (business evidence, then ``ToolGateway.promote``) belongs to the host.

The gap this leaves is real and deliberate: with no batch and no lease there is no
"everyone agrees the previous call is dead" moment. The facade provides the per-call
boundary semantics and the owner barrier; the host provides the reconciliation decision.
"""

from __future__ import annotations

import inspect
from typing import Any, Iterable, Mapping, Sequence

from .errors import ContractError, HarnessError
from .runtime.context import Principal, RunContext, RunIdentity
from .tools import (
    ApprovalStatus,
    AuthorizationPolicy,
    ConservativePolicy,
    ToolDefinition,
    ToolInvocation,
    ToolInvocationResult,
    ToolRegistry,
)

__all__ = ["EffectBoundary", "OwnerBarrierBlocked"]


class OwnerBarrierBlocked(HarnessError):
    """Raised before dispatch when the owner still has an unsettled operation.

    Nothing was dispatched and no intent was written. Resolve the operation named in
    ``blocking`` (reconciliation with business evidence), then call again.
    """

    code = "owner_barrier_blocked"

    def __init__(self, owner: str, blocking: Sequence[str]) -> None:
        self.owner = owner
        self.blocking = tuple(blocking)
        super().__init__(
            f"owner {owner!r} has unsettled operation(s) {', '.join(self.blocking)}: "
            "reconcile them before dispatching anything else"
        )


class EffectBoundary:
    """One gateway over an authoritative ledger, invoked by owner + operation id."""

    def __init__(
        self,
        tools: Iterable[ToolDefinition] | ToolRegistry,
        *,
        namespace: str,
        backend: Any | None = None,
        approvals: Any | None = None,
        store: Any | None = None,
        policy: AuthorizationPolicy | None = None,
        principal: Principal | None = None,
        session_id: str = "effect-boundary",
        attempt_id: str = "effect-boundary",
        model_action_id: str = "effect-boundary",
    ) -> None:
        if not namespace:
            raise ContractError("EffectBoundary needs a non-empty namespace")
        if store is not None:
            backend = backend if backend is not None else store.operations
            approvals = approvals if approvals is not None else store.approvals
        if backend is None or approvals is None:
            raise ContractError(
                "EffectBoundary needs a ledger and an approval store, or a Store to open them from"
            )
        if not hasattr(backend, "admit") or not hasattr(backend, "settle"):
            raise ContractError(
                "EffectBoundary needs an authoritative ledger with admit/settle (``ownership == 'harness'``)"
            )
        registry = tools if isinstance(tools, ToolRegistry) else ToolRegistry(tools)
        self._namespace = namespace
        self._session_id = session_id
        self._attempt_id = attempt_id
        self._model_action_id = model_action_id
        self._principal = principal if principal is not None else Principal(subject="effect-boundary")
        self._backend = backend
        self._approvals = approvals
        # Imported here so a host that never builds a boundary does not pay for it at
        # package import; the names are the module-level ones.
        from .tools import ToolGateway

        self._gateway = ToolGateway(
            registry=registry,
            policy=policy if policy is not None else ConservativePolicy(),
            approvals=approvals,
            backend=backend,
        )

    # -- introspection ---------------------------------------------------

    @property
    def gateway(self) -> Any:
        """The underlying :class:`ToolGateway` (for ``promote``, ``review``, …)."""

        return self._gateway

    @property
    def registry(self) -> ToolRegistry:
        return self._gateway.registry

    # -- the path ----------------------------------------------------------

    async def invoke(
        self,
        tool: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        operation_id: str,
        owner: str,
        model_action_id: str | None = None,
    ) -> ToolInvocationResult:
        """Run one call through the ledger, or report the state it stopped at.

        Raises :class:`OwnerBarrierBlocked` before anything is dispatched when the owner
        still has another unsettled operation. The caller must supply a stable
        ``operation_id``: it is written into the ledger as the operation id *and* used as
        the tool-call id (see the module docstring).
        """

        if not operation_id:
            raise ContractError("EffectBoundary.invoke requires a non-empty operation_id")
        if not owner:
            raise ContractError("EffectBoundary.invoke requires a non-empty owner")
        if not tool:
            raise ContractError("EffectBoundary.invoke requires a tool name")

        blocking = await self._blocking_operations(owner, operation_id)
        if blocking:
            raise OwnerBarrierBlocked(owner, blocking)

        context = RunContext(
            identity=RunIdentity(
                namespace=self._namespace,
                session_id=self._session_id,
                run_id=owner,
                attempt_id=self._attempt_id,
            ),
            principal=self._principal,
        ).for_tool_call(operation_id)
        invocation = ToolInvocation(
            call_id=operation_id,
            namespace=self._namespace,
            tool_name=tool,
            arguments=dict(arguments or {}),
            session_id=self._session_id,
            run_id=owner,
            operation_id=operation_id,
            model_action_id=model_action_id if model_action_id is not None else self._model_action_id,
        )
        return await self._gateway.invoke(invocation, context)

    async def _blocking_operations(self, owner: str, operation_id: str) -> tuple[str, ...]:
        """Other unsettled operations of this owner, from the reference ledger's read."""

        unsettled = getattr(self._backend, "unsettled", None)
        if not callable(unsettled):
            raise ContractError(
                "EffectBoundary requires a ledger that exposes unsettled(run_id=...); "
                "without it the owner barrier cannot be enforced"
            )
        try:
            rows = unsettled(run_id=owner)
        except TypeError as exc:
            raise ContractError(
                "EffectBoundary calls unsettled(run_id=...) to enforce the owner barrier"
            ) from exc
        if inspect.isawaitable(rows):
            rows = await rows
        return tuple(
            str(getattr(row, "operation_id", ""))
            for row in rows
            if getattr(row, "namespace", None) == self._namespace
            and getattr(row, "operation_id", None) != operation_id
        )

    # -- approvals ---------------------------------------------------------

    async def approve(
        self, result: ToolInvocationResult, *, decided_by: str = "operator", note: str = ""
    ) -> Any:
        """Record an approval for a call that is ``AWAITING_APPROVAL``."""

        return await self._decide(result, ApprovalStatus.APPROVED, decided_by=decided_by, note=note)

    async def deny(
        self, result: ToolInvocationResult, *, decided_by: str = "operator", note: str = ""
    ) -> Any:
        """Record a denial for a call that is ``AWAITING_APPROVAL``."""

        return await self._decide(result, ApprovalStatus.DENIED, decided_by=decided_by, note=note)

    async def _decide(
        self,
        result: ToolInvocationResult,
        status: ApprovalStatus,
        *,
        decided_by: str,
        note: str,
    ) -> Any:
        approval = getattr(result, "approval", None)
        if approval is None:
            raise ContractError(
                "this result carries no waiting approval; only an awaiting_approval call can be decided"
            )
        return await self._approvals.decide(
            approval.binding.key(), status, decided_by=decided_by, note=note
        )
