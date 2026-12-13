"""Plan a feature, generate changes in a copy, and record validation evidence."""

import argparse
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

from repodev.agent.miniswe_adapter import build_live_model, build_mock_model, prepare_upstream, run_agent
from repodev.config import ConfigurationError, LiveModelSettings
from repodev.context.manager import collect_context
from repodev.examples.csv_export import (
    CSV_REQUEST,
    EDITABLE_FILES,
    READABLE_FILES,
    create_csv_example,
    csv_mock_commands,
    verify_csv_example,
)
from repodev.execution.development_environment import DevelopmentEnvironment, MAX_SCOPED_FILE_BYTES, resolve_project_file
from repodev.execution.local import git_command, initialize_git, process_environment, run_command
from repodev.planning.requirements import analyze_requirements
from repodev.tracking.task_tracker import TaskTracker


def run_development(
    output_dir: Path,
    *,
    live: bool = False,
    source_repo: Path | None = None,
    request: str | None = None,
    edit_files: tuple[str, ...] = (),
    read_files: tuple[str, ...] = (),
    baseline_verifier: Callable[[Path], dict] | None = None,
    step_limit: int = 9,
    regression_file: str | None = None,
) -> dict:
    """Execute Development Mode on a dedicated example or explicitly scoped Python files."""
    example = source_repo is None
    if example and (request is not None or edit_files or read_files):
        raise ValueError("Use --repo with --task, --edit-file, and --read-file.")
    if not example and (not live or request is None or not edit_files):
        raise ValueError("A repository task requires --live, --task, and at least one --edit-file.")
    if regression_file is not None and (baseline_verifier is None or regression_file not in edit_files):
        raise ValueError("A repair requires a test baseline and an editable regression test path.")

    brief = analyze_requirements(request if request is not None else CSV_REQUEST)
    brief_data = brief.snapshot()
    editable = EDITABLE_FILES if example else tuple(dict.fromkeys(edit_files))
    readable = READABLE_FILES if example else tuple(dict.fromkeys((*editable, *read_files)))
    git = git_command()
    env = process_environment()
    prepare_upstream()

    output_dir.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="develop-", dir=output_dir.resolve()))
    repo = run_dir / "project"
    task_id = uuid4().hex
    tracker = TaskTracker.create(
        run_dir / "task.json", task_id=task_id, request=brief.plan.request, steps=brief.plan.steps,
    )

    with tracker.step("review_context"):
        repo.mkdir()
        if example:
            create_csv_example(repo)
            tracked_files = READABLE_FILES
            context = collect_context(repo)
        else:
            original = source_repo.resolve(strict=True)
            if not original.is_dir():
                raise NotADirectoryError(original)
            tracked_files = _snapshot_sources(original, repo, readable, read_files)
            context = collect_context(original)
        environment = DevelopmentEnvironment(
            repo, readable_files=readable, editable_files=editable, regression_file=regression_file,
        )
        _write_json(run_dir / "requirements.json", {"task_id": task_id, **brief_data})
        _write_json(run_dir / "context.json", {
            "task_id": task_id,
            "scoped_files": [{"path": path, "editable": path in editable, "exists": path in tracked_files} for path in readable],
            "repository_context": context.snapshot(),
        })
    tracker.update("review_context", "completed", evidence="requirements.json and context.json")

    with tracker.step("establish_baseline"):
        initialize_git(repo, tracked_files, git, env)
        if example:
            baseline = verify_csv_example(repo)
        elif baseline_verifier is not None:
            baseline = baseline_verifier(repo)
        else:
            baseline = {"status": "not_run", "reason": "Source snapshot only."}
        if example and (baseline["status"] != "failed" or baseline["returncode"] != 1):
            raise RuntimeError("The original CSV fixture did not show the expected feature failures.")
        _write_json(run_dir / "baseline.json", baseline)
        if regression_file is not None and (
            baseline["status"] not in {"failed", "expected_failures"} or baseline["returncode"] != 1
        ):
            raise RuntimeError(f"The baseline did not reproduce a test failure. See {run_dir / 'baseline.json'}.")
    tracker.update("establish_baseline", "completed", evidence="Git source snapshot and baseline.json")

    with tracker.step("implement"):
        if live:
            model = build_live_model(LiveModelSettings.from_env(), max_tokens=2048, file_tools=True)
        else:
            model = build_mock_model(csv_mock_commands())
        result = run_agent(
            task=_agent_task(brief_data, context.render(), baseline, regression_file),
            model=model,
            environment=environment,
            model_source="live" if live else "mock",
            execution_backend="scoped-development-copy",
            trajectory_path=run_dir / "trajectory.json",
            task_id=task_id,
            step_limit=step_limit,
            wall_time_limit_seconds=240 if baseline_verifier is not None else 120,
        )
        changed_files = environment.changed_files
        added_files = [path for path in changed_files if path not in tracked_files]
        if added_files:
            run_command(git + ["add", "--intent-to-add", "--", *added_files], repo, env, check=True)
        diff = run_command(git + ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "HEAD"], repo, env, check=True)
        diff_path = run_dir / "changes.patch"
        diff_path.write_text(diff.stdout, encoding="utf-8", newline="\n")
        submission_problem = environment.submission_problem(changed_files)
        submitted_patch = result.exit_status == "Submitted" and submission_problem is None and bool(diff.stdout)
    submission_note = submission_problem or f"Agent exit {result.exit_status}; see changes.patch."
    tracker.update("implement", "completed" if submitted_patch else "failed", evidence=submission_note)

    verification = {"status": "not_run", "reason": "See the implementation step for the incomplete submission."}
    if submitted_patch and example:
        with tracker.step("verify"):
            verification = verify_csv_example(repo)
        if verification["status"] == "needs_review":
            tracker.update("verify", "skipped", evidence="The generated Python candidate requires review before execution.")
        else:
            tracker.update("verify", "completed" if verification["status"] == "passed" else "failed", evidence="See the independent CSV tests in evidence.json.")
    else:
        if submitted_patch:
            verification = {"status": "needs_review", "reason": "Review the candidate before running project code or tests."}
        tracker.update("verify", "skipped", evidence=verification["reason"])

    status = "failed"
    if verification["status"] == "passed":
        status = "verified"
    elif verification["status"] == "needs_review":
        status = "candidate"
    evidence = {
        "task_id": task_id,
        "run_dir": str(run_dir),
        "status": status,
        "model_source": result.model_source,
        "mode": "bug_fix" if regression_file is not None else "development",
        "regression_file": regression_file,
        "usage": result.usage,
        "agent_exit_status": result.exit_status,
        "changed_files": list(changed_files),
        "baseline": baseline,
        "verification": verification,
        "diff_path": str(diff_path),
        "trajectory_path": str(result.trajectory_path),
    }
    _write_json(run_dir / "evidence.json", evidence)
    return evidence


def _snapshot_sources(original: Path, copy: Path, files: tuple[str, ...], required: tuple[str, ...]) -> tuple[str, ...]:
    existing = []
    for relative in files:
        source = resolve_project_file(original, relative)
        target = resolve_project_file(copy, relative)
        if source.suffix != ".py":
            raise ValueError("Select Python source files with repository-relative .py paths.")
        if not source.is_file():
            if relative in required:
                raise FileNotFoundError(relative)
            continue
        with source.open("rb") as file:
            data = file.read(MAX_SCOPED_FILE_BYTES + 1)
        if len(data) > MAX_SCOPED_FILE_BYTES:
            raise ValueError(f"Selected source is too large: {relative}")
        data.decode("utf-8")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        existing.append(relative)
    if not existing:
        raise ValueError("Select at least one existing Python source file to establish the baseline.")
    return tuple(existing)


def _agent_task(brief: dict, context: str, baseline: dict, regression_file: str | None) -> str:
    criteria = "\n".join(f"- {criterion['expected']}" for criterion in brief["acceptance_criteria"])
    repair = ""
    if regression_file is not None:
        failed = [case["id"] for case in baseline.get("cases", ()) if case["status"] == "failed"]
        failures = "\n".join(f"- {case_id}" for case_id in failed[:12])
        repair = (
            f"Fix the reproduced bug and write a new pytest regression module at {regression_file}. "
            "Use replace_text for existing production files. "
            "Use public behavior in the regression. It should fail on the original code and pass after the repair. "
            "Leave existing tests intact. Submit both the source fix and the regression test. "
            f"The baseline reported {len(failed)} failing tests.\n{failures}\n\n"
        )
    return (
        "Implement the requested change in the approved repository copy. Preserve existing public behavior "
        "that the request does not change. Use exactly one file tool per response. Use search_files to locate "
        "symbols with literal queries and read_lines to inspect the relevant code and tests. Use replace_text to edit an exact "
        "unique snippet, including its indentation, or write_file to create a short new file. Check each tool "
        "result, inspect your changes, and call submit_patch when done. "
        "Tests run independently after review.\n\n"
        f"{repair}"
        f"Request:\n{brief['request']}\n\nAcceptance criteria:\n{criteria}\n\n"
        f"Repository context (style and project details only):\n{context}"
    )


def _write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path(".repodev/develop"))
    parser.add_argument("--live", action="store_true", help="Use the configured provider instead of the fixture model")
    parser.add_argument("--repo", type=Path, help="Scope to selected Python files of a dedicated project copy")
    parser.add_argument("--task", help="Feature request for the selected repository")
    parser.add_argument("--edit-file", action="append", default=[], help="Repository-relative .py path allowed for edits")
    parser.add_argument("--read-file", action="append", default=[], help="Additional existing .py path for context")
    args = parser.parse_args()
    try:
        evidence = run_development(
            args.output_dir, live=args.live, source_repo=args.repo, request=args.task,
            edit_files=tuple(args.edit_file), read_files=tuple(args.read_file),
        )
    except (ConfigurationError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Development run could not complete ({type(error).__name__}).", file=sys.stderr)
        return 1
    print(f"Development {evidence['status']}. Evidence at {Path(evidence['run_dir']) / 'evidence.json'}")
    return 1 if evidence["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
