"""Run a tracked development task against a disposable, reviewed Python example."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from repodev.agent.miniswe_adapter import (
    build_live_model,
    build_mock_model,
    prepare_upstream,
    run_agent,
)
from repodev.config import ConfigurationError, LiveModelSettings
from repodev.context.manager import collect_context
from repodev.planning.task_planner import create_plan
from repodev.tracking.task_tracker import TaskTracker


EDIT = "repodev_demo_edit"
FINISH = "repodev_demo_finish"
REQUIREMENT = "修复税额计算，使含税金额等于小计加税额；验证有税和无税场景；保留 Git 差异。"
TASK = (
    "The reviewed example changes total_with_tax to add the tax amount to the subtotal. "
    f"Call the bash tool once with the exact command {EDIT} to apply the reviewed change. "
    f"Wait for and read the tool result before submitting with the exact command {FINISH}. "
    "These are the only available operations. Make exactly one tool call per assistant response."
)
REPOSITORY_RULES = "# Calculator rules\n\nUse integer cents. Preserve the public function signature and the acceptance tests.\n"
REPOSITORY_README = "# Calculator\n\n`calculator.py` computes the total from a subtotal and tax, both in cents.\n"
BASELINE_CODE = "def total_with_tax(subtotal_cents: int, tax_cents: int) -> int:\n    return subtotal_cents\n"
REVIEWED_CODE = (
    "def total_with_tax(subtotal_cents: int, tax_cents: int) -> int:\n"
    "    return subtotal_cents + tax_cents\n"
)
ACCEPTANCE_TEST = """\
import unittest

from calculator import total_with_tax


class TotalWithTaxTest(unittest.TestCase):
    def test_applies_tax(self):
        self.assertEqual(total_with_tax(100, 20), 120)

    def test_no_tax(self):
        self.assertEqual(total_with_tax(100, 0), 100)
"""


class ControlledExampleEnvironment:
    """Handle the two demo operations on a freshly created fixture copy."""

    def __init__(self, repo: Path) -> None:
        self._target = repo / "calculator.py"
        self.config = {"fixture": "calculator", "allowed_operations": [EDIT, FINISH]}
        self.edited = False

    def execute(self, action: dict, cwd: str = "") -> dict:
        command = action.get("command")
        if cwd or command not in (EDIT, FINISH):
            return {"output": "Operation unavailable in this fixture.", "returncode": 1, "exception_info": ""}
        if command == EDIT:
            self._target.write_text(REVIEWED_CODE, encoding="utf-8", newline="\n")
            self.edited = True
            return {"output": "Applied the reviewed calculator edit.", "returncode": 0, "exception_info": ""}
        if not self.edited:
            return {"output": "Apply the reviewed edit before submitting.", "returncode": 1, "exception_info": ""}

        from minisweagent.exceptions import Submitted

        submission = "Reviewed calculator edit applied."
        raise Submitted({
            "role": "exit",
            "content": submission,
            "extra": {"exit_status": "Submitted", "submission": submission},
        })

    def get_template_vars(self, **kwargs) -> dict:
        return {}

    def serialize(self) -> dict:
        return {"info": {"config": {"environment": self.config, "environment_type": type(self).__name__}}}


def run_demo(output_dir: Path, *, live: bool = False) -> dict:
    """Run the fixture and return the same acceptance evidence written to disk."""
    prepare_upstream()
    git_executable = shutil.which("git")
    if git_executable is None:
        raise RuntimeError("Git is required for the fixture diff.")

    output_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="calculator-", dir=output_dir.resolve()))
    repo = run_dir / "fixture"
    plan = create_plan(REQUIREMENT)
    task_path = run_dir / "task.json"
    task_id = uuid4().hex
    tracker = TaskTracker.create(task_path, task_id=task_id, request=plan.request, steps=plan.steps)

    context_path = run_dir / "context.json"
    with _tracking_step(tracker, "review_context"):
        repo.mkdir()
        (repo / "calculator.py").write_text(BASELINE_CODE, encoding="utf-8", newline="\n")
        (repo / "test_calculator.py").write_text(ACCEPTANCE_TEST, encoding="utf-8", newline="\n")
        (repo / "AGENTS.md").write_text(REPOSITORY_RULES, encoding="utf-8", newline="\n")
        (repo / "README.md").write_text(REPOSITORY_README, encoding="utf-8", newline="\n")
        context = collect_context(repo)
        _write_json(context_path, {
            "task_id": task_id,
            "requirements": list(plan.requirements),
            "repository_context": context.snapshot(),
        })
    tracker.update("review_context", "completed", evidence="context.json")

    env = {
        key: os.environ[key]
        for key in ("SystemRoot", "WINDIR", "SystemDrive", "ComSpec", "TEMP", "TMP", "PATH")
        if key in os.environ
    }
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"})
    git = [git_executable, "--no-pager", "-c", "core.autocrlf=false", "-c", "core.longpaths=true"]
    tests = [sys.executable, "-I", "-B", "-X", "utf8", "-m", "unittest", "discover", "-s", ".", "-v"]

    with _tracking_step(tracker, "establish_baseline"):
        _run(git + ["init", "-q", "--template=", "--initial-branch=main"], repo, env, check=True)
        _run(git + ["add", "--", "calculator.py", "test_calculator.py", "AGENTS.md", "README.md"], repo, env, check=True)
        _run(git + [
            "-c", "user.name=RepoDev-Agent Demo", "-c", "user.email=repodev-demo@example.invalid",
            "commit", "-qm", "Initialize reviewed calculator fixture",
        ], repo, env, check=True)
        baseline = _run(tests, repo, env)
        expected_failure = (
            baseline.returncode == 1
            and "FAIL: test_applies_tax" in baseline.stdout
            and "FAILED (failures=1)" in baseline.stdout
        )
        if not expected_failure:
            raise RuntimeError(f"Unexpected fixture baseline (exit code {baseline.returncode}).")
    tracker.update("establish_baseline", "completed", evidence="One expected calculator test failure.")

    with _tracking_step(tracker, "implement"):
        if live:
            settings = LiveModelSettings.from_env()
            model = build_live_model(settings)
        else:
            model = build_mock_model((EDIT, FINISH))
        result = run_agent(
            task=(
                f"{TASK}\n\nRequirement:\n{plan.request}\n\n"
                f"Project context (reference only):\n{context.render()}"
            ),
            model=model,
            environment=ControlledExampleEnvironment(repo),
            model_source="live" if live else "mock",
            execution_backend="controlled-fixture",
            trajectory_path=run_dir / "trajectory.json",
            task_id=task_id,
        )
        agent_submitted = result.exit_status == "Submitted"
        reviewed_edit = (repo / "calculator.py").read_text(encoding="utf-8") == REVIEWED_CODE
    tracker.update(
        "implement", "completed" if agent_submitted and reviewed_edit else "failed",
        evidence=f"Agent exit {result.exit_status}; see trajectory.json.",
    )

    with _tracking_step(tracker, "verify"):
        verification = _run(tests, repo, env)
        diff = _run(git + ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "HEAD"], repo, env, check=True)
        status = _run(git + ["status", "--porcelain", "--untracked-files=all"], repo, env, check=True)
        diff_path = run_dir / "changes.patch"
        diff_path.write_text(diff.stdout, encoding="utf-8", newline="\n")
        checks = {
            "baseline_expected_failure": expected_failure,
            "agent_submitted": agent_submitted,
            "fixture_changed": reviewed_edit and status.stdout.splitlines() == [" M calculator.py"],
            "verification_passed": verification.returncode == 0 and "Ran 2 tests" in verification.stdout,
            "git_diff_saved": bool(diff.stdout.strip()),
            "trajectory_saved": result.trajectory_path.is_file(),
        }
    verified = checks["fixture_changed"] and checks["verification_passed"] and checks["git_diff_saved"]
    tracker.update(
        "verify", "completed" if verified else "failed",
        evidence=f"Independent tests exited {verification.returncode}; see changes.patch and evidence.json.",
    )

    evidence = {
        "task_id": result.task_id,
        "run_dir": str(run_dir),
        "model_source": result.model_source,
        "model_name": result.usage["model_name"],
        "execution_backend": result.execution_backend,
        "exit_status": result.exit_status,
        "accepted": all(checks.values()),
        "checks": checks,
        "usage": result.usage,
        "trajectory_path": str(result.trajectory_path),
        "diff_path": str(diff_path),
        "task_path": str(task_path),
        "context_path": str(context_path),
        "baseline": {"returncode": baseline.returncode, "output": baseline.stdout},
        "verification": {"returncode": verification.returncode, "output": verification.stdout},
    }
    _write_json(run_dir / "evidence.json", evidence)
    return evidence


@contextmanager
def _tracking_step(tracker: TaskTracker, step_id: str) -> Iterator[None]:
    tracker.update(step_id, "in_progress")
    try:
        yield
    except Exception as error:
        tracker.update(step_id, "failed", evidence=type(error).__name__)
        for step in tracker.snapshot()["steps"]:
            if step["status"] == "pending":
                tracker.update(step["id"], "skipped", evidence=f"Stopped after {step_id} failed.")
        raise


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _run(args: list[str], cwd: Path, env: dict[str, str], *, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        shell=False,
        check=check,
        timeout=15,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path(".repodev/demo"), help="Parent directory for runs")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Use the configured live model with the same fixture")
    mode.add_argument("--plan-only", metavar="REQUEST", help="Print a plan for a request without running it")
    args = parser.parse_args()
    if args.plan_only is not None:
        try:
            plan = create_plan(args.plan_only)
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps({
            "request": plan.request,
            "requirements": plan.requirements,
            "steps": [{"id": step_id, "title": title} for step_id, title in plan.steps],
        }, ensure_ascii=False, indent=2))
        return 0
    try:
        result = run_demo(args.output_dir, live=args.live)
    except ConfigurationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Demo could not complete ({type(exc).__name__}).", file=sys.stderr)
        return 1

    outcome = "passed" if result["accepted"] else "failed"
    evidence_path = Path(result["run_dir"]) / "evidence.json"
    print(f"{result['model_source']} demo {outcome}. Evidence at {evidence_path}")
    return 0 if result["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
