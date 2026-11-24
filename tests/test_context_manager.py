import json
from pathlib import Path

import pytest

from repodev.context.manager import collect_context


def test_collects_only_repository_guidance_and_test_config(tmp_path):
    (tmp_path / "AGENTS.md").write_text("Run test checks before submitting.", encoding="utf-8")
    (tmp_path / "README.md").write_text("# 开发说明\n保留中文说明。", encoding="utf-8")
    (tmp_path / "README.rst").write_text("Alternate overview", encoding="utf-8")
    (tmp_path / ".env").write_text("A_PRIVATE_FILE=unrelated", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "context-fixture"\n'
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n'
        '[tool.packaging]\nindex = "unrelated-index"\n',
        encoding="utf-8",
    )
    (tmp_path / "setup.cfg").write_text("[metadata]\nname = ignored\n[tool:pytest]\naddopts = -q\n", encoding="utf-8")

    context = collect_context(tmp_path)

    assert [source.path for source in context.sources] == ["AGENTS.md", "pyproject.toml", "setup.cfg", "README.md"]
    rendered = context.render()
    assert "保留中文说明" in rendered
    assert "testpaths" in rendered and "addopts" in rendered
    assert "unrelated" not in rendered
    assert "context-fixture" not in rendered and "ignored" not in rendered
    assert json.loads(json.dumps(context.snapshot()))["sources"][-1]["path"] == "README.md"


def test_context_respects_character_budget_for_multibyte_sources(tmp_path):
    (tmp_path / "AGENTS.md").write_text("处理🙂中文" * 200, encoding="utf-8-sig")
    (tmp_path / "README.md").write_text("This lower priority file is beyond the remaining budget.", encoding="utf-8")

    context = collect_context(tmp_path, max_chars=41)

    assert len(context.render()) == 41
    assert len(context.sources) == 1
    assert context.sources[0].truncated
    assert "\ufffd" not in context.render() and "\ufeff" not in context.render()


def test_missing_sources_and_empty_budget_are_supported(tmp_path):
    assert collect_context(tmp_path).sources == ()
    (tmp_path / "README.rst").write_text("Overview", encoding="utf-8")
    assert collect_context(tmp_path).sources[0].path == "README.rst"
    assert collect_context(tmp_path, max_chars=0).render() == ""
    with pytest.raises(ValueError, match="max_chars"):
        collect_context(tmp_path, max_chars=-1)


def test_context_does_not_follow_redirected_allowlist_entries(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "outside.md"
    outside.write_text("outside repository", encoding="utf-8")
    private = repo / ".env"
    private.write_text("private file inside repository", encoding="utf-8")
    redirects = {repo / "AGENTS.md": outside, repo / "README.md": private}
    try:
        for path, destination in redirects.items():
            path.symlink_to(destination)
    except OSError as error:
        if getattr(error, "winerror", None) != 1314:
            raise
        # Exercise redirect handling when the Windows process lacks symlink privileges.
        for path in redirects:
            if not path.exists():
                path.write_text("regular file standing in for the redirected entry", encoding="utf-8")
        original_resolve = Path.resolve

        def resolve(path, *, strict=False):
            if path in redirects:
                return redirects[path]
            return original_resolve(path, strict=strict)

        monkeypatch.setattr(Path, "resolve", resolve)

    assert collect_context(repo).sources == ()
