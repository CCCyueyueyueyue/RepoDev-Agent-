import json
from pathlib import Path

import pytest

from repodev.agent.miniswe_adapter import build_mock_model
from repodev.config import LiveModelSettings
from repodev.tracking.task_tracker import TaskTracker
from repodev.workflow import develop, fix


_BROKEN = "def normalize(value):\n    return value\n"
_FIXED = "def normalize(value):\n    return value.strip()\n"
_REGRESSION = "tests/test_repodev_regression.py"
_BASELINE_TEST = "tests/test_existing.py"
_DIAGNOSTIC = "private baseline assertion detail"


@pytest.fixture
def checkout(tmp_path):
    repo = tmp_path / "original"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "sample.py").write_text(_BROKEN, encoding="utf-8")
    (repo / _BASELINE_TEST).write_text(
        "from sample import normalize\n\n"
        "def test_existing_input():\n"
        f"    assert normalize('  value  ') == 'value', {_DIAGNOSTIC!r}\n",
        encoding="utf-8",
    )
    (repo / ".env").write_text("PRIVATE_REPOSITORY_VALUE=private\n", encoding="utf-8")
    return repo


def test_bugfix_reproduces_then_defers_generated_repair_and_test(tmp_path, checkout, monkeypatch):
    regression_code = (
        "from sample import normalize\n\n"
        "def test_preserves_internal_whitespace():\n"
        "    assert normalize('  a b  ') == 'a b'\n"
    )
    _use_scripted_provider(monkeypatch, (
        {"op": "read", "path": "src/sample.py"},
        {"op": "write", "path": "src/sample.py", "content": _FIXED},
        {"op": "write", "path": _REGRESSION, "content": regression_code},
        {"op": "submit"},
        {"op": "replace", "path": "src/sample.py", "old": _BROKEN, "new": _FIXED},
        {"op": "submit"},
    ))
    real_run_pytest = fix.run_pytest
    test_invocations = []

    def record_test_invocation(repo, paths, **kwargs):
        test_invocations.append((repo, paths))
        assert not (repo / _REGRESSION).exists()
        assert (repo / "src" / "sample.py").read_text(encoding="utf-8") == _BROKEN
        return real_run_pytest(repo, paths, **kwargs)

    monkeypatch.setattr(fix, "run_pytest", record_test_invocation)
    evidence = _run_fix(tmp_path, checkout)

    assert evidence["mode"] == "bug_fix"
    assert evidence["status"] == "candidate"
    assert evidence["verification"]["status"] == "needs_review"
    assert evidence["regression_file"] == _REGRESSION
    assert set(evidence["changed_files"]) == {"src/sample.py", _REGRESSION}
    run_dir = Path(evidence["run_dir"])
    assert test_invocations == [(run_dir / "project", (_BASELINE_TEST,))]
    baseline = json.loads((run_dir / "baseline.json").read_text(encoding="utf-8"))
    assert baseline["status"] == "failed" and baseline["returncode"] == 1
    failure, = baseline["cases"]
    assert failure["id"].endswith("::test_existing_input") and _DIAGNOSTIC in failure["message"]

    trajectory = json.loads(Path(evidence["trajectory_path"]).read_text(encoding="utf-8"))
    prompt = next(message["content"] for message in trajectory["messages"] if message["role"] == "user")
    assert failure["id"] in prompt and _REGRESSION in prompt and _DIAGNOSTIC not in prompt
    assert any("both a production source edit" in message["content"] for message in trajectory["messages"] if message["role"] == "tool")
    assert any("Use replace_text to edit an existing production file" in message["content"]
               for message in trajectory["messages"] if message["role"] == "tool")
    patch = (run_dir / "changes.patch").read_text(encoding="utf-8")
    assert "+    return value.strip()" in patch and "+def test_preserves_internal_whitespace():" in patch
    assert (checkout / "src" / "sample.py").read_text(encoding="utf-8") == _BROKEN
    assert not (checkout / _REGRESSION).exists()
    assert not (run_dir / "project" / ".env").exists()
    task = TaskTracker.load(run_dir / "task.json").snapshot()
    assert task["task_id"] == evidence["task_id"] == trajectory["repodev"]["task_id"]
    assert [step["status"] for step in task["steps"]] == ["completed", "completed", "completed", "skipped"]


def test_bugfix_stops_before_model_when_baseline_already_passes(tmp_path, checkout, monkeypatch):
    (checkout / "src" / "sample.py").write_text(_FIXED, encoding="utf-8")
    monkeypatch.setattr(develop, "build_live_model", lambda *args, **kwargs: pytest.fail("Model should not run."))

    with pytest.raises(RuntimeError, match="baseline did not reproduce"):
        _run_fix(tmp_path, checkout)

    baseline_file, = (tmp_path / "runs").glob("*/baseline.json")
    assert json.loads(baseline_file.read_text(encoding="utf-8"))["status"] == "passed"
    assert not (baseline_file.parent / "trajectory.json").exists()
    task = TaskTracker.load(baseline_file.parent / "task.json").snapshot()
    assert [step["status"] for step in task["steps"]] == ["completed", "failed", "skipped", "skipped"]


def test_bugfix_does_not_offer_source_only_submission_for_review(tmp_path, checkout, monkeypatch):
    _use_scripted_provider(monkeypatch, (
        {"op": "replace", "path": "src/sample.py", "old": _BROKEN, "new": _FIXED},
        {"op": "submit"},
    ))

    evidence = _run_fix(tmp_path, checkout)

    assert evidence["agent_exit_status"] != "Submitted"
    assert evidence["status"] == "failed" and evidence["verification"]["status"] == "not_run"
    assert evidence["changed_files"] == ["src/sample.py"]
    task = TaskTracker.load(Path(evidence["run_dir"]) / "task.json").snapshot()
    assert task["steps"][2]["status"] == "failed"
    assert "generated regression test" in task["steps"][2]["evidence"]


def _run_fix(tmp_path, checkout):
    return fix.run_bugfix(
        tmp_path / "runs", source_repo=checkout, request="Trim surrounding whitespace and preserve internal spaces.",
        edit_files=("src/sample.py",), baseline_tests=(_BASELINE_TEST,), regression_file=_REGRESSION,
    )


def _use_scripted_provider(monkeypatch, actions):
    commands = tuple(json.dumps(action) for action in actions)
    monkeypatch.setattr(develop.LiveModelSettings, "from_env", lambda: LiveModelSettings("dashscope/example"))
    monkeypatch.setattr(develop, "build_live_model", lambda settings, **kwargs: build_mock_model(commands))
