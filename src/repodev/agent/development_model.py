"""Expose the development backend's file operations as model tools."""

import json

import litellm
from minisweagent.exceptions import FormatError
from minisweagent.models.litellm_model import LitellmModel


_PATH = {"type": "string", "description": "An approved repository-relative path, with forward slashes."}
_OPERATIONS = {
    "list_files": ("list", "List the files available for reading and writing.", {}),
    "read_file": ("read", "Read an approved source file as UTF-8.", {"path": _PATH}),
    "write_file": ("write", "Write the complete UTF-8 contents of an approved file in the working copy.", {
        "path": _PATH,
        "content": {"type": "string", "description": "The complete new file contents."},
    }),
    "submit_patch": ("submit", "Submit the changes in the working copy for independent review and tests.", {}),
}

DEVELOPMENT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": fields,
                "required": list(fields),
                "additionalProperties": False,
            },
        },
    }
    for name, (_, description, fields) in _OPERATIONS.items()
]


class DevelopmentToolModel(LitellmModel):
    """Keep the upstream LiteLLM lifecycle and adapt its tool definitions and results."""

    def _query(self, messages: list[dict[str, str]], **kwargs):
        return litellm.completion(
            model=self.config.model_name,
            messages=messages,
            tools=DEVELOPMENT_TOOLS,
            **(self.config.model_kwargs | kwargs),
        )

    def _parse_actions(self, response) -> list[dict]:
        calls = response.choices[0].message.tool_calls or []
        if not calls:
            return super()._parse_actions(response)

        actions = []
        for call in calls:
            descriptor = _OPERATIONS.get(call.function.name)
            if descriptor is None:
                raise _format_error("Use one of the registered file tools.")
            operation, _, fields = descriptor
            try:
                arguments = json.loads(call.function.arguments)
            except (TypeError, ValueError, RecursionError):
                raise _format_error("Supply a JSON object matching the file tool schema.") from None
            if not isinstance(arguments, dict) or arguments.keys() != fields.keys():
                raise _format_error("Supply exactly the fields required by the selected file tool.")
            actions.append({
                "command": json.dumps({"op": operation, **arguments}, ensure_ascii=False),
                "tool_call_id": call.id,
            })
        return actions


def _format_error(message: str) -> FormatError:
    return FormatError({"role": "user", "content": message, "extra": {"interrupt_type": "FormatError"}})
