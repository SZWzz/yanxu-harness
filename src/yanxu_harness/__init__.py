"""yanxu-harness: a small Python agent kernel with a built-in effect boundary.

The top-level surface is deliberately twelve names (plus ``__version__``): enough to
start a run, declare a tool, call one outside a run, and open the durable stores. The
full typed API stays where it is under :mod:`yanxu_harness.runtime`,
:mod:`yanxu_harness.tools`, :mod:`yanxu_harness.storage`, :mod:`yanxu_harness.context`
and the rest of the module tree — those module paths are frozen across the 0.7 and 0.8 lines and are
the *advanced* surface, not a second facade.

The twelve names are imported lazily (PEP 562): ``import yanxu_harness`` stays as cheap
as before, and only the name a caller actually touches pulls its module in.

* :class:`Harness` — :class:`~yanxu_harness.runtime.DefaultHarness` with the
  quickstart ``tools=`` wiring (ToolDefinition objects plus a ``Store``)
* :class:`RunRequest` — one model invocation
* :class:`RunContext` — identity, authority and cancellation for one run
* :class:`Principal` — the server-established actor
* :func:`tool` — declare a tool from a function
* :class:`ToolDefinition` — the declared tool contract
* :class:`EffectBoundary` — ledger/approval/receipt for one tool call, without a run
* :class:`ApprovalStatus` — the operator's decision on a waiting approval
* :class:`Store` — the three SQLite ledgers under one directory
* :func:`provider` — a real-model ``stream_fn`` from a model name
* :class:`RunOutcome` — what one harness invocation returned
* :class:`HarnessError` — the base of every error this package raises

Stability for ``0.8.0a1``: the names in ``__all__`` and listed in ``docs/contract.md`` are
the *root* public API. The module-level names listed there remain public too, grouped by
responsibility; everything else is internal and may change between alpha releases.
Persisted formats are versioned regardless of the package version; a reader refuses what
it cannot prove safe instead of guessing.
"""

from __future__ import annotations

__all__ = [
    "__version__",
    "ApprovalStatus",
    "EffectBoundary",
    "Harness",
    "HarnessError",
    "Principal",
    "RunContext",
    "RunOutcome",
    "RunRequest",
    "Store",
    "ToolDefinition",
    "provider",
    "tool",
]

#: The distribution version. Kept in sync with ``pyproject.toml``; the wheel is
#: the authority once installed, so nothing here reads the host's VERSION file.
__version__ = "0.8.0a1"
#: name -> (module path, attribute). ``Harness`` is the concrete runtime class; the
#: ``Harness`` Protocol stays in :mod:`yanxu_harness.runtime` as ``Harness`` and is
#: re-exported there for typing.
_LAZY = {
    "ApprovalStatus": (".tools", "ApprovalStatus"),
    "EffectBoundary": (".effect_boundary", "EffectBoundary"),
    "Harness": (".quick", "Harness"),
    "HarnessError": (".errors", "HarnessError"),
    "Principal": (".runtime.context", "Principal"),
    "RunContext": (".quick", "RunContext"),
    "RunOutcome": (".runtime.harness", "RunOutcome"),
    "RunRequest": (".runtime.harness", "RunRequest"),
    "Store": (".quick", "Store"),
    "ToolDefinition": (".tools", "ToolDefinition"),
    "provider": (".quick", "provider"),
    "tool": (".quick", "tool"),
}


def __getattr__(name: str):
    """Import one root name on first use (PEP 562)."""

    if name in _LAZY:
        from importlib import import_module

        module_path, attribute = _LAZY[name]
        value = getattr(import_module(module_path, __name__), attribute)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_LAZY) | {"__version__"})
