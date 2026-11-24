"""Collect bounded, read-only reference material from a repository root."""

import codecs
import configparser
import json
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


_SOURCE_PATHS = (
    "AGENTS.md",
    "CONTRIBUTING.md",
    "pytest.ini",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
    "README.md",
    "README.rst",
)


@dataclass(frozen=True)
class ContextSource:
    path: str
    content: str
    truncated: bool

    def render(self) -> str:
        return f"## {self.path}\n{self.content}"


@dataclass(frozen=True)
class RepositoryContext:
    max_chars: int
    sources: tuple[ContextSource, ...]

    def render(self) -> str:
        return "\n\n".join(source.render() for source in self.sources)

    def snapshot(self) -> dict[str, Any]:
        return {"max_chars": self.max_chars, "sources": [asdict(source) for source in self.sources]}


def collect_context(root: Path, *, max_chars: int = 6000) -> RepositoryContext:
    """Read repository guidance and test settings in priority order."""
    if max_chars < 0:
        raise ValueError("max_chars must be nonnegative.")
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(root)

    sources: list[ContextSource] = []
    remaining = max_chars
    for relative in _SOURCE_PATHS:
        if relative == "README.rst" and any(source.path == "README.md" for source in sources):
            continue
        heading_size = len(f"## {relative}\n") + (2 if sources else 0)
        available = remaining - heading_size
        if available <= 0:
            continue

        path = root / relative
        # Keep the allowlist meaningful when an entry redirects to another file.
        try:
            if path.resolve(strict=True) != path or not path.is_file():
                continue
            text, clipped = _read_utf8(path, max_chars * 4)
        except (OSError, RuntimeError, UnicodeDecodeError):
            continue

        content = _test_settings(relative, text).rstrip()
        if not content:
            continue
        retained = content[:available]
        sources.append(ContextSource(relative, retained, clipped or len(retained) < len(content)))
        remaining -= heading_size + len(retained)

    return RepositoryContext(max_chars, tuple(sources))


def _read_utf8(path: Path, max_bytes: int) -> tuple[str, bool]:
    with path.open("rb") as file:
        data = file.read(max_bytes + 1)
    clipped = len(data) > max_bytes
    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    return decoder.decode(data[:max_bytes], final=not clipped), clipped


def _test_settings(relative: str, text: str) -> str:
    if relative == "pyproject.toml":
        try:
            tool = tomllib.loads(text).get("tool", {})
        except tomllib.TOMLDecodeError:
            return ""
        if not isinstance(tool, dict):
            return ""
        settings = {f"tool.{name}": tool[name] for name in ("pytest", "tox") if name in tool}
    elif relative == "setup.cfg":
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read_string(text)
        except configparser.Error:
            return ""
        parser.defaults().clear()
        settings = {"tool:pytest": dict(parser.items("tool:pytest"))} if parser.has_section("tool:pytest") else {}
    else:
        return text
    return json.dumps(settings, ensure_ascii=False, indent=2, default=str) if settings else ""
