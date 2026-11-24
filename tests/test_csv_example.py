import hashlib
import json

import pytest

from repodev.examples import csv_export


def test_csv_fixture_shows_the_missing_feature_then_passes_acceptance(tmp_path):
    csv_export.create_csv_example(tmp_path)
    baseline = csv_export.verify_csv_example(tmp_path)

    assert baseline["reviewed"]
    assert baseline["status"] == "failed"
    assert "FAILED (failures=3)" in baseline["output"]
    assert "test_existing_user_format" in baseline["output"]

    actions = [json.loads(command) for command in csv_export.csv_mock_commands()]
    assert [action["op"] for action in actions] == ["list", "read", "write", "submit"]
    (tmp_path / actions[2]["path"]).write_text(actions[2]["content"], encoding="utf-8", newline="\n")

    verification = csv_export.verify_csv_example(tmp_path)
    assert verification["reviewed"]
    assert verification["status"] == "passed"
    assert verification["returncode"] == 0
    assert "Ran 4 tests" in verification["output"]


def test_csv_verification_requires_a_matching_digest_for_another_candidate(tmp_path, monkeypatch):
    csv_export.create_csv_example(tmp_path)
    approved_source = json.loads(csv_export.csv_mock_commands()[2])["content"].encode("utf-8")
    source = approved_source + b"\n# Same behavior, different snapshot.\n"
    (tmp_path / "users.py").write_bytes(source)

    def fail_if_executed(*args, **kwargs):
        pytest.fail("Unreviewed source must be kept out of the test subprocess.")

    with monkeypatch.context() as patch:
        patch.setattr(csv_export.subprocess, "run", fail_if_executed)
        blocked = csv_export.verify_csv_example(tmp_path, reviewed_sha256=hashlib.sha256(approved_source).hexdigest())
    assert blocked["status"] == "needs_review"
    assert blocked["returncode"] is None
    assert blocked["source_sha256"] == hashlib.sha256(source).hexdigest()

    result = csv_export.verify_csv_example(tmp_path, reviewed_sha256=blocked["source_sha256"])
    assert result["reviewed"] and result["status"] == "passed"
