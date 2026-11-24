"""Run fixed Git and verification commands without model-supplied arguments."""

import os
import shutil
import subprocess
from pathlib import Path


def process_environment() -> dict[str, str]:
    environment = {
        key: os.environ[key]
        for key in ("SystemRoot", "WINDIR", "SystemDrive", "ComSpec", "TEMP", "TMP", "PATH")
        if key in os.environ
    }
    environment.update({
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
    })
    return environment


def git_command() -> list[str]:
    executable = shutil.which("git")
    if executable is None:
        raise RuntimeError("Git is required to save repository snapshots and diffs.")
    return [executable, "--no-pager", "--literal-pathspecs", "-c", "core.autocrlf=false", "-c", "core.longpaths=true"]


def initialize_git(repo: Path, paths: tuple[str, ...], git: list[str], env: dict[str, str]) -> None:
    run_command(git + ["init", "-q", "--template=", "--initial-branch=main"], repo, env, check=True)
    run_command(git + ["add", "--", *paths], repo, env, check=True)
    run_command(git + [
        "-c", "user.name=RepoDev-Agent Demo", "-c", "user.email=repodev-demo@example.invalid",
        "commit", "-qm", "Initialize reviewed source snapshot",
    ], repo, env, check=True)


def run_command(
    args: list[str], cwd: Path, env: dict[str, str], *, check: bool = False,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        shell=False,
        check=check,
        timeout=15,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
