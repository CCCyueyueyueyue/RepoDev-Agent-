import json
from pathlib import Path

from repodev.agent.miniswe_adapter import build_mock_model
from repodev.config import LiveModelSettings
from repodev.examples.csv_export import csv_mock_commands
from repodev.tracking.task_tracker import TaskTracker
from repodev.workflow import develop


def test_csv_workflow_plans_applies_and_verifies_feature(tmp_path):
    evidence = develop.run_development(tmp_path)

    run = Path(evidence["run_dir"])
    tracker = TaskTracker.load(run / "task.json").snapshot()
    requirements = json.loads((run / "requirements.json").read_text(encoding="utf-8"))
    trajectory = json.loads((run / "trajectory.json").read_text(encoding="utf-8"))
    assert evidence["status"] == "verified" and evidence["changed_files"] == ["users.py"]
    assert evidence["baseline"]["returncode"] == 1 and evidence["verification"]["returncode"] == 0
    assert "Ran 4 tests" in evidence["verification"]["output"]
    assert len(requirements["test_tasks"]) == len(requirements["acceptance_criteria"]) == 5
    assert requirements["task_id"] == tracker["task_id"] == trajectory["repodev"]["task_id"] == evidence["task_id"]
    assert [step["status"] for step in tracker["steps"]] == ["completed"] * 4
    assert "+def export_users_csv" in (run / "changes.patch").read_text(encoding="utf-8")
    assert evidence["usage"]["tool_calls"] == 4


def test_workflow_defers_execution_of_an_unreviewed_candidate(tmp_path, monkeypatch):
    commands = list(csv_mock_commands())
    write = json.loads(commands[-2])
    write["content"] += "\n# Candidate needs independent review.\n"
    commands[-2] = json.dumps(write)
    _use_scripted_provider(monkeypatch, tuple(commands))

    evidence = develop.run_development(tmp_path, live=True)

    assert evidence["status"] == "candidate"
    assert evidence["verification"]["status"] == "needs_review"
    assert evidence["verification"]["returncode"] is None
    assert evidence["verification"]["source_sha256"]
    task = TaskTracker.load(Path(evidence["run_dir"]) / "task.json").snapshot()
    assert task["steps"][-1]["status"] == "skipped"


def test_scoped_repository_workflow_shows_a_new_file_without_touching_original(tmp_path, monkeypatch):
    original = tmp_path / "original"
    original.mkdir()
    (original / "users.py").write_text("NAME = 'sample'\n", encoding="utf-8")
    (original / ".env").write_text("EXAMPLE_PRIVATE_FILE=secret\n", encoding="utf-8")
    commands = tuple(json.dumps(action) for action in (
        {"op": "list"},
        {"op": "read", "path": "users.py"},
        {"op": "write", "path": "src/export.py", "content": "EXTENSION = '.csv'\n"},
        {"op": "submit"},
    ))
    _use_scripted_provider(monkeypatch, commands)

    evidence = develop.run_development(
        tmp_path / "runs", live=True, source_repo=original, request="Add a CSV export module",
        edit_files=("src/export.py",), read_files=("users.py",),
    )

    run = Path(evidence["run_dir"])
    assert evidence["status"] == "candidate" and evidence["baseline"]["status"] == "not_run"
    assert not (original / "src").exists()
    assert not (run / "project" / ".env").exists()
    assert "new file mode" in (run / "changes.patch").read_text(encoding="utf-8")


def _use_scripted_provider(monkeypatch, commands):
    monkeypatch.setattr(develop.LiveModelSettings, "from_env", lambda: LiveModelSettings("dashscope/example"))
    monkeypatch.setattr(develop, "build_live_model", lambda settings, **kwargs: build_mock_model(commands))
