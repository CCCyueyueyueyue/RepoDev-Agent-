import json

import pytest

from repodev.agent.miniswe_adapter import build_live_model
from repodev.config import LiveModelSettings


def test_development_model_registers_and_normalizes_file_tools(monkeypatch):
    model = build_live_model(LiveModelSettings("dashscope/qwen3-coder-flash"), file_tools=True)
    requests = _stub_completion(monkeypatch, "write_file", '{"path":"users.py","content":"test = 1"}')

    result = model.query([{"role": "user", "content": "Add the function."}])

    assert {tool["function"]["name"] for tool in requests[0]["tools"]} == {
        "list_files", "read_file", "search_files", "read_lines", "write_file", "replace_text", "submit_patch",
    }
    assert requests[0]["model"] == "dashscope/qwen3-coder-flash"
    action = result["extra"]["actions"][0]
    assert action["tool_call_id"] == "call-1"
    assert json.loads(action["command"]) == {"op": "write", "path": "users.py", "content": "test = 1"}
    assert result["extra"]["cost"] == 0.01


def test_default_model_still_uses_bash_tool(monkeypatch):
    model = build_live_model(LiveModelSettings("dashscope/qwen3-coder-flash"))
    requests = _stub_completion(monkeypatch, "bash", '{"command":"pwd"}')

    result = model.query([{"role": "user", "content": "Report the working directory."}])

    assert [tool["function"]["name"] for tool in requests[0]["tools"]] == ["bash"]
    assert result["extra"]["actions"] == [{"command": "pwd", "tool_call_id": "call-1"}]


@pytest.mark.parametrize(("name", "arguments", "expected"), [
    ("bash", '{"command":"ls"}', "registered file tools"),
    ("submit_patch", '{"op":"write"}', "required by the selected file tool"),
    (None, None, "stop: No tool calls found"),
])
def test_development_model_records_invalid_tool_responses(monkeypatch, name, arguments, expected):
    model = build_live_model(LiveModelSettings("dashscope/qwen3-coder-flash"), file_tools=True)
    model.config.format_error_template = "{{ finish_reason }}: {{ error }}"
    from sweagent.exceptions import FormatError

    _stub_completion(monkeypatch, name, arguments)

    with pytest.raises(FormatError) as caught:
        model.query([{"role": "user", "content": "Inspect the approved files."}])

    message = caught.value.messages[0]
    assert expected in message["content"]
    assert message["extra"]["cost"] == 0.01
    assert message["extra"]["response"]["model"] == "qwen3-coder-flash"


def _stub_completion(monkeypatch, name, arguments):
    from sweagent.models.litellm_model import litellm

    tools = [] if name is None else [{
        "id": "call-1",
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }]
    response = litellm.ModelResponse(
        model="qwen3-coder-flash",
        choices=[{
            "finish_reason": "tool_calls" if tools else "stop",
            "message": {"role": "assistant", "tool_calls": tools},
        }],
    )
    requests = []

    def fake_completion(**kwargs):
        requests.append(kwargs)
        return response

    monkeypatch.setattr(litellm, "completion", fake_completion)
    monkeypatch.setattr(litellm.cost_calculator, "completion_cost", lambda response, *, model: 0.01)
    return requests
