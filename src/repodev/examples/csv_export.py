"""A small existing users project and independently authored CSV acceptance checks."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from typing import TypedDict


CSV_REQUEST = (
    "为用户管理项目新增 export_users_csv(users)，输入 User 列表并返回 CSV 字符串，列名为 name,email；"
    "保留中文姓名；正确转义字段中的逗号和双引号；空列表时仅输出表头；保持现有 User 和 format_user 行为"
)
READABLE_FILES = ("AGENTS.md", "README.md", "users.py")
EDITABLE_FILES = ("users.py",)

_USERS = '''\
from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    name: str
    email: str


def format_user(user: User) -> str:
    return f"{user.name} <{user.email}>"
'''

_REVIEWED_EXPORT = _USERS.replace(
    "from dataclasses import dataclass\n",
    "import csv\nfrom dataclasses import dataclass\nfrom io import StringIO\n",
) + '''\


def export_users_csv(users: list[User]) -> str:
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("name", "email"))
    writer.writerows((user.name, user.email) for user in users)
    return output.getvalue()
'''

_PROJECT_FILES = {
    "AGENTS.md": (
        "# 用户管理项目的开发规范\n\n"
        "使用 Python 标准库。保留 `User` 和 `format_user` 的签名与现有行为。\n"
    ),
    "README.md": (
        "# 用户管理示例\n\n"
        "`users.py` 定义不可变的 `User`（姓名和邮箱）与 `format_user`，用于展示用户信息。\n"
    ),
    "users.py": _USERS,
}

_ACCEPTANCE_SCRIPT = '''\
import csv
import io
import sys
import types
import unittest

users = types.ModuleType("users")
sys.modules["users"] = users
exec(compile(sys.stdin.buffer.read(), "users.py", "exec"), users.__dict__)


class CsvExportAcceptance(unittest.TestCase):
    def export_rows(self, entries):
        export = getattr(users, "export_users_csv", None)
        self.assertTrue(callable(export), "users.export_users_csv must be callable")
        text = export(entries)
        self.assertIsInstance(text, str)
        return list(csv.reader(io.StringIO(text.encode("utf-8").decode("utf-8")), strict=True))

    def test_chinese_names_and_field_order(self):
        self.assertEqual(
            self.export_rows([users.User("张三", "zhang@example.invalid"), users.User("李四", "li@example.invalid")]),
            [["name", "email"], ["张三", "zhang@example.invalid"], ["李四", "li@example.invalid"]],
        )

    def test_commas_and_quotes(self):
        entry = users.User('王, "小明"', "wang@example.invalid")
        self.assertEqual(self.export_rows([entry]), [["name", "email"], [entry.name, entry.email]])

    def test_empty_input(self):
        self.assertEqual(self.export_rows([]), [["name", "email"]])

    def test_existing_user_format(self):
        entry = users.User("张三", "zhang@example.invalid")
        self.assertEqual((entry.name, entry.email), ("张三", "zhang@example.invalid"))
        self.assertEqual(users.format_user(entry), "张三 <zhang@example.invalid>")
        with self.assertRaises(AttributeError):
            entry.name = "赵六"


unittest.main(verbosity=2)
'''

_SOURCE_LIMIT = 64 * 1024


class VerificationResult(TypedDict):
    status: str
    reviewed: bool
    source_sha256: str | None
    returncode: int | None
    output: str
    duration_seconds: float | None


def create_csv_example(repo: Path) -> None:
    """Write the original project into a fresh directory."""
    repo.mkdir(parents=True, exist_ok=True)
    if repo.is_symlink() or any(repo.iterdir()):
        raise ValueError("The CSV example requires a fresh, empty project directory.")
    for name, content in _PROJECT_FILES.items():
        with (repo / name).open("x", encoding="utf-8", newline="\n") as file:
            file.write(content)


def csv_mock_commands() -> tuple[str, ...]:
    """Supply an approved candidate through the same operations as a live model."""
    actions = (
        {"op": "list"},
        {"op": "read", "path": "users.py"},
        {"op": "write", "path": "users.py", "content": _REVIEWED_EXPORT},
        {"op": "submit"},
    )
    return tuple(json.dumps(action, ensure_ascii=False) for action in actions)


def verify_csv_example(repo: Path, *, reviewed_sha256: str | None = None) -> VerificationResult:
    """Run the fixed tests against an exact approved snapshot of users.py."""
    source_path = repo.resolve(strict=True) / "users.py"
    if source_path.resolve(strict=True) != source_path or not source_path.is_file():
        raise ValueError("The example requires a regular users.py inside its project directory.")
    with source_path.open("rb") as file:
        source = file.read(_SOURCE_LIMIT + 1)
    if len(source) > _SOURCE_LIMIT:
        raise ValueError("The CSV example source exceeds the acceptance runner limit.")

    source_sha256 = hashlib.sha256(source).hexdigest()
    if source not in (_USERS.encode("utf-8"), _REVIEWED_EXPORT.encode("utf-8")) and source_sha256 != reviewed_sha256:
        return {
            "status": "needs_review",
            "reviewed": False,
            "source_sha256": source_sha256,
            "returncode": None,
            "output": "Review users.py before running the acceptance tests.",
            "duration_seconds": None,
        }

    env = {name: os.environ[name] for name in ("SystemRoot", "WINDIR", "TEMP", "TMP") if name in os.environ}
    started = perf_counter()
    try:
        process = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", "-c", _ACCEPTANCE_SCRIPT],
            cwd=source_path.parent,
            env=env,
            input=source,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=15,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "status": "failed",
            "reviewed": True,
            "source_sha256": source_sha256,
            "returncode": None,
            "output": (exc.output or b"").decode("utf-8", errors="replace") + "\nAcceptance tests timed out.",
            "duration_seconds": perf_counter() - started,
        }
    output = process.stdout.decode("utf-8", errors="replace")
    return {
        "status": "passed" if process.returncode == 0 and "Ran 4 tests" in output else "failed",
        "reviewed": True,
        "source_sha256": source_sha256,
        "returncode": process.returncode,
        "output": output,
        "duration_seconds": perf_counter() - started,
    }
