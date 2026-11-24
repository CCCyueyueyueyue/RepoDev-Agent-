import json
from types import SimpleNamespace

import pytest

from repodev.agent.miniswe_adapter import build_live_model
from repodev.config import LiveModelSettings


def test_development_model_registers_and_normalizes_file_tools(monkeypatch):
    model = build_live_model(LiveModelSettings("dashscope/qwen3-coder-flash"), file_tools=True)
    from repodev.agent import development_model

    response = _response("write_file", '{"path":"users.py","content":"test = 1"}')

    def fake_completion(**kwargs):
        assert {tool["function"]["name"] for tool in kwargs["tools"]} == {
            "list_files", "read_file", "write_file", "submit_patch",
        }
        assert kwargs["model"] == "dashscope/qwen3-coder-flash"
        return response

    monkeypatch.setattr(development_model.litellm, "completion", fake_completion)

    result = model._query([{"role": "user", "content": "Add the function."}])
    actions = model._parse_actions(result)

    assert actions[0]["tool_call_id"] == "call-1"
    assert json.loads(actions[0]["command"]) == {"op": "write", "path": "users.py", "content": "test = 1"}


def test_development_model_rejects_unregistered_or_malformed_tools():
    model = build_live_model(LiveModelSettings("dashscope/qwen3-coder-flash"), file_tools=True)
    from minisweagent.exceptions import FormatError

    with pytest.raises(FormatError):
        model._parse_actions(_response("bash", '{"command":"ls"}'))
    with pytest.raises(FormatError):
        model._parse_actions(_response("submit_patch", '{"op":"write"}'))


def _response(name, arguments):
    function = SimpleNamespace(name=name, arguments=arguments)
    call = SimpleNamespace(id="call-1", function=function)
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[call]))])
