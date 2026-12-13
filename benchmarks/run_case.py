"""Run RepoDev-Agent on a pinned case and verify a separately reviewed patch."""

import argparse
import hashlib
import io
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from repodev.config import ConfigurationError
from repodev.execution.development_environment import resolve_project_file
from repodev.execution.local import git_command, process_environment, run_command
from repodev.execution.test_runner import run_pytest, run_test_command
from repodev.workflow.develop import run_development
from repodev.workflow.fix import run_bugfix


_CLICK_REGRESSION = "tests/test_repodev_stdin_regression.py"


@dataclass(frozen=True)
class Case:
    package: str
    commit: str
    archive_sha256: str
    tests: int
    baseline_failures: frozenset[str]
    request: str


CASES = {
    "packaging-885": Case(
        "packaging", "d8e3b31b734926ebbcaff654279f6855a73e052f",
        "fb0994c19b71cf31bbe2d2a729878143eb2b4f3360d4ca0884c72fe494e783a4", 5,
        frozenset({
            "PackagingMarkersAcceptance.test_dependency_group_normalization_and_negation",
            "PackagingMarkersAcceptance.test_extras_uses_set_membership",
            "PackagingMarkersAcceptance.test_unspecified_lock_file_sets_are_empty",
        }),
        'Add PEP 751 lock-file marker support through the public Marker API. Parse extras and '
        'dependency_groups as recognized marker variable names before evaluation. '
        'Support Marker.evaluate(environment=None, context="lock_file") and evaluate in and not in '
        'against sets of zero, one, or multiple package-style names with normalization. Both variables '
        'default to empty sets in lock-file context. Preserve the default evaluation context, the '
        'singular extra marker, and rejection of unknown marker names.',
    ),
    "click-2939": Case(
        "click", "fd183b2ced1cb5857784fe7fb22f4982f671f098",
        "1b73bf8ab2be7e6a56877e07db0b035dc24a72c43040c8d76d00a374ae5183de", 4,
        frozenset({
            "ClickStdinAcceptance.test_copies_multiple_lines_from_stdin",
            "ClickStdinAcceptance.test_empty_stdin_exits_successfully",
        }),
        'A command using click.File("r") with "-" exits with Aborted! after iterating simulated stdin in '
        'CliRunner, even when it has copied all the lines. Reproduce with a command that iterates its file '
        'argument and CliRunner.invoke using input="first\\nlast" or empty input. Both should succeed. '
        'Trace simulated input iteration and compare its EOF behavior with the visible and hidden prompt paths. '
        'Keep normal file reads working and keep both interactive prompt modes aborting on exhausted input. '
        'Implement the production fix before writing the requested regression tests.',
    ),
}


def _extract_baseline(case: Case, archive_path: Path, destination: Path) -> Path:
    data = archive_path.read_bytes()
    if hashlib.sha256(data).hexdigest() != case.archive_sha256:
        raise ValueError(f"Expected the pinned {case.package} baseline archive for {case.commit}.")
    with ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(destination)
    checkout, = destination.iterdir()
    return checkout


def _acceptance(case_id: str, checkout: Path, *, baseline: bool = False) -> dict:
    case = CASES[case_id]
    script = Path(__file__).with_name("acceptance.py").resolve()
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(script), case_id, str(checkout.resolve())]
    result = run_test_command(command, checkout, report_format="json")
    counts = result["counts"]
    status = result["status"]
    if status in {"passed", "failed"}:
        if counts["passed"] + counts["failed"] != case.tests or counts["total"] != case.tests:
            status = "error"
        elif baseline and status == "failed" and result["returncode"] == 1:
            failed_ids = {item["id"] for item in result["cases"] if item["status"] == "failed"}
            if failed_ids == case.baseline_failures and counts["failed"] == len(case.baseline_failures):
                status = "expected_failures"
    return {**result, "case": case_id, "baseline_commit": case.commit, "status": status}


def _run_case(case_id: str, archive: Path, output_dir: Path) -> dict:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    case = CASES[case_id]

    def verify_baseline(repo: Path) -> dict:
        result = _acceptance(case_id, repo, baseline=True)
        if result["status"] != "expected_failures":
            report = repo.parent / "baseline.json"
            report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            raise RuntimeError(f"The {case_id} baseline did not reproduce the expected failures. See {report}.")
        return result

    with TemporaryDirectory(prefix="base-", dir=output_dir) as temp:
        checkout = _extract_baseline(case, archive, Path(temp))
        options = dict(
            source_repo=checkout, request=case.request,
            edit_files=_python_files(checkout, "src"), read_files=_python_files(checkout, "tests"),
            baseline_verifier=verify_baseline, step_limit=35,
        )
        if case_id == "click-2939":
            return run_bugfix(output_dir, regression_file=_CLICK_REGRESSION, **options)
        return run_development(output_dir, live=True, **options)


def _python_files(checkout: Path, directory: str) -> tuple[str, ...]:
    return tuple(sorted(path.relative_to(checkout).as_posix() for path in (checkout / directory).rglob("*.py")))


def _verify_generated_regression(
    case: Case, archive: Path, pristine_dir: Path, repaired: Path, regression_file: str,
) -> dict:
    generated = resolve_project_file(repaired, regression_file).read_bytes()
    pristine = _extract_baseline(case, archive, pristine_dir)
    original_test = resolve_project_file(pristine, regression_file)
    with original_test.open("xb") as file:
        file.write(generated)

    before = run_pytest(pristine, (regression_file,), python_paths=("src",))
    after = run_pytest(repaired, (regression_file,), python_paths=("src",))
    failing = {item["id"] for item in before["cases"] if item["status"] == "failed"}
    has_assertion_failure = any(
        item["status"] == "failed"
        and (item["message"].startswith("assert ") or "AssertionError" in item["message"])
        for item in before["cases"]
    )
    passing = {item["id"] for item in after["cases"] if item["status"] == "passed"}
    passed = (
        before["status"] == "failed" and has_assertion_failure
        and after["status"] == "passed" and after["counts"]["passed"] == after["counts"]["total"]
        and failing <= passing
    )
    return {"status": "passed" if passed else "failed", "file": regression_file, "before": before, "after": after}


def _verify_patch(case_id: str, archive: Path, run_dir: Path, reviewed_digest: str) -> dict:
    case = CASES[case_id]
    run_dir = run_dir.resolve(strict=True)
    candidate = json.loads((run_dir / "evidence.json").read_text(encoding="utf-8"))
    if candidate["status"] != "candidate" or candidate["baseline"].get("case") != case_id:
        raise ValueError("The run did not submit a candidate for this case.")
    regression_file = candidate.get("regression_file")
    if regression_file is not None and (case_id != "click-2939" or regression_file != _CLICK_REGRESSION):
        raise ValueError("The candidate references an unexpected regression test path.")
    if candidate.get("mode") == "bug_fix" and regression_file is None:
        raise ValueError("The bug-fix candidate did not record a generated regression test.")
    patch = (run_dir / "changes.patch").read_bytes()
    if hashlib.sha256(patch).hexdigest() != reviewed_digest.lower():
        raise ValueError("The patch does not match the reviewed SHA-256.")

    with TemporaryDirectory(prefix="verify-", dir=run_dir) as temp:
        root = Path(temp)
        source = root / "checkout"
        checkout = _extract_baseline(case, archive, source)
        approved_patch = root / "reviewed.patch"
        approved_patch.write_bytes(patch)
        git = git_command()
        env = process_environment()
        run_command(git + ["init", "-q", "--template="], checkout, env, check=True)
        run_command(git + ["apply", "--check", "--", str(approved_patch)], checkout, env, check=True)
        run_command(git + ["apply", "--", str(approved_patch)], checkout, env, check=True)
        verification = _acceptance(case_id, checkout)
        generated_regression = None
        if regression_file is not None:
            generated_regression = _verify_generated_regression(case, archive, root / "pristine", checkout, regression_file)

    result = {
        "task_id": candidate["task_id"], "model_source": candidate["model_source"],
        "reviewed_patch_sha256": reviewed_digest.lower(), "verification": verification,
    }
    if generated_regression is not None:
        result["generated_regression"] = generated_regression
        result["status"] = (
            "passed" if verification["status"] == generated_regression["status"] == "passed" else "failed"
        )
    (run_dir / "reviewed-verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Verify the baseline and generate a live candidate")
    verify = commands.add_parser("verify", help="Verify a reviewed patch in a fresh baseline checkout")
    for command in (run, verify):
        command.add_argument("case", choices=CASES)
        command.add_argument("--archive", type=Path, required=True, help="Path to the pinned baseline archive")
    run.add_argument("--output-dir", type=Path, default=Path(".repodev/swe-runs"))
    verify.add_argument("--run-dir", type=Path, required=True)
    verify.add_argument("--reviewed-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.command == "run":
            result = _run_case(args.case, args.archive, args.output_dir)
            print(f"{args.case}: {result['status']} ({result['agent_exit_status']}). "
                  f"Evidence: {Path(result['run_dir']) / 'evidence.json'}")
            return 0 if result["status"] == "candidate" else 1
        result = _verify_patch(args.case, args.archive, args.run_dir, args.reviewed_sha256)
        independent_status = result["verification"]["status"]
        status = result.get("status", independent_status)
        regression = result.get("generated_regression")
        regression_summary = ""
        if regression is not None:
            regression_summary = f" Independent acceptance: {independent_status}. Generated regression: {regression['status']}."
        print(f"{args.case}: {status}.{regression_summary} Evidence: {args.run_dir / 'reviewed-verification.json'}")
        return 0 if status == "passed" else 1
    except (ConfigurationError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f"Case run stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
