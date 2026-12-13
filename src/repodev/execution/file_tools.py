"""Define the scoped file operations shared by the model tools and backend."""

import json
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sweagent.exceptions import FormatError

MAX_READ_LINES = 100
MAX_SEARCH_QUERY_CHARS = 256
MAX_REPLACE_CHARS = 12_000

_PATH = {"type": "string", "description": "An approved repository-relative path, with forward slashes."}
_OPERATIONS = {
    "list_files": ("list", "List the files available for reading and writing.", {}),
    "read_file": ("read", "Read an approved source file as UTF-8.", {"path": _PATH}),
    "search_files": ("search", "Find case-sensitive literal matches in approved readable files.", {
        "query": {"type": "string", "minLength": 1, "maxLength": MAX_SEARCH_QUERY_CHARS},
    }),
    "read_lines": ("read_lines", f"Read up to {MAX_READ_LINES} numbered lines of an approved file.", {
        "path": _PATH,
        "start_line": {"type": "integer", "minimum": 1, "description": "First line, starting at 1."},
        "end_line": {"type": "integer", "minimum": 1, "description": "Last line, inclusive."},
    }),
    "write_file": ("write", "Write the complete UTF-8 contents of an approved file in the working copy.", {
        "path": _PATH,
        "content": {"type": "string", "description": "The complete new file contents."},
    }),
    "replace_text": ("replace", "Replace exactly one matching text snippet in an approved editable file.", {
        "path": _PATH,
        "old": {"type": "string", "minLength": 1, "maxLength": MAX_REPLACE_CHARS,
                "description": "The exact existing text, without line-number prefixes."},
        "new": {"type": "string", "maxLength": MAX_REPLACE_CHARS, "description": "The replacement text."},
    }),
    "submit_patch": ("submit", "Submit the changes in the working copy for independent review and tests.", {}),
}

FILE_OPERATION_FIELDS = {
    operation: fields.keys() | {"op"}
    for operation, _, fields in _OPERATIONS.values()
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


def parse_development_actions(calls: list) -> list[dict]:
    """Translate provider tool calls into the scoped development backend's operations."""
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


def _format_error(message: str) -> "FormatError":
    from sweagent.exceptions import FormatError

    return FormatError({"role": "user", "content": message, "extra": {"interrupt_type": "FormatError"}})
