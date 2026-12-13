"""Run a trusted test command and collect its structured case results."""

import json
import math
import shlex
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from time import perf_counter
from typing import Literal, TypedDict
from xml.etree import ElementTree

from repodev.execution.local import process_environment


CaseStatus = Literal["passed", "failed", "error", "skipped"]
RunStatus = Literal["passed", "failed", "error", "no_tests", "timeout"]
ReportFormat = Literal["json", "junit"]
_OUTCOMES: tuple[CaseStatus, ...] = ("passed", "skipped", "failed", "error")
_OUTPUT_LIMIT_BYTES = 256 * 1024


class TestCaseResult(TypedDict):
    id: str
    status: CaseStatus
    message: str


class TestReport(TypedDict):
    status: RunStatus
    returncode: int | None
    duration_seconds: float
    output: str
    cases: list[TestCaseResult]
    counts: dict[str, int]
    diagnostic: str | None


def run_pytest(
    checkout: Path, paths: Sequence[str] = (), *, python_paths: Sequence[str] = (), timeout_seconds: float = 15,
) -> TestReport:
    """Run pytest with its JUnit reporter using the current interpreter."""
    command = [
        sys.executable, "-B", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "--rootdir=.", "--confcutdir=.",
    ]
    if python_paths:
        resolved_paths = [str((checkout / path).resolve()) for path in python_paths]
        command.extend(("-o", f"pythonpath={shlex.join(resolved_paths)}"))
    command.extend(paths)
    return run_test_command(command, checkout, report_format="junit", timeout_seconds=timeout_seconds)


def run_test_command(
    command: Sequence[str], checkout: Path, *, report_format: ReportFormat, timeout_seconds: float = 15,
) -> TestReport:
    """Run an application-owned command that writes JUnit XML or a JSON cases list."""
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("The test timeout must be a positive finite number of seconds.")

    started = perf_counter()
    with TemporaryDirectory(prefix="repodev-tests-") as temp, TemporaryFile() as log:
        directory = Path(temp)
        if report_format == "junit":
            report = directory / "results.xml"
            args = [*command, f"--junitxml={report}"]
            read_report = _read_junit
        elif report_format == "json":
            report = directory / "results.json"
            args = [*command, "--report-json", str(report)]
            read_report = _read_json
        else:
            raise ValueError(f"Unsupported test report format: {report_format}.")

        cases = []
        returncode = None
        diagnostic = None
        try:
            result = subprocess.run(
                args, cwd=checkout, env=process_environment(), stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, timeout=timeout_seconds, check=False,
            )
        except subprocess.TimeoutExpired:
            status = "timeout"
            diagnostic = f"Test execution exceeded {timeout_seconds:g} seconds."
        except OSError as error:
            status = "error"
            diagnostic = str(error)
        else:
            returncode = result.returncode
            try:
                cases = read_report(report)
            except (OSError, ValueError, ElementTree.ParseError) as error:
                status = "error"
                diagnostic = f"Could not read the test report: {error}"
            else:
                status = _run_status(returncode, cases, report_format)

        log.seek(0)
        raw_output = log.read(_OUTPUT_LIMIT_BYTES + 1)
        output = raw_output[:_OUTPUT_LIMIT_BYTES].decode("utf-8", errors="replace")
        if len(raw_output) > _OUTPUT_LIMIT_BYTES:
            output += "\n[Additional test output truncated.]\n"

    counts = {outcome: 0 for outcome in _OUTCOMES}
    for case in cases:
        counts[case["status"]] += 1
    return {
        "status": status, "returncode": returncode, "duration_seconds": perf_counter() - started,
        "output": output, "cases": cases, "counts": {"total": len(cases), **counts}, "diagnostic": diagnostic,
    }


def _run_status(returncode: int, cases: list[TestCaseResult], report_format: ReportFormat) -> RunStatus:
    outcomes = {case["status"] for case in cases}
    if returncode == 0 and outcomes <= {"passed", "skipped"}:
        return "passed" if "passed" in outcomes else "no_tests"
    if returncode == 1 and "failed" in outcomes and "error" not in outcomes:
        return "failed"
    if report_format == "junit" and returncode == 5 and not cases:
        return "no_tests"
    return "error"


def _read_junit(path: Path) -> list[TestCaseResult]:
    root = ElementTree.parse(path).getroot()
    if root.tag not in {"testsuites", "testsuite"}:
        raise ValueError("Expected a JUnit testsuite or testsuites element.")
    cases: dict[str, TestCaseResult] = {}
    for test in root.iter("testcase"):
        name = test.attrib.get("name")
        if not name:
            raise ValueError("A JUnit test case is missing its name.")
        class_name = test.attrib.get("classname")
        case_id = f"{class_name}::{name}" if class_name else name
        status: CaseStatus = "passed"
        message = ""
        for tag, outcome in (("error", "error"), ("failure", "failed"), ("skipped", "skipped")):
            detail = test.find(tag)
            if detail is not None:
                status = outcome
                message = detail.get("message") or detail.text or ""
                break
        # Pytest can emit a second record for a teardown error on the same test.
        entry = cases.setdefault(case_id, {"id": case_id, "status": status, "message": ""})
        if _OUTCOMES.index(status) > _OUTCOMES.index(entry["status"]):
            entry["status"] = status
        if message:
            entry["message"] = "\n".join(filter(None, (entry["message"], message)))
    return list(cases.values())


def _read_json(path: Path) -> list[TestCaseResult]:
    report = json.loads(path.read_text(encoding="utf-8"))
    cases = report.get("cases") if isinstance(report, dict) else None
    if not isinstance(cases, list):
        raise ValueError("Expected a JSON object containing a cases list.")
    results = []
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Expected a test case object.")
        case_id, status, message = case.get("id"), case.get("status"), case.get("message")
        if not isinstance(case_id, str) or not case_id or status not in _OUTCOMES or not isinstance(message, str):
            raise ValueError("Each test case must provide an identifier, status and message.")
        results.append({"id": case_id, "status": status, "message": message})
    return results
