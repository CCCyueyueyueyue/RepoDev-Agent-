import gzip
import hashlib
import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def humaneval(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    return importlib.import_module("benchmarks.run_humaneval")


def _problem(task_id):
    return {
        "task_id": task_id,
        "prompt": 'def increment(value):\n    """Return the next integer."""\n',
        "entry_point": "increment",
        "test": "def check(candidate):\n    assert candidate(2) == 3\n    assert candidate(-1) == 0\n",
        "canonical_solution": "    return value + 1\n",
    }


def _write_dataset(tmp_path):
    dataset = tmp_path / "HumanEval.jsonl.gz"
    content = "".join(json.dumps(_problem(task_id)) + "\n" for task_id in ("HumanEval/0", "HumanEval/2"))
    data = gzip.compress(content.encode("utf-8"), mtime=0)
    dataset.write_bytes(data)
    return dataset, hashlib.sha256(data).hexdigest()


def test_dataset_selects_task_ids_in_requested_order(humaneval, tmp_path):
    dataset, digest = _write_dataset(tmp_path)
    selected = humaneval.read_problems(dataset, ["HumanEval/2", "HumanEval/0"], expected_sha256=digest)

    assert [problem.task_id for problem in selected] == ["HumanEval/2", "HumanEval/0"]
    assert selected[0].entry_point == "increment"
    assert selected[0].canonical_solution == "    return value + 1\n"


@pytest.mark.parametrize("task_ids", [["HumanEval/1"], ["HumanEval/0", "HumanEval/0"]])
def test_dataset_rejects_unknown_or_duplicate_task_ids(humaneval, tmp_path, task_ids):
    dataset, digest = _write_dataset(tmp_path)

    with pytest.raises(ValueError):
        humaneval.read_problems(dataset, task_ids, expected_sha256=digest)


def test_dataset_rejects_unpinned_bytes(humaneval, tmp_path):
    dataset, _ = _write_dataset(tmp_path)

    with pytest.raises(ValueError):
        humaneval.read_problems(dataset, ["HumanEval/0"], expected_sha256="0" * 64)


def test_score_uses_official_check_function_on_completions(humaneval):
    problems = [humaneval.Problem(**_problem(task_id)) for task_id in ("HumanEval/0", "HumanEval/2")]
    report = humaneval.score_samples(problems, {
        "HumanEval/0": problems[0].canonical_solution,
        "HumanEval/2": "    return value\n",
    })

    assert report["task_count"] == 2
    assert report["passed"] == 1
    assert report["failed"] == 1
    assert report["pass@1"] == 0.5
    assert [(case["task_id"], case["status"]) for case in report["results"]] == [
        ("HumanEval/0", "passed"), ("HumanEval/2", "failed"),
    ]


def test_partial_completions_have_no_pass_at_one(humaneval):
    problems = [humaneval.Problem(**_problem(task_id)) for task_id in ("HumanEval/0", "HumanEval/2")]
    report = humaneval.score_samples(problems, {"HumanEval/0": problems[0].canonical_solution})

    assert report["task_count"] == 2
    assert report["passed"] == 1
    assert report["missing"] == 1
    assert report["pass@1"] is None


@pytest.mark.parametrize("echo_prompt", ["none", "verbatim", "without_initial_blank_lines"])
def test_generation_keeps_reference_and_checks_out_of_model_prompt(humaneval, monkeypatch, tmp_path, echo_prompt):
    problem_data = _problem("HumanEval/0")
    problem_data["prompt"] = "\n\n" + problem_data["prompt"]
    problem = humaneval.Problem(**problem_data)
    completion = "    return value + 2\n\nraise AssertionError('generation executed the sample')\n"
    prefix = {"none": "", "verbatim": problem.prompt, "without_initial_blank_lines": problem.prompt.lstrip("\n")}[echo_prompt]
    settings = SimpleNamespace(model_name="test/model")
    model = object()

    def build_model(config, **kwargs):
        assert config is settings and kwargs["file_tools"] is True
        return model

    def submit_completion(*, task, environment, trajectory_path, **kwargs):
        assert kwargs["model"] is model
        assert problem.prompt in task
        assert problem.canonical_solution not in task and problem.test not in task
        response = environment.execute({"command": json.dumps({
            "op": "write", "path": "completion.py", "content": prefix + completion,
        })})
        assert response["returncode"] == 0
        trajectory_path.write_text("{}", encoding="utf-8")
        return SimpleNamespace(exit_status="Submitted", usage={}, trajectory_path=trajectory_path)

    monkeypatch.setattr(humaneval.LiveModelSettings, "from_env", lambda: settings)
    monkeypatch.setattr(humaneval, "build_live_model", build_model)
    monkeypatch.setattr(humaneval, "run_agent", submit_completion)
    monkeypatch.setattr(humaneval, "run_pytest", lambda *args, **kwargs: pytest.fail("Generation ran tests."))

    run_dir = tmp_path / "run"
    report = humaneval.generate_samples([problem], run_dir)

    data = (run_dir / "samples.jsonl").read_bytes()
    assert [json.loads(line) for line in data.splitlines()] == [
        {"task_id": "HumanEval/0", "completion": completion},
    ]
    assert report["samples_generated"] == 1
    assert report["samples_sha256"] == hashlib.sha256(data).hexdigest()
    assert json.loads((run_dir / "generation.json").read_text(encoding="utf-8")) == report
    assert Path(report["results"][0]["trajectory"]).is_file()


def test_reviewed_samples_require_matching_digest(humaneval, tmp_path):
    samples = tmp_path / "samples.jsonl"
    samples.write_text('{"task_id":"HumanEval/0","completion":"    return value + 1\\n"}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="reviewed SHA-256"):
        humaneval._read_reviewed_samples(samples, "0" * 64)

    review_hash = hashlib.sha256(samples.read_bytes()).hexdigest()
    assert humaneval._read_reviewed_samples(samples, review_hash) == {"HumanEval/0": "    return value + 1\n"}
