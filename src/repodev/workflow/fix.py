"""Reproduce a Python bug and generate a repair with a regression test."""

import argparse
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from repodev.execution.development_environment import resolve_project_file
from repodev.execution.test_runner import run_pytest
from repodev.workflow.develop import run_development


DEFAULT_REGRESSION_FILE = "tests/test_repodev_regression.py"


def run_bugfix(
    output_dir: Path,
    *,
    source_repo: Path,
    request: str,
    edit_files: tuple[str, ...],
    read_files: tuple[str, ...] = (),
    baseline_tests: tuple[str, ...] = (),
    baseline_verifier: Callable[[Path], dict] | None = None,
    regression_file: str = DEFAULT_REGRESSION_FILE,
    step_limit: int = 30,
) -> dict:
    original = source_repo.resolve(strict=True)
    if not edit_files or regression_file in (*edit_files, *read_files, *baseline_tests):
        raise ValueError("Select production files and a separate new regression test path.")
    target = resolve_project_file(original, regression_file)
    if target.suffix != ".py" or target.exists():
        raise ValueError("The regression test path must be a new repository-relative Python file.")
    if bool(baseline_tests) == (baseline_verifier is not None):
        raise ValueError("Provide existing baseline tests or a baseline verifier.")

    if baseline_verifier is None:
        def verify_baseline(repo: Path) -> dict:
            python_paths = (".", "src") if (repo / "src").is_dir() else (".",)
            return run_pytest(repo, baseline_tests, python_paths=python_paths)

        baseline_verifier = verify_baseline

    return run_development(
        output_dir, live=True, source_repo=original, request=request,
        edit_files=(*edit_files, regression_file), read_files=(*read_files, *baseline_tests),
        baseline_verifier=baseline_verifier, step_limit=step_limit, regression_file=regression_file,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--task", required=True, help="Observed bug and expected behavior")
    parser.add_argument("--edit-file", action="append", required=True, help="Production .py file allowed for edits")
    parser.add_argument("--read-file", action="append", default=[], help="Additional read-only .py file")
    parser.add_argument("--baseline-test", action="append", required=True, help="Existing .py file with a test reproducing the bug")
    parser.add_argument("--regression-file", default=DEFAULT_REGRESSION_FILE, help="New .py file for the generated regression test")
    parser.add_argument("--output-dir", type=Path, default=Path(".repodev/fix"))
    args = parser.parse_args()
    try:
        evidence = run_bugfix(
            args.output_dir, source_repo=args.repo, request=args.task,
            edit_files=tuple(args.edit_file), read_files=tuple(args.read_file),
            baseline_tests=tuple(args.baseline_test), regression_file=args.regression_file,
        )
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f"Bug fix stopped: {error}", file=sys.stderr)
        return 1
    print(f"Bug fix {evidence['status']} ({evidence['agent_exit_status']}). Evidence: {Path(evidence['run_dir']) / 'evidence.json'}")
    return 0 if evidence["status"] == "candidate" else 1


if __name__ == "__main__":
    raise SystemExit(main())
