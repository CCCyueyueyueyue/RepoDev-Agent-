"""Run a configured mini-SWE-agent and save the evidence from one run."""

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from repodev.config import PROVIDER_KEY_ENV, LiveModelSettings

if TYPE_CHECKING:
    from minisweagent import Environment, Model


@dataclass(frozen=True)
class AgentResult:
    task_id: str
    exit_status: str
    submission: str
    model_source: str
    execution_backend: str
    trajectory_path: Path
    usage: dict[str, Any]


def prepare_upstream() -> None:
    """Select project-local configuration before the upstream package is imported."""
    project = Path.cwd().resolve()
    config_dir = (project / ".repodev" / "config").resolve()
    if not config_dir.is_relative_to(project):
        raise ValueError("The mini-SWE-agent configuration directory must be inside the project.")
    upstream = sys.modules.get("minisweagent")
    if upstream is not None and upstream.global_config_dir.resolve() != config_dir:
        raise RuntimeError("Configure mini-SWE-agent with prepare_upstream() before importing it.")

    os.environ["MSWEA_GLOBAL_CONFIG_DIR"] = str(config_dir)
    os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")
    os.environ.setdefault("MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT", "1")


def build_mock_model(commands: tuple[str, ...]) -> "Model":
    """Reuse the upstream deterministic tool-call model in the offline demo."""
    prepare_upstream()
    from minisweagent.models.test_models import DeterministicToolcallModel, make_toolcall_output

    outputs = []
    for index, command in enumerate(commands, start=1):
        call_id = f"repodev_mock_{index}"
        tool_call = {
            "id": call_id,
            "type": "function",
            "function": {"name": "bash", "arguments": json.dumps({"command": command})},
        }
        action = {"command": command, "tool_call_id": call_id}
        message = make_toolcall_output(None, [tool_call], [action])
        message["extra"]["cost"] = 0.0
        outputs.append(message)
    return DeterministicToolcallModel(outputs=outputs, cost_per_call=0.0)


def build_live_model(settings: LiveModelSettings, *, max_tokens: int = 512, file_tools: bool = False) -> "Model":
    """Let LiteLLM read its provider's credential from the environment."""
    prepare_upstream()
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    from minisweagent.models.litellm_model import LitellmModel

    tool_options = {}
    if file_tools:
        from repodev.agent.development_model import DEVELOPMENT_TOOLS, parse_development_actions

        tool_options = {"tools": DEVELOPMENT_TOOLS, "action_parser": parse_development_actions}

    model_kwargs = {
        "timeout": settings.timeout_seconds,
        "num_retries": 0,
        "max_tokens": max_tokens,
    }
    if settings.api_base:
        model_kwargs["api_base"] = settings.api_base
    if settings.model_name.startswith("dashscope/"):
        model_kwargs["parallel_tool_calls"] = False
    return LitellmModel(
        model_name=settings.model_name,
        model_kwargs=model_kwargs,
        cost_tracking="ignore_errors",
        **tool_options,
    )


def run_agent(
    *,
    task: str,
    model: "Model",
    environment: "Environment",
    model_source: str,
    execution_backend: str,
    trajectory_path: Path,
    task_id: str | None = None,
    step_limit: int = 5,
) -> AgentResult:
    """Use the upstream loop with an explicitly supplied execution backend."""
    prepare_upstream()
    from minisweagent.agents.default import DefaultAgent

    task_id = task_id or uuid4().hex
    agent = DefaultAgent(
        model,
        environment,
        system_template=(
            "Follow the supplied task. Use only the operations explicitly listed in the task. "
            "Read each tool result before continuing and use the specified finish operation to submit."
        ),
        instance_template="{{ task }}",
        step_limit=step_limit,
        cost_limit=0.25,
        wall_time_limit_seconds=120,
        output_path=None,
    )

    try:
        outcome = agent.run(task)
    except Exception as error:
        # The upstream trajectory already records failures raised in the loop.
        outcome = {"exit_status": type(error).__name__, "submission": ""}

    trajectory = agent.save(None)
    usage = _summarize_usage(trajectory, model_source)
    credentials = tuple(
        value for name in PROVIDER_KEY_ENV.values() if (value := os.getenv(name))
    )
    result = AgentResult(
        task_id=task_id,
        exit_status=outcome.get("exit_status", "Unknown"),
        submission=_redact(outcome.get("submission", ""), credentials),
        model_source=model_source,
        execution_backend=execution_backend,
        trajectory_path=trajectory_path.resolve(),
        usage=usage,
    )
    trajectory["repodev"] = {
        "task_id": result.task_id,
        "exit_status": result.exit_status,
        "model_source": result.model_source,
        "execution_backend": result.execution_backend,
        "usage": usage,
    }
    _write_trajectory(result.trajectory_path, _redact(trajectory, credentials))
    return result


def _summarize_usage(trajectory: dict[str, Any], model_source: str) -> dict[str, Any]:
    info = trajectory["info"]
    extras = [message.get("extra", {}) for message in trajectory["messages"]]
    response_records = [extra for extra in extras if "response" in extra]
    provider_usage = [
        extra["response"].get("usage") or {}
        for extra in response_records
        if isinstance(extra["response"], dict)
    ]
    usage = {
        "model_name": info["config"].get("model", {}).get("model_name"),
        "simulated": model_source == "mock",
        "api_calls": info["model_stats"]["api_calls"],
        "tool_calls": sum(len(extra.get("actions", ())) for extra in extras),
        "estimated_cost_usd": None,
    }
    costs = [extra.get("cost") for extra in response_records]
    if costs and all(isinstance(cost, (int, float)) and cost > 0 for cost in costs):
        usage["estimated_cost_usd"] = sum(costs)
    for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
        counts = [record.get(field) for record in provider_usage]
        usage[field] = sum(counts) if counts and all(isinstance(count, int) for count in counts) else None
    return usage


def _redact(value: Any, credentials: tuple[str, ...]) -> Any:
    if isinstance(value, dict):
        sensitive_fields = {"api_key", "authorization", "password", "secret", "access_token", "refresh_token"}
        cleaned = {}
        for key, item in value.items():
            normalized_key = key.lower().replace("-", "_")
            if normalized_key in sensitive_fields or normalized_key.endswith("_api_key"):
                cleaned[key] = "[REDACTED]"
            else:
                cleaned[key] = _redact(item, credentials)
        return cleaned
    if isinstance(value, list):
        return [_redact(item, credentials) for item in value]
    if isinstance(value, str):
        for credential in credentials:
            value = value.replace(credential, "[REDACTED]")
    return value


def _write_trajectory(path: Path, trajectory: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False) as file:
            temporary_path = Path(file.name)
            json.dump(trajectory, file, ensure_ascii=False, indent=2)
            file.write("\n")
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
