"""The goal-rounds example runs offline through the real harness (G6)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run_example(name: str) -> list[dict[str, object]]:
    env = os.environ.copy()
    python_path = [str(ROOT / "src"), str(ROOT / "examples")]
    if env.get("PYTHONPATH"):
        python_path.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(python_path)
    result = subprocess.run(
        [sys.executable, str(ROOT / "examples" / name)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]


def test_two_bounded_rounds_complete_one_goal_through_the_real_gateway() -> None:
    records = _run_example("21_goal_rounds.py")
    created = next(item for item in records if item.get("stage") == "created")
    driven = next(item for item in records if item.get("stage") == "driven")
    assert created["status"] == "active"
    assert driven["stop"] == "goal_completed"
    assert driven["status"] == "completed"
    assert driven["rounds_started"] == 2
    assert driven["model_calls"] == 3
    assert driven["rounds"] == ["completed", "completed"]
