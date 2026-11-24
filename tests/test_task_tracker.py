from datetime import datetime, timedelta

import pytest

from repodev.tracking.task_tracker import TaskTracker


def test_plan_updates_and_history_survive_reloading(tmp_path):
    path = tmp_path / "task.json"
    tracker = TaskTracker.create(
        path, task_id="tax", request="修改税额计算并新增测试", steps=[("edit", "修改计算"), ("test", "运行测试")]
    )
    tracker.update("edit", "in_progress")
    tracker.update("edit", "completed", evidence="changes.patch")
    tracker.update("edit", "completed", evidence="changes.patch")

    restored = TaskTracker.load(path)
    restored.update("test", "in_progress")
    restored.update("test", "completed", evidence="2 tests passed")
    snapshot = TaskTracker.load(path).snapshot()

    assert snapshot["request"] == "修改税额计算并新增测试"
    assert [(step["id"], step["status"], step["evidence"]) for step in snapshot["steps"]] == [
        ("edit", "completed", "changes.patch"),
        ("test", "completed", "2 tests passed"),
    ]
    assert [(entry["step_id"], entry["from_status"], entry["to_status"]) for entry in snapshot["history"]] == [
        ("edit", "pending", "in_progress"),
        ("edit", "in_progress", "completed"),
        ("test", "pending", "in_progress"),
        ("test", "in_progress", "completed"),
    ]
    assert all(datetime.fromisoformat(entry["timestamp"]).utcoffset() == timedelta(0) for entry in snapshot["history"])


def test_invalid_transitions_and_duplicate_creation_preserve_record(tmp_path):
    path = tmp_path / "task.json"
    tracker = TaskTracker.create(path, task_id="tax", request="Fix tax", steps=[("edit", "Edit code")])
    original = path.read_bytes()

    with pytest.raises(ValueError, match="cannot change"):
        tracker.update("edit", "completed")
    with pytest.raises(KeyError, match="unknown"):
        tracker.update("unknown", "in_progress")
    with pytest.raises(FileExistsError):
        TaskTracker.create(path, task_id="new", request="Replace plan", steps=[("replace", "Replace code")])
    with pytest.raises(ValueError, match="Duplicate step ID"):
        TaskTracker.create(
            tmp_path / "duplicate.json", task_id="duplicate", request="Duplicate IDs", steps=[("a", "One"), ("a", "Two")]
        )

    assert path.read_bytes() == original
    snapshot = tracker.snapshot()
    snapshot["steps"].clear()
    assert tracker.snapshot()["steps"][0]["status"] == "pending"
    assert not list(tmp_path.glob("*.tmp"))


def test_failed_and_skipped_steps_keep_evidence(tmp_path):
    tracker = TaskTracker.create(
        tmp_path / "task.json", task_id="tax", request="Fix tax", steps=[("edit", "Edit code"), ("test", "Run tests")]
    )
    tracker.update("edit", "in_progress")
    tracker.update("edit", "failed", evidence="Agent reached step limit")
    tracker.update("test", "skipped", evidence="Requires edit")

    assert [(step["status"], step["evidence"]) for step in tracker.snapshot()["steps"]] == [
        ("failed", "Agent reached step limit"),
        ("skipped", "Requires edit"),
    ]
