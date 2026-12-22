"""End-to-end regression test for examples/23_group_topologies.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_group_topologies_example_runs_offline() -> None:
    env = os.environ.copy()
    python_path = [str(ROOT / "examples")]
    if (ROOT / "src").is_dir():
        python_path.insert(0, str(ROOT / "src"))
    if env.get("PYTHONPATH"):
        python_path.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(python_path)
    result = subprocess.run(
        [sys.executable, str(ROOT / "examples" / "23_group_topologies.py")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["actor_budget_owner"] == "demo-group:reviewer"
    assert summary["handoff_to"] == "reviewer"
    assert summary["woken_task_ids"] == ["t-reviewer"]
    assert summary["worker_outcome"] == "settled:completed"
    assert summary["rewind_external_effects_not_reverted"] is True
    assert summary["handoff_integrity_intact"] is True
    assert summary["leak_rate"] == 0.0
    assert summary["deadlocks"] == 0
    assert summary["replay_matched"] is True
