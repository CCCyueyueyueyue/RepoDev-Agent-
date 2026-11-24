"""Handle bounded file operations on an explicitly scoped development copy."""

import json
import os
import stat
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile
from typing import NoReturn


MAX_FILE_BYTES = 64 * 1024
_MAX_COMMAND_CHARS = MAX_FILE_BYTES * 6 + 1024
_OP_FIELDS = {
    "list": {"op"},
    "read": {"op", "path"},
    "write": {"op", "path", "content"},
    "submit": {"op"},
}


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

    def __init__(self, repo: Path, *, readable_files: tuple[str, ...], editable_files: tuple[str, ...]) -> None:
        self._repo = repo.absolute()
        self._readable = tuple(dict.fromkeys(readable_files))
        self._editable = tuple(dict.fromkeys(editable_files))
        for name in dict.fromkeys((*self._readable, *self._editable)):
            resolve_project_file(self._repo, name)
        self._baseline = {name: self._read_optional(name) for name in self._editable}
        self.config = {"readable_files": list(self._readable), "editable_files": list(self._editable)}

    @property
    def changed_files(self) -> tuple[str, ...]:
        return tuple(name for name in self._editable if self._read_optional(name) != self._baseline[name])

    def execute(self, action: dict, cwd: str = "") -> dict:
        command = action.get("command") if isinstance(action, dict) else None
        if cwd != "" or not isinstance(command, str) or len(command) > _MAX_COMMAND_CHARS:
            return _result("Expected one bounded JSON file operation in the project root.", 1)

        try:
            request = json.loads(command, object_pairs_hook=_unique_members)
        except (ValueError, RecursionError):
            return _result("Expected one JSON object with unique field names.", 1)
        operation = request.get("op") if isinstance(request, dict) else None
        if not isinstance(operation, str) or operation not in _OP_FIELDS or request.keys() != _OP_FIELDS[operation]:
            return _result("Use exactly the fields specified for list, read, write or submit.", 1)
        if operation == "list":
            return _result(json.dumps(self.config, ensure_ascii=False))

        try:
            if operation == "submit":
                changes = self.changed_files
                if not changes:
                    return _result("Apply a change to an approved file before submitting.", 1)
                self._submit(changes)

            name = request["path"]
            allowed = self._readable if operation == "read" else self._editable
            if not isinstance(name, str) or name not in allowed:
                return _result("That path is not approved for this operation. Use list to inspect the file scope.", 1)
            target = resolve_project_file(self._repo, name)
            if operation == "read":
                return _result(_read_text(target))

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
            return _result(f"File operation requires a regular scoped UTF-8 file at most {MAX_FILE_BYTES} bytes.", 1)

    def get_template_vars(self, **kwargs) -> dict:
        return {}

    def serialize(self) -> dict:
        return {"info": {"config": {"environment": self.config, "environment_type": type(self).__name__}}}

    def _read_optional(self, name: str) -> str | None:
        target = resolve_project_file(self._repo, name)
        try:
            return _read_text(target)
        except FileNotFoundError:
            return None

    @staticmethod
    def _submit(changes: tuple[str, ...]) -> NoReturn:
        from minisweagent.exceptions import Submitted

        submission = "Candidate changes: " + ", ".join(changes)
        raise Submitted({
            "role": "exit",
            "content": submission,
            "extra": {"exit_status": "Submitted", "submission": submission},
        })


def _is_redirected(info: os.stat_result) -> bool:
    attributes = getattr(info, "st_file_attributes", 0) or 0
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _read_text(path: Path) -> str:
    with path.open("rb") as file:
        data = file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES or b"\0" in data:
        raise ValueError("Project text is oversized or contains null bytes.")
    return data.decode("utf-8")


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
