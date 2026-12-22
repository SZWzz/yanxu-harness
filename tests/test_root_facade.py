"""The top-level facade: exactly twelve names, imported lazily, pointing at real objects.

The facade is deliberately small and is checked here as a surface, not as behaviour:

* ``__all__`` is the twelve names plus ``__version__`` — the list this file owns;
* every name resolves to the module-level object it aliases (``Harness`` is the concrete
  runtime, ``RunContext`` is the runtime context with a server-side constructor);
* a plain ``import yanxu_harness`` pulls in no submodule (PEP 562);
* ``dir()`` lists the facade, and an unknown attribute is an ordinary ``AttributeError``.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

import yanxu_harness
from package_paths import source_root

FACADE = frozenset(
    {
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
    }
)


def test_root_all_is_exactly_the_twelve_names_plus_the_version() -> None:
    assert set(yanxu_harness.__all__) == FACADE | {"__version__"}
    assert len(yanxu_harness.__all__) == 13


def test_the_root_names_are_the_module_level_objects_they_alias() -> None:
    from yanxu_harness.errors import HarnessError
    from yanxu_harness.quick import RunContext, Store
    from yanxu_harness.runtime.context import Principal, RunContext as RuntimeContext
    from yanxu_harness.runtime.default_harness import DefaultHarness
    from yanxu_harness.runtime.harness import RunOutcome, RunRequest
    from yanxu_harness.tools import ApprovalStatus, ToolDefinition

    assert issubclass(yanxu_harness.Harness, DefaultHarness)
    assert yanxu_harness.RunRequest is RunRequest
    assert yanxu_harness.RunOutcome is RunOutcome
    assert yanxu_harness.Principal is Principal
    assert yanxu_harness.ToolDefinition is ToolDefinition
    assert yanxu_harness.ApprovalStatus is ApprovalStatus
    assert yanxu_harness.HarnessError is HarnessError
    assert yanxu_harness.Store is Store
    # RunContext is a subclass so the server-side constructor can live on the type;
    # every instance is still the runtime's own frozen dataclass.
    assert issubclass(RunContext, RuntimeContext)


def test_run_context_carries_the_host_established_identity_and_principal() -> None:
    from yanxu_harness.runtime.context import RunContext as RuntimeContext

    context = yanxu_harness.RunContext.server(
        namespace="demo",
        session_id="s1",
        run_id="r1",
        subject="operator",
        permissions=["notes.write"],
    )
    assert isinstance(context, RuntimeContext)
    assert context.identity.namespace == "demo"
    assert context.identity.session_id == "s1"
    assert context.identity.run_id == "r1"
    assert context.principal.subject == "operator"
    assert context.principal.allows("notes.write")
    assert context.principal.established_by == "server"


def test_importing_the_root_does_not_pull_a_single_submodule() -> None:
    code = (
        "import sys, yanxu_harness;"
        "print([m for m in ('yanxu_harness.runtime', 'yanxu_harness.tools', "
        "'yanxu_harness.quick', 'yanxu_harness.effect_boundary') if m in sys.modules])"
    )
    env = dict(os.environ, PYTHONPATH=str(source_root()))
    completed = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "[]", completed.stdout


def test_dir_lists_the_facade_and_an_unknown_name_is_an_attribute_error() -> None:
    assert FACADE <= set(dir(yanxu_harness))
    with pytest.raises(AttributeError):
        yanxu_harness.definitely_not_a_facade_name


def test_quick_tool_turns_a_function_into_a_definition() -> None:
    @yanxu_harness.tool(writes=True, preview=lambda context, arguments: {"n": arguments["n"]})
    def add_note(context, arguments):
        """append one note"""

        return {"content": [{"type": "text", "text": "ok"}]}

    assert isinstance(add_note, yanxu_harness.ToolDefinition)
    assert add_note.name == "add_note"
    assert add_note.description == "append one note"
    assert add_note.writes is True
    assert add_note.validate({"n": 1}) == {"n": 1}


def test_provider_reads_the_named_environment_variable(monkeypatch) -> None:
    from yanxu_harness.errors import ContractError

    monkeypatch.delenv("YX_TEST_PROVIDER_KEY", raising=False)
    with pytest.raises(ContractError):
        yanxu_harness.provider(model="test-model", api_key_env="YX_TEST_PROVIDER_KEY")
    monkeypatch.setenv("YX_TEST_PROVIDER_KEY", "not-a-real-key")
    stream = yanxu_harness.provider(model="test-model", api_key_env="YX_TEST_PROVIDER_KEY")
    assert callable(stream)


def test_store_opens_the_three_ledgers_under_one_directory(tmp_path) -> None:
    store = yanxu_harness.Store.sqlite(tmp_path / "state")
    try:
        assert store.persistence is store.runs
        _ = store.operations, store.approvals
        assert (tmp_path / "state" / "runs.db").is_file()
        assert (tmp_path / "state" / "operations.db").is_file()
        assert (tmp_path / "state" / "approvals.db").is_file()
    finally:
        store.close()
