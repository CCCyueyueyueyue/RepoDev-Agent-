import json
from pathlib import Path

import pytest

from repodev.agent.miniswe_adapter import build_mock_model, run_agent
from repodev.config import LiveModelSettings
from repodev.demo import BASELINE_CODE, ControlledExampleEnvironment, run_demo
from repodev.tracking.task_tracker import TaskTracker


def test_demo_edits_and_verifies_fixture(tmp_path):
    result = run_demo(tmp_path)

    assert result["accepted"]
    assert result["model_source"] == "mock"
    run_dir = Path(result["run_dir"])
    assert run_dir.is_relative_to(tmp_path)
    trajectory = json.loads((run_dir / "trajectory.json").read_text(encoding="utf-8"))
    assert trajectory["info"]["exit_status"] == "Submitted"
    assert trajectory["repodev"]["usage"]["simulated"]
    assert trajectory["repodev"]["usage"]["tool_calls"] == 2
    assert any(message["role"] == "tool" for message in trajectory["messages"])
    task = TaskTracker.load(Path(result["task_path"])).snapshot()
    context = json.loads(Path(result["context_path"]).read_text(encoding="utf-8"))
    assert task["task_id"] == context["task_id"] == trajectory["repodev"]["task_id"] == result["task_id"]
    assert [step["id"] for step in task["steps"]] == ["review_context", "establish_baseline", "implement", "verify"]
    assert all(step["status"] == "completed" for step in task["steps"])
    assert [event["to_status"] for event in task["history"]] == ["in_progress", "completed"] * 4
    assert {source["path"] for source in context["repository_context"]["sources"]} == {"AGENTS.md", "README.md"}
    assert "Use integer cents" in trajectory["messages"][1]["content"]


def test_adapter_retains_failure_and_redacts_provider_key(tmp_path, monkeypatch):
    example_key = "repodev-test-key-for-redaction"
    monkeypatch.setenv("DASHSCOPE_API_KEY", example_key)

    class FailingEnvironment:
        config = None

        def execute(self, action, cwd=""):
            raise RuntimeError(f"example failure contained {example_key}")

        def get_template_vars(self, **kwargs):
            return {}

        def serialize(self):
            return {"info": {"config": {"environment": {"api_key": example_key}}}}

    result = run_agent(
        task="Exercise the failing demo backend.",
        model=build_mock_model(("repodev_demo_edit",)),
        environment=FailingEnvironment(),
        model_source="mock",
        execution_backend="failure fixture",
        trajectory_path=tmp_path / "trajectory.json",
    )

    assert result.exit_status == "RuntimeError"
    text = result.trajectory_path.read_text(encoding="utf-8")
    trajectory = json.loads(text)
    assert example_key not in text
    assert "example failure contained [REDACTED]" in trajectory["messages"][-1]["content"]
    assert trajectory["info"]["config"]["environment"]["api_key"] == "[REDACTED]"


def test_demo_environment_only_handles_reviewed_operations(tmp_path):
    calculator = tmp_path / "calculator.py"
    calculator.write_text(BASELINE_CODE, encoding="utf-8")
    environment = ControlledExampleEnvironment(tmp_path)

    result = environment.execute({"command": "repodev_demo_edit && unexpected_operation"})

    assert result["returncode"] == 1
    assert calculator.read_text(encoding="utf-8") == BASELINE_CODE
    assert not environment.edited


def test_model_settings_use_configured_provider_and_endpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("REPODEV_MODEL", "deepseek/deepseek-chat")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-provider-key")
    monkeypatch.setenv("REPODEV_API_BASE", "https://api.deepseek.com")
    monkeypatch.setenv("REPODEV_MODEL_TIMEOUT_SECONDS", "15")

    settings = LiveModelSettings.from_env(tmp_path)

    assert settings == LiveModelSettings("deepseek/deepseek-chat", "https://api.deepseek.com", 15)
    assert "test-provider-key" not in repr(settings)


def test_missing_provider_key_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("REPODEV_MODEL", "dashscope/qwen3-coder-flash")
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)

    with pytest.raises(ValueError, match="DASHSCOPE_API_KEY"):
        LiveModelSettings.from_env(tmp_path)
