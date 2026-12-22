"""The assembly helpers behind the twelve-name top-level facade.

The module-level public API (``yanxu_harness.runtime``, ``.tools``, ``.providers`` …)
deliberately names every type. A host that wants "run an agent with a real model and a
durable effect boundary" should not have to know which of those types belong together,
so the facade exports these four thin constructors instead of another abstraction layer:

* :func:`tool` — turn one function into a :class:`ToolDefinition`;
* :func:`provider` — build the ``stream_fn`` a harness needs from a model name;
* :class:`Store` — the three SQLite ledgers under one directory;
* :class:`RunContext` — the runtime context plus a server-side constructor.

Nothing here imports a model SDK, a network client or a third-party package, and no
core semantics are added: every helper fills in the wiring the module API leaves to the
host. The classes they return are the module-level ones.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from .errors import ContractError
from .providers import CoreStreamBridge, OpenAICompatibleProvider, ProviderConfig, SecretReference
from .runtime.context import Principal, RunContext as _RunContext, RunIdentity
from .runtime.default_harness import DefaultHarness as _DefaultHarness
from .storage import SqliteApprovalStore, SqliteExecutionBackend, SqlitePersistence
from .tools import ToolDefinition, ToolEffect

__all__ = ["Harness", "Store", "RunContext", "context", "provider", "tool"]


class RunContext(_RunContext):
    """The runtime context with a constructor that fills in host-side authority.

    ``RunContext.server(...)`` is the facade's one-line way to build an identity and a
    server-established principal together. It is a subclass only so the classmethod can
    live on the type a quickstart imports; every instance is a
    :class:`~yanxu_harness.runtime.context.RunContext`, the same dataclass, with the same
    immutability and inheritance rules.
    """

    @classmethod
    def server(
        cls,
        *,
        namespace: str,
        session_id: str,
        run_id: str,
        subject: str = "host",
        attempt_id: str = "a1",
        permissions: Iterable[str] = (),
        services: Any = None,
        labels: Mapping[str, Any] | None = None,
    ) -> "RunContext":
        """Build a context whose identity and principal were established by the host."""

        return cls(
            identity=RunIdentity(
                namespace=namespace,
                session_id=session_id,
                run_id=run_id,
                attempt_id=attempt_id,
            ),
            principal=Principal(subject=subject, permissions=frozenset(permissions)),
            services=services,
            labels=dict(labels or {}),
        )


def context(**kwargs: Any) -> RunContext:
    """Shorthand for :meth:`RunContext.server`."""

    return RunContext.server(**kwargs)


class Store:
    """The three SQLite ledgers of one deployment, in one directory.

    ``Store.sqlite("state")`` opens (or creates) ``runs.db``, ``operations.db`` and
    ``approvals.db`` under that directory. The properties return the same reference
    stores the module API exports; nothing is hidden and no schema is different.

    The ledger files stay separate on purpose: the contract does not promise a
    cross-database transaction, and recovery works from references and receipts.
    """

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self._runs: SqlitePersistence | None = None
        self._operations: SqliteExecutionBackend | None = None
        self._approvals: SqliteApprovalStore | None = None

    @classmethod
    def sqlite(cls, directory: str | Path) -> "Store":
        """Open the three SQLite ledgers under ``directory``."""

        return cls(directory)

    @property
    def runs(self) -> SqlitePersistence:
        if self._runs is None:
            self._runs = SqlitePersistence(self.directory / "runs.db")
        return self._runs

    @property
    def persistence(self) -> SqlitePersistence:
        """Alias of :attr:`runs`, the keyword :class:`DefaultHarness` takes."""

        return self.runs

    @property
    def operations(self) -> SqliteExecutionBackend:
        if self._operations is None:
            self._operations = SqliteExecutionBackend(self.directory / "operations.db")
        return self._operations

    @property
    def approvals(self) -> SqliteApprovalStore:
        if self._approvals is None:
            self._approvals = SqliteApprovalStore(self.directory / "approvals.db")
        return self._approvals

    def close(self) -> None:
        for opened in (self._runs, self._operations, self._approvals):
            if opened is not None:
                opened.close()
        self._runs = self._operations = self._approvals = None

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def tool(
    *,
    name: str | None = None,
    description: str | None = None,
    version: str = "1",
    writes: bool = False,
    preview: Callable[[Any, Any], Mapping[str, Any]] | None = None,
    args_validator: Callable[[Mapping[str, Any]], Any] | None = None,
    args_schema: Mapping[str, Any] | None = None,
    requires: Sequence[str] = (),
    result_char_limit: int = 8000,
) -> Callable[[Callable[..., Any]], ToolDefinition]:
    """Decorator: declare one tool from a handler function.

    The handler keeps the module-level signature ``handler(context, arguments)``. With
    no ``args_validator`` the raw arguments are accepted as a mapping; a write tool
    still needs a ``preview`` (the module constructor refuses one without it, because an
    approval has to bind to what the approver saw).
    """

    def decorate(handler: Callable[..., Any]) -> ToolDefinition:
        if not callable(handler):
            raise ContractError("tool() needs a callable handler")
        tool_name = name or handler.__name__
        doc = (handler.__doc__ or "").strip().splitlines()
        tool_description = description or (doc[0].strip() if doc else tool_name)
        return ToolDefinition(
            tool_name,
            tool_description,
            version=version,
            effects=frozenset({ToolEffect.WRITE} if writes else {ToolEffect.READ}),
            args_validator=args_validator or (lambda arguments: dict(arguments)),
            handler=handler,
            preview=preview,
            args_schema=args_schema,
            requires=frozenset(requires),
            result_char_limit=result_char_limit,
        )

    return decorate


def provider(
    *,
    model: str,
    base_url: str = "",
    api_key_env: str = "OPENAI_API_KEY",
    timeout_seconds: float = 120.0,
    headers: Mapping[str, str] | None = None,
    options: Mapping[str, Any] | None = None,
    secrets: Mapping[str, str] | None = None,
) -> CoreStreamBridge:
    """Build the ``stream_fn`` a :class:`DefaultHarness` needs for a real model.

    The key is read from the environment variable *named* by ``api_key_env`` (or from
    ``secrets`` when the host already holds it) and handed to the provider as a
    :class:`SecretReference`; it is never written to a config, an event or a log line.
    A missing key raises :class:`ContractError` before any request is made.
    """

    resolved = (secrets or {}).get(api_key_env) or os.environ.get(api_key_env, "")
    if not resolved:
        raise ContractError(
            f"{api_key_env} is not set; the provider needs a key resolved by the host"
        )
    config = ProviderConfig(
        model=model,
        base_url=base_url,
        api_key=SecretReference(api_key_env),
        timeout_seconds=timeout_seconds,
        headers=dict(headers or {}),
        options=dict(options or {}),
    )
    return CoreStreamBridge(
        OpenAICompatibleProvider(config, secrets={api_key_env: resolved})
    )


class Harness(_DefaultHarness):
    """The concrete runtime with ToolDefinition-aware ``tools=`` wiring.

    The module API's harness takes core ``ToolSpec`` adapters, which a host normally
    builds with ``core_tool(definition, GatewayBindings(...))`` and a gateway of its own.
    This subclass keeps that path unchanged (anything that is not a ``ToolDefinition``
    is passed through) and adds the quickstart form: given ``tools=[ToolDefinition, ...]``
    plus ``store=`` (or explicit ``approvals=``/``backend=``), it builds the gateway over
    the reference ledgers and wraps each definition. Mixing definitions and core adapters
    is refused rather than half-wired.

    The bindings' context is looked up at call time from the ``RunContext`` passed to the
    most recent :meth:`start`/:meth:`resume`. The runner does not carry the enclosing
    context into the tool hook for this path, so the adapter keeps the one this harness
    was invoked with — the same arrangement ``GatewayBindings``' ``context`` callback
    exists for. One harness drives one run at a time (a ``RunBusy`` guard refuses the
    second), so the most recent context is the right one.
    """

    def __init__(
        self,
        *,
        tools: Sequence[Any] = (),
        store: "Store | None" = None,
        approvals: Any | None = None,
        backend: Any | None = None,
        policy: Any | None = None,
        **kwargs: Any,
    ) -> None:
        definitions = [item for item in tools if isinstance(item, ToolDefinition)]
        specs = [item for item in tools if not isinstance(item, ToolDefinition)]
        if definitions and specs:
            raise ContractError(
                "Harness(tools=...) takes either ToolDefinition objects or core ToolSpec "
                "adapters, not a mixture"
            )
        self._facade_context: Any = None
        if definitions:
            if store is not None:
                approvals = approvals if approvals is not None else store.approvals
                backend = backend if backend is not None else store.operations
            if approvals is None or backend is None:
                raise ContractError(
                    "Harness needs store= (or approvals= and backend=) to wire ToolDefinition "
                    "tools; without a ledger they would be visible but unable to run"
                )
            # Imported here: a host that passes its own core ToolSpec adapters never
            # touches this path and does not pay for the imports.
            from .tools import ConservativePolicy, ToolGateway, ToolRegistry
            from .tools.core_bridge import GatewayBindings, core_tool

            gateway = ToolGateway(
                registry=ToolRegistry(definitions),
                policy=policy if policy is not None else ConservativePolicy(),
                approvals=approvals,
                backend=backend,
            )
            bindings = GatewayBindings(gateway=gateway, context=self._bindings_context)
            specs = [core_tool(definition, bindings) for definition in definitions]
        super().__init__(tools=specs, **kwargs)

    def _bindings_context(self) -> Any:
        if self._facade_context is None:
            raise ContractError(
                "no RunContext has been supplied to this Harness yet; call start()/resume() first"
            )
        return self._facade_context

    async def start(self, request: Any, context: Any) -> Any:
        self._facade_context = context
        return await super().start(request, context)

    async def resume(self, run_id: str, resolution: Mapping[str, Any], context: Any) -> Any:
        self._facade_context = context
        return await super().resume(run_id, resolution, context)
