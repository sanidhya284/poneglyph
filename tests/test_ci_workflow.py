"""Every `run:` step in .github/workflows/ci.yml must at least parse as bash.

A step that doesn't parse only fails when it runs. For the deploy job that is after a merge to
main, so a typo there blocks the deploy (found in the hardening PR: an apostrophe inside
`${var:-...}` broke the drift check). `bash -n` reads the script without running anything.
"""

import subprocess
from typing import Any

import pytest
import yaml

from tests.conftest import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github/workflows/ci.yml"


def run_steps() -> list[tuple[str, str]]:
    workflow: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps: list[tuple[str, str]] = []
    for job_name, job in workflow["jobs"].items():
        for number, step in enumerate(job["steps"], start=1):
            if "run" in step:
                steps.append((f"{job_name}: {step.get('name', number)}", step["run"]))
    return steps


def test_workflow_runs_every_step_in_bash_with_pipefail() -> None:
    workflow: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert workflow["defaults"]["run"]["shell"] == "bash"


@pytest.mark.parametrize(("name", "script"), run_steps(), ids=[name for name, _ in run_steps()])
def test_run_step_parses_as_bash(name: str, script: str) -> None:
    done = subprocess.run(
        ["bash", "-n"], input=script, text=True, capture_output=True, check=False, timeout=10
    )
    assert done.returncode == 0, f"{name}: {done.stderr}"
