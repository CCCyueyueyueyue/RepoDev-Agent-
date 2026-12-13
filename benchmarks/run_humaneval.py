"""Generate and independently score one completion per selected HumanEval task."""

import argparse
import gzip
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from repodev.agent.miniswe_adapter import build_live_model, run_agent
from repodev.config import LiveModelSettings
from repodev.execution.development_environment import DevelopmentEnvironment
from repodev.execution.test_runner import run_pytest


DATA_REVISION = "6d43fb980f9fee3c892a914eda09951f772ad10d"
DATA_SHA256 = "b796127e635a67f93fb35c04f4cb03cf06f38c8072ee7cee8833d7bee06979ef"
DEFAULT_TASK_IDS = tuple(f"HumanEval/{index}" for index in range(5))


@dataclass(frozen=True)
class Problem:
    task_id: str
    prompt: str
    entry_point: str
    test: str
    canonical_solution: str


def read_problems(
    path: Path, task_ids: Sequence[str], *, expected_sha256: str = DATA_SHA256,
) -> list[Problem]:
    selected = set(task_ids)
    if not selected or len(selected) != len(task_ids):
        raise ValueError("Select a nonempty list of distinct HumanEval task IDs.")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256.lower():
        raise ValueError("The dataset SHA-256 does not match the pinned HumanEval download.")

    problems = {}
    for line in gzip.decompress(data).splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        task_id = record["task_id"]
        if task_id not in selected:
            continue
        if task_id in problems:
            raise ValueError(f"Duplicate HumanEval task ID in dataset: {task_id}.")
        problems[task_id] = Problem(task_id, record["prompt"], record["entry_point"], record["test"], record["canonical_solution"])
    if missing := selected - problems.keys():
        raise ValueError(f"Unknown HumanEval task IDs: {', '.join(sorted(missing))}.")
    return [problems[task_id] for task_id in task_ids]


def _continuation_only(prompt: str, submitted: str) -> str:
    # Some providers echo the prompt without its initial blank lines.
    prompt_body = prompt.lstrip("\n")
    submitted_body = submitted.lstrip("\n")
    if submitted_body.startswith(prompt_body):
        return submitted_body.removeprefix(prompt_body)
    return submitted


def generate_samples(problems: Sequence[Problem], output_dir: Path) -> dict:
    settings = LiveModelSettings.from_env()
    output_dir.mkdir(parents=True, exist_ok=False)
    output_dir = output_dir.resolve()
    results = []
    samples_path = output_dir / "samples.jsonl"
    completion_file = "completion.py"
    with samples_path.open("x", encoding="utf-8", newline="\n") as samples:
        for index, problem in enumerate(problems):
            workspace = output_dir / f"task-{index:03d}"
            workspace.mkdir()
            environment = DevelopmentEnvironment(
                workspace, readable_files=(completion_file,), editable_files=(completion_file,),
            )
            task = (
                "Complete the Python function below. Write only the Python continuation to completion.py, "
                "including its indentation. Do not repeat any part of the prompt and do not include Markdown fences. "
                "Use write_file and then submit_patch.\n\n"
                f"{problem.prompt}"
            )
            result = run_agent(
                task=task, model=build_live_model(settings, max_tokens=1024, file_tools=True),
                environment=environment, model_source="live", execution_backend="humaneval-completion",
                trajectory_path=workspace / "trajectory.json", step_limit=5, wall_time_limit_seconds=60,
            )
            captured = result.exit_status == "Submitted" and bool(environment.changed_files)
            if captured:
                submitted = (workspace / completion_file).read_text(encoding="utf-8")
                completion = _continuation_only(problem.prompt, submitted)
                captured = bool(completion.strip())
                if captured:
                    sample = {"task_id": problem.task_id, "completion": completion}
                    samples.write(json.dumps(sample, ensure_ascii=False) + "\n")
                    samples.flush()
            results.append({
                "task_id": problem.task_id, "agent_exit_status": result.exit_status, "captured": captured,
                "usage": result.usage, "trajectory": str(result.trajectory_path),
            })

    report = {
        "dataset_revision": DATA_REVISION, "model_source": "live", "model_name": settings.model_name,
        "task_ids": [problem.task_id for problem in problems],
        "samples_generated": sum(item["captured"] for item in results),
        "samples_path": str(samples_path), "samples_sha256": hashlib.sha256(samples_path.read_bytes()).hexdigest(),
        "results": results,
    }
    _write_report(output_dir / "generation.json", report)
    return report


def _read_reviewed_samples(path: Path, reviewed_sha256: str) -> dict[str, str]:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != reviewed_sha256.lower():
        raise ValueError("The samples file does not match the reviewed SHA-256.")
    samples = {}
    for line in data.splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if not isinstance(record, dict):
            raise ValueError("Each sample must be a JSON object with task_id and completion strings.")
        task_id, completion = record.get("task_id"), record.get("completion")
        if not isinstance(task_id, str) or not isinstance(completion, str) or task_id in samples:
            raise ValueError("Each task must have at most one sample with a task_id and a completion string.")
        samples[task_id] = completion
    return samples


def score_samples(
    problems: Sequence[Problem], completions: Mapping[str, str], *, timeout_seconds: float = 10,
) -> dict:
    """Check already reviewed completions against the upstream test for each task."""
    selected = {problem.task_id for problem in problems}
    if not selected or len(selected) != len(problems):
        raise ValueError("Scoring requires distinct selected HumanEval tasks.")
    if unknown := completions.keys() - selected:
        raise ValueError(f"Samples contain unselected tasks: {', '.join(sorted(unknown))}.")

    results = []
    for problem in problems:
        if problem.task_id not in completions:
            results.append({"task_id": problem.task_id, "status": "missing"})
            continue
        source = "\n".join((
            problem.prompt + completions[problem.task_id], problem.test, f"check({problem.entry_point})",
        ))
        with TemporaryDirectory(prefix="repodev-humaneval-") as temp:
            checkout = Path(temp)
            harness = f"def test_completion():\n    exec(compile({source!r}, 'humaneval_sample.py', 'exec'), {{}})\n"
            (checkout / "test_completion.py").write_text(harness, encoding="utf-8")
            result = run_pytest(checkout, ("test_completion.py",), timeout_seconds=timeout_seconds)
        status = result["status"] if result["status"] != "no_tests" else "error"
        results.append({"task_id": problem.task_id, **result, "status": status})

    outcomes = [result["status"] for result in results]
    passed = outcomes.count("passed")
    errors, missing = outcomes.count("error"), outcomes.count("missing")
    return {
        "task_count": len(problems), "passed": passed, "failed": outcomes.count("failed"),
        "timed_out": outcomes.count("timeout"), "errors": errors, "missing": missing,
        "pass@1": None if errors or missing else passed / len(problems), "results": results,
    }


def _write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="Generate live samples without executing them")
    score = commands.add_parser("score", help="Score samples matching a reviewed SHA-256")
    reference = commands.add_parser("reference", help="Validate the runner with upstream reference solutions")
    for command in (generate, score, reference):
        command.add_argument("--data", type=Path, required=True, help="Pinned original HumanEval.jsonl.gz")
        command.add_argument("--task-id", action="append", help="Repeat to select tasks. Default: HumanEval/0 to /4")
    generate.add_argument("--output-dir", type=Path, required=True)
    score.add_argument("--samples", type=Path, required=True)
    score.add_argument("--reviewed-sha256", required=True)
    for command in (score, reference):
        command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    try:
        problems = read_problems(args.data, args.task_id or DEFAULT_TASK_IDS)
        if args.command == "generate":
            report = generate_samples(problems, args.output_dir)
            generated = report["samples_generated"]
            print(f"HumanEval generated {generated}/{len(problems)} samples. See {args.output_dir / 'generation.json'}.")
            return 0 if generated == len(problems) else 1

        if args.command == "reference":
            completions = {problem.task_id: problem.canonical_solution for problem in problems}
        else:
            completions = _read_reviewed_samples(args.samples, args.reviewed_sha256)
        report = score_samples(problems, completions)
        report["dataset_revision"] = DATA_REVISION
        report["task_ids"] = [problem.task_id for problem in problems]
        report["sample_source"] = "upstream-reference" if args.command == "reference" else "reviewed-samples"
        if args.command == "reference":
            del report["pass@1"]
        else:
            report["reviewed_samples_sha256"] = args.reviewed_sha256.lower()
        _write_report(args.output, report)
        print(f"HumanEval {args.command}: {report['passed']}/{report['task_count']} passed. See {args.output}.")
        if args.command == "reference":
            return 0 if report["passed"] == report["task_count"] else 1
        return 0 if report["pass@1"] is not None else 1
    except (OSError, ValueError) as error:
        print(f"HumanEval run stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
