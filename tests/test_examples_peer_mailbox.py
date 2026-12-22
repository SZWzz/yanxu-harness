"""End-to-end regression test for examples/22_peer_mailbox_compartments.py."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from package_paths import PACKAGE_ROOT


def test_peer_mailbox_compartments_example_runs_offline() -> None:
    env = os.environ.copy()
    python_path = [str(PACKAGE_ROOT / "src"), str(PACKAGE_ROOT / "examples")]
    if env.get("PYTHONPATH"):
        python_path.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(python_path)
    result = subprocess.run(
        [sys.executable, str(PACKAGE_ROOT / "examples" / "22_peer_mailbox_compartments.py")],
        cwd=PACKAGE_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    summary = json.loads(result.stdout)
    assert summary["event_schema_version"] == 2
    assert summary["woken_task_ids"] == ["t-reviewer"]
    assert summary["worker_outcome"] == "settled:completed"
    assert summary["consumed_sequences"] == [1]
    assert summary["reviewer_visible_board_keys"] == ["summary"]
    assert summary["projected_dropped_count"] == 1
    assert summary["scope_leak_clean"] is True
