"""Handle bounded file operations on an explicitly scoped development copy."""

import json
import os
import stat
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile
from typing import NoReturn

from repodev.execution.file_tools import (
    FILE_OPERATION_FIELDS,
    MAX_READ_LINES,
    MAX_REPLACE_CHARS,
    MAX_SEARCH_QUERY_CHARS,
)


MAX_FILE_BYTES = 64 * 1024
MAX_SCOPED_FILE_BYTES = 256 * 1024
_MAX_COMMAND_CHARS = MAX_FILE_BYTES * 6 + 1024
_MAX_READ_OUTPUT_CHARS = 12_000
_MAX_SEARCH_FILES = 256
_MAX_SEARCH_RESULTS = 40


def resolve_project_file(repo: Path, relative: str) -> Path:
    """Resolve a regular file or missing target under a canonical project directory."""
    if not isinstance(relative, str) or any(ord(char) < 32 for char in relative):
        raise ValueError("Expected a repository-relative file path.")
    parts = relative.split("/")
    if any(
        part in {"", ".", ".."} or part.casefold() == ".git"
        or part.endswith((".", " ")) or PureWindowsPath(part).is_reserved()
        or any(char in part for char in '\\:<>"|?*')
        for part in parts
    ):
        raise ValueError("Expected a regular repository-relative file path using forward slashes.")

    root = repo.absolute()
    root_stat = root.lstat()
    if _is_redirected(root_stat) or root.resolve(strict=True) != root or not stat.S_ISDIR(root_stat.st_mode):
        raise ValueError("Expected a regular, canonical project directory.")

    target = root.joinpath(*parts)
    component = root
    for index, part in enumerate(parts):
        component = component / part
        try:
            info = component.lstat()
        except FileNotFoundError:
            break
        if _is_redirected(info) or component.resolve(strict=True).relative_to(root).parts != tuple(parts[:index + 1]):
            raise ValueError("Linked or aliased project paths are unavailable.")
        if index < len(parts) - 1:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("A parent component must be a project directory.")
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Expected a regular project file with no hard links.")
    return target


class DevelopmentEnvironment:
    """Expose only the listed file operations on a dedicated working copy."""

    def __init__(
        self, repo: Path, *, readable_files: tuple[str, ...], editable_files: tuple[str, ...],
        regression_file: str | None = None,
    ) -> None:
        self._repo = repo.absolute()
        self._readable = tuple(dict.fromkeys(readable_files))
        self._editable = tuple(dict.fromkeys(editable_files))
        self._regression_file = regression_file
        for name in dict.fromkeys((*self._readable, *self._editable)):
            resolve_project_file(self._repo, name)
        self._baseline = {name: self._read_optional(name) for name in self._editable}
        self.config = {"readable_files": list(self._readable), "editable_files": list(self._editable)}

    @property
    def changed_files(self) -> tuple[str, ...]:
        return tuple(name for name in self._editable if self._read_optional(name) != self._baseline[name])

    def submission_problem(self, changes: tuple[str, ...]) -> str | None:
        regression = self._regression_file
        if regression is not None and (regression not in changes or len(changes) < 2):
            return f"Submit both a production source edit and the generated regression test at {regression}."
        if not changes:
            return "Apply a change to an approved file before submitting."
        return None

    def execute(self, action: dict, cwd: str = "") -> dict:
        command = action.get("command") if isinstance(action, dict) else None
        if cwd != "" or not isinstance(command, str) or len(command) > _MAX_COMMAND_CHARS:
            return _result("Expected one bounded JSON file operation in the project root.", 1)

        try:
            request = json.loads(command, object_pairs_hook=_unique_members)
        except (ValueError, RecursionError):
            return _result("Expected one JSON object with unique field names.", 1)
        operation = request.get("op") if isinstance(request, dict) else None
        fields = FILE_OPERATION_FIELDS.get(operation) if isinstance(operation, str) else None
        if fields is None or request.keys() != fields:
            return _result("Use exactly the fields specified for the selected file operation.", 1)
        if operation == "list":
            return _result(json.dumps(self.config, ensure_ascii=False))
        if operation == "search":
            return self._search(request["query"])

        file_limit = MAX_FILE_BYTES if operation in {"read", "write"} else MAX_SCOPED_FILE_BYTES
        try:
            if operation == "submit":
                changes = self.changed_files
                if problem := self.submission_problem(changes):
                    return _result(problem, 1)
                self._submit(changes)

            name = request["path"]
            allowed = self._readable if operation in {"read", "read_lines"} else self._editable
            if not isinstance(name, str) or name not in allowed:
                return _result("That path is not approved for this operation. Use list to inspect the file scope.", 1)
            target = resolve_project_file(self._repo, name)
            if operation == "read":
                return _result(_read_text(target))
            if operation == "read_lines":
                return _read_lines(target, request["start_line"], request["end_line"])
            if operation == "replace":
                return _replace_text(target, request["old"], request["new"])

            if self._regression_file is not None and name != self._regression_file and target.exists():
                return _result("Use replace_text to edit an existing production file in a bug fix.", 1)
            content = request["content"]
            if not isinstance(content, str):
                return _result("Write content must be a UTF-8 text string.", 1)
            data = content.encode("utf-8")
            if len(data) > MAX_FILE_BYTES or b"\0" in data:
                return _result(f"Write content must be UTF-8 text at most {MAX_FILE_BYTES} bytes.", 1)
            target.parent.mkdir(parents=True, exist_ok=True)
            _replace_file(resolve_project_file(self._repo, name), data)
            return _result(f"Saved {name}.")
        except (OSError, ValueError, RuntimeError):
            return _result(f"File operation requires a regular scoped UTF-8 file at most {file_limit} bytes.", 1)

    def get_template_vars(self, **kwargs) -> dict:
        return {}

    def serialize(self) -> dict:
        return {"info": {"config": {"environment": self.config, "environment_type": type(self).__name__}}}

    def _search(self, query: object) -> dict:
        if not isinstance(query, str) or not 0 < len(query) <= MAX_SEARCH_QUERY_CHARS or any(
            char in query for char in "\r\n\0"
        ):
            return _result(f"Search requires a single-line literal of 1 to {MAX_SEARCH_QUERY_CHARS} characters.", 1)

        matches = []
        skipped = 0
        for name in self._readable[:_MAX_SEARCH_FILES]:
            try:
                text = _read_text(resolve_project_file(self._repo, name), limit=MAX_SCOPED_FILE_BYTES)
            except (OSError, ValueError, RuntimeError):
                skipped += 1
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                position = line.find(query)
                if position < 0:
                    continue
                excerpt = line[max(0, position - 40):position + len(query) + 60]
                matches.append(f"{name}:{number}: {excerpt}")
                if len(matches) == _MAX_SEARCH_RESULTS:
                    matches.append(f"Search stopped after {_MAX_SEARCH_RESULTS} matches.")
                    return _result(_bounded_output(matches))

        if not matches:
            matches.append("No matches.")
        if skipped:
            matches.append(f"Skipped {skipped} unavailable files.")
        if len(self._readable) > _MAX_SEARCH_FILES:
            matches.append(f"Scanned only the first {_MAX_SEARCH_FILES} approved files.")
        return _result(_bounded_output(matches))

    def _read_optional(self, name: str) -> str | None:
        target = resolve_project_file(self._repo, name)
        try:
            return _read_text(target, limit=MAX_SCOPED_FILE_BYTES)
        except FileNotFoundError:
            return None

    @staticmethod
    def _submit(changes: tuple[str, ...]) -> NoReturn:
        from sweagent.exceptions import Submitted

        submission = "Candidate changes: " + ", ".join(changes)
        raise Submitted({
            "role": "exit",
            "content": submission,
            "extra": {"exit_status": "Submitted", "submission": submission},
        })


def _is_redirected(info: os.stat_result) -> bool:
    attributes = getattr(info, "st_file_attributes", 0) or 0
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _read_text(path: Path, *, limit: int = MAX_FILE_BYTES) -> str:
    with path.open("rb") as file:
        data = file.read(limit + 1)
    if len(data) > limit or b"\0" in data:
        raise ValueError("Project text is oversized or contains null bytes.")
    return data.decode("utf-8")


def _read_lines(path: Path, start: object, end: object) -> dict:
    if type(start) is not int or type(end) is not int or not (1 <= start <= end < start + MAX_READ_LINES):
        return _result(f"Use an inclusive range of 1 to {MAX_READ_LINES} numbered lines.", 1)
    lines = _read_text(path, limit=MAX_SCOPED_FILE_BYTES).splitlines()
    if start > len(lines):
        return _result(f"File has {len(lines)} lines.", 1)
    return _result(_bounded_output([f"{number}: {line}" for number, line in enumerate(lines[start - 1:end], start)]))


def _replace_text(path: Path, old: object, new: object) -> dict:
    if not isinstance(old, str) or not isinstance(new, str) or not old or max(len(old), len(new)) > MAX_REPLACE_CHARS:
        return _result(f"Replace requires a nonempty old snippet and snippets up to {MAX_REPLACE_CHARS} characters.", 1)
    if "\0" in old or "\0" in new:
        return _result("Replace snippets must not contain null bytes.", 1)

    text = _read_text(path, limit=MAX_SCOPED_FILE_BYTES)
    if "\r\n" in text and "\n" not in text.replace("\r\n", ""):
        old = old.replace("\r\n", "\n").replace("\n", "\r\n")
        new = new.replace("\r\n", "\n").replace("\n", "\r\n")
    start = text.find(old)
    if start < 0 or text.find(old, start + 1) >= 0:
        return _result("The old snippet must match exactly once. Read the relevant lines and include unique context.", 1)
    data = (text[:start] + new + text[start + len(old):]).encode("utf-8")
    if len(data) > MAX_SCOPED_FILE_BYTES:
        return _result(f"The file would exceed {MAX_SCOPED_FILE_BYTES} bytes.", 1)
    _replace_file(path, data)
    return _result(f"Updated {path.name}.")


def _bounded_output(lines: list[str]) -> str:
    output = "\n".join(lines)
    return output if len(output) <= _MAX_READ_OUTPUT_CHARS else output[:_MAX_READ_OUTPUT_CHARS] + "\n[Output truncated.]"


def _replace_file(path: Path, data: bytes) -> None:
    temporary = None
    try:
        with NamedTemporaryFile(mode="wb", dir=path.parent, suffix=".tmp", delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
        if path.exists():
            temporary.chmod(stat.S_IMODE(path.stat().st_mode) & 0o777)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _unique_members(pairs: list[tuple[str, object]]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON member.")
    return fields


def _result(output: str, returncode: int = 0) -> dict:
    return {"output": output, "returncode": returncode, "exception_info": ""}
