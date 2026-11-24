import pytest

from repodev import demo
from repodev.config import ConfigurationError
from repodev.tracking.task_tracker import TaskTracker


def test_stopped_demo_keeps_task_context_and_skips_pending_steps(tmp_path, monkeypatch):
    def fail_to_configure_model():
        raise ConfigurationError("Example model is unavailable.")

    monkeypatch.setattr(demo.LiveModelSettings, "from_env", fail_to_configure_model)

    with pytest.raises(ConfigurationError, match="Example model is unavailable"):
        demo.run_demo(tmp_path, live=True)

    tasks = list(tmp_path.glob("calculator-*/task.json"))
    assert len(tasks) == 1
    run_dir = tasks[0].parent
    task = TaskTracker.load(tasks[0]).snapshot()
    assert [step["status"] for step in task["steps"]] == ["completed", "completed", "failed", "skipped"]
    assert task["history"][-2]["evidence"] == "ConfigurationError"
    assert (run_dir / "context.json").is_file()
    assert not (run_dir / "trajectory.json").exists()
