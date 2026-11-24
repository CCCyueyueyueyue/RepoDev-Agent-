"""Run the Phase 1 adapter against a disposable, reviewed Python example."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from repodev.agent.miniswe_adapter import (
    build_live_model,
    build_mock_model,
    prepare_upstream,
    run_agent,
)
from repodev.config import ConfigurationError, LiveModelSettings


EDIT = "repodev_demo_edit"
FINISH = "repodev_demo_finish"
TASK = (
    "The reviewed example changes total_with_tax to add the tax amount to the subtotal. "
    f"Call the bash tool once with the exact command {EDIT} to apply the reviewed change. "
    f"Wait for and read the tool result before submitting with the exact command {FINISH}. "
    "These are the only available operations. Make exactly one tool call per assistant response."
)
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
    if live:
        settings = LiveModelSettings.from_env()
        model = build_live_model(settings)
        model_name = settings.model_name
    else:
        model = build_mock_model((EDIT, FINISH))
        model_name = "deterministic_toolcall"
    git_executable = shutil.which("git")
    if git_executable is None:
        raise RuntimeError("Git is required for the fixture diff.")

    output_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="calculator-", dir=output_dir.resolve()))
    repo = run_dir / "fixture"
    repo.mkdir()
    (repo / "calculator.py").write_text(BASELINE_CODE, encoding="utf-8", newline="\n")
    (repo / "test_calculator.py").write_text(ACCEPTANCE_TEST, encoding="utf-8", newline="\n")

    env = {
        key: os.environ[key]
        for key in ("SystemRoot", "WINDIR", "SystemDrive", "ComSpec", "TEMP", "TMP", "PATH")
        if key in os.environ
    }
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0"})
    git = [git_executable, "--no-pager", "-c", "core.autocrlf=false", "-c", "core.longpaths=true"]
    tests = [sys.executable, "-I", "-B", "-X", "utf8", "-m", "unittest", "discover", "-s", ".", "-v"]

    _run(git + ["init", "-q", "--template=", "--initial-branch=main"], repo, env, check=True)
    _run(git + ["add", "--", "calculator.py", "test_calculator.py"], repo, env, check=True)
    _run(git + [
        "-c", "user.name=RepoDev-Agent Demo", "-c", "user.email=repodev-demo@example.invalid",
        "commit", "-qm", "Initialize reviewed calculator fixture",
    ], repo, env, check=True)
    baseline = _run(tests, repo, env)

    result = run_agent(
        task=TASK,
        model=model,
        environment=ControlledExampleEnvironment(repo),
        model_source="live" if live else "mock",
        execution_backend="controlled-fixture",
        trajectory_path=run_dir / "trajectory.json",
    )

    verification = _run(tests, repo, env)
    diff = _run(git + ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "HEAD"], repo, env, check=True)
    status = _run(git + ["status", "--porcelain", "--untracked-files=all"], repo, env, check=True)
    diff_path = run_dir / "changes.patch"
    diff_path.write_text(diff.stdout, encoding="utf-8", newline="\n")
    checks = {
        "baseline_expected_failure": (
            baseline.returncode == 1
            and "FAIL: test_applies_tax" in baseline.stdout
            and "FAILED (failures=1)" in baseline.stdout
        ),
        "agent_submitted": result.exit_status == "Submitted",
        "fixture_changed": (
            (repo / "calculator.py").read_text(encoding="utf-8") == REVIEWED_CODE
            and status.stdout.splitlines() == [" M calculator.py"]
        ),
        "verification_passed": verification.returncode == 0 and "Ran 2 tests" in verification.stdout,
        "git_diff_saved": bool(diff.stdout.strip()),
        "trajectory_saved": Path(result.trajectory_path).is_file(),
    }
    evidence = {
        "task_id": result.task_id,
        "run_dir": str(run_dir),
        "model_source": result.model_source,
        "model_name": model_name,
        "execution_backend": result.execution_backend,
        "exit_status": result.exit_status,
        "accepted": all(checks.values()),
        "checks": checks,
        "usage": result.usage,
        "trajectory_path": str(result.trajectory_path),
        "diff_path": str(diff_path),
        "baseline": {"returncode": baseline.returncode, "output": baseline.stdout},
        "verification": {"returncode": verification.returncode, "output": verification.stdout},
    }
    (run_dir / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return evidence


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
    parser.add_argument("--live", action="store_true", help="Use the configured live model with the same fixture")
    args = parser.parse_args()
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
