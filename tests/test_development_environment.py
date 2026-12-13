import json
import os
from pathlib import Path

import pytest

from repodev.agent.miniswe_adapter import prepare_upstream
from repodev.execution.development_environment import MAX_FILE_BYTES, DevelopmentEnvironment, resolve_project_file


def _execute(environment, operation, **fields):
    return environment.execute({"command": json.dumps({"op": operation, **fields})})


def test_reads_modifies_creates_and_submits_approved_files(tmp_path):
    prepare_upstream()
    from sweagent.exceptions import Submitted

    source = tmp_path / "users.py"
    source.write_bytes("NAME = '张三'\r\n".encode())
    (tmp_path / "README.md").write_text("An English and 中文 guide.", encoding="utf-8")
    environment = DevelopmentEnvironment(
        tmp_path, readable_files=("users.py", "README.md"), editable_files=("exports/csv.py", "users.py")
    )

    expected_scope = {"readable_files": ["users.py", "README.md"], "editable_files": ["exports/csv.py", "users.py"]}
    assert json.loads(_execute(environment, "list")["output"]) == expected_scope
    assert _execute(environment, "read", path="users.py")["output"] == "NAME = '张三'\r\n"
    assert _execute(environment, "submit")["returncode"] != 0
    candidate = "raise RuntimeError('Candidate content remains inert.')\n"
    assert _execute(environment, "write", path="exports/csv.py", content=candidate)["returncode"] == 0
    assert _execute(environment, "write", path="users.py", content="NAME = '李四'\n")["returncode"] == 0
    assert (tmp_path / "exports" / "csv.py").read_text(encoding="utf-8") == candidate
    assert environment.changed_files == ("exports/csv.py", "users.py")

    with pytest.raises(Submitted) as submission:
        _execute(environment, "submit")
    assert submission.value.messages[0]["extra"]["exit_status"] == "Submitted"


def test_denies_unapproved_paths_commands_and_oversized_text(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("original", encoding="utf-8")
    editable = repo / "users.py"
    editable.write_text("original", encoding="utf-8")
    (repo / "README.md").write_text("read only", encoding="utf-8")
    (repo / "large.py").write_bytes(b"a" * (MAX_FILE_BYTES + 1))
    environment = DevelopmentEnvironment(repo, readable_files=("README.md", "large.py"), editable_files=("users.py",))

    commands = (
        "echo shell",
        '{"op":"list","op":"submit"}',
        '{"op":"list", "note":"extra"}',
        '{"op":["list"]}',
        '{"op":"list"} # comment',
        json.dumps({"op": "write", "path": "../outside.py", "content": "overwritten"}),
        json.dumps({"op": "write", "path": str(outside), "content": "overwritten"}),
        json.dumps({"op": "write", "path": "README.md", "content": "overwritten"}),
        json.dumps({"op": "write", "path": "./users.py", "content": "overwritten"}),
        json.dumps({"op": "write", "path": "users.py", "content": "文" * (MAX_FILE_BYTES // 3 + 1)}),
        json.dumps({"op": "write", "path": "users.py", "content": "\ud800"}),
    )
    assert all(environment.execute({"command": command})["returncode"] != 0 for command in commands)
    assert environment.execute({"command": '{"op":"list"}'}, cwd="other")["returncode"] != 0
    assert _execute(environment, "read", path="users.py")["returncode"] != 0
    assert _execute(environment, "read", path="large.py")["returncode"] != 0
    assert editable.read_text(encoding="utf-8") == outside.read_text(encoding="utf-8") == "original"
    assert environment.changed_files == ()


def test_detects_reverts_before_submission(tmp_path):
    (tmp_path / "users.py").write_bytes(b"original\r\n")
    environment = DevelopmentEnvironment(tmp_path, readable_files=("users.py",), editable_files=("users.py",))
    assert _execute(environment, "write", path="users.py", content="candidate\n")["returncode"] == 0
    assert environment.changed_files == ("users.py",)
    assert _execute(environment, "write", path="users.py", content="original\r\n")["returncode"] == 0
    assert environment.changed_files == ()
    assert _execute(environment, "submit")["returncode"] != 0


def test_search_reads_and_patches_a_file_beyond_the_whole_file_limit(tmp_path):
    source = tmp_path / "core.py"
    prefix = b"# an unrelated comment\r\n" * 4000
    original = b"def draw():\r\n    return 'red'\r\n"
    source.write_bytes(prefix + original)
    (tmp_path / "private.py").write_text("def draw(): pass", encoding="utf-8")
    environment = DevelopmentEnvironment(tmp_path, readable_files=("core.py",), editable_files=("core.py",))

    assert source.stat().st_size > MAX_FILE_BYTES
    assert _execute(environment, "read", path="core.py")["returncode"] != 0
    assert _execute(environment, "search", query="def draw")["output"] == "core.py:4001: def draw():"
    assert _execute(environment, "read_lines", path="core.py", start_line=4001, end_line=4002)["output"] == (
        "4001: def draw():\n4002:     return 'red'"
    )

    result = _execute(environment, "replace", path="core.py", old="def draw():\n    return 'red'",
                      new="def draw():\n    return 'green'")
    assert result["returncode"] == 0
    assert source.read_bytes() == prefix + original.replace(b"red", b"green")
    assert environment.changed_files == ("core.py",)


def test_rejects_ambiguous_replacements_and_invalid_line_operations(tmp_path):
    (tmp_path / "source.py").write_text("aaaa", encoding="utf-8")
    (tmp_path / "readonly.py").write_text("readonly", encoding="utf-8")
    environment = DevelopmentEnvironment(
        tmp_path, readable_files=("source.py", "readonly.py"), editable_files=("source.py",)
    )

    assert _execute(environment, "replace", path="source.py", old="aaa", new="changed")["returncode"] != 0
    assert _execute(environment, "replace", path="readonly.py", old="readonly", new="changed")["returncode"] != 0
    assert _execute(environment, "read_lines", path="source.py", start_line=True, end_line=1)["returncode"] != 0
    assert _execute(environment, "read_lines", path="source.py", start_line=1, end_line=101)["returncode"] != 0
    assert _execute(environment, "search", query="two\nlines")["returncode"] != 0
    assert environment.changed_files == ()


def test_project_paths_reject_parent_redirects_and_windows_aliases(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    alias = repo / "alias"
    try:
        alias.symlink_to(other, target_is_directory=True)
    except OSError:
        alias.mkdir()
        original_resolve = Path.resolve

        def resolve_with_alias(path, *, strict=False):
            if path == alias:
                return other.resolve(strict=True)
            return original_resolve(path, strict=strict)

        monkeypatch.setattr(Path, "resolve", resolve_with_alias)

    for name in ("alias/file.py", "../other/file.py", "file.py:stream", "NUL.py", "file.py.", ".git/index.py"):
        with pytest.raises(ValueError):
            resolve_project_file(repo, name)

    assert resolve_project_file(repo, "new/valid.py") == repo / "new" / "valid.py"


def test_project_paths_reject_hard_links(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "file.py"
    outside.write_text("original", encoding="utf-8")
    alias = repo / "file.py"
    try:
        os.link(outside, alias)
    except OSError:
        alias.write_bytes(outside.read_bytes())
        original_lstat = Path.lstat

        def lstat_with_link_count(path):
            info = original_lstat(path)
            if path != alias:
                return info
            fields = list(info)
            fields[3] = 2
            return os.stat_result(fields)

        monkeypatch.setattr(Path, "lstat", lstat_with_link_count)

    with pytest.raises(ValueError, match="hard links"):
        resolve_project_file(repo, "file.py")
