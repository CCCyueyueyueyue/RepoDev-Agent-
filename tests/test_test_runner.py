import sys

import pytest

from repodev.execution.test_runner import run_pytest, run_test_command


def test_pytest_reports_individual_results(tmp_path):
    suite = tmp_path / "test_behavior.py"
    source = (
        "import pytest\n\n"
        "def test_passes():\n"
        "    assert True\n\n"
        "def test_fails():\n"
        "    assert False, 'the behavior regressed'\n\n"
        "@pytest.mark.skip(reason='case is unavailable')\n"
        "def test_skips():\n"
        "    pass\n"
    )
    suite.write_text(source, encoding="utf-8")

    report = run_pytest(tmp_path, ("test_behavior.py",))

    assert report["status"] == "failed"
    assert report["returncode"] == 1
    assert report["duration_seconds"] > 0
    assert report["counts"] == {"total": 3, "passed": 1, "failed": 1, "error": 0, "skipped": 1}
    cases = {case["id"].rsplit("::", 1)[-1]: case for case in report["cases"]}
    assert cases["test_passes"]["status"] == "passed"
    assert cases["test_fails"]["status"] == "failed"
    assert "the behavior regressed" in cases["test_fails"]["message"]
    assert cases["test_skips"]["status"] == "skipped"
    assert "case is unavailable" in cases["test_skips"]["message"]

    suite.write_text(source.replace("False", "True"), encoding="utf-8")
    rerun = run_pytest(tmp_path, ("test_behavior.py",))

    assert rerun["status"] == "passed" and rerun["returncode"] == 0
    assert rerun["counts"] == {"total": 3, "passed": 2, "failed": 0, "error": 0, "skipped": 1}


def test_pytest_does_not_accept_zero_collected_tests(tmp_path):
    report = run_pytest(tmp_path)

    assert report["status"] == "no_tests" and report["returncode"] == 5
    assert report["counts"]["total"] == 0 and report["cases"] == []


def test_pytest_reports_collection_failure_as_error(tmp_path):
    (tmp_path / "test_invalid.py").write_text("raise RuntimeError('collection failed')\n", encoding="utf-8")

    report = run_pytest(tmp_path)

    assert report["status"] == "error" and report["returncode"] == 2
    assert report["counts"]["error"] == 1
    assert report["cases"][0]["status"] == "error"
    assert "collection failed" in report["output"]


def test_pytest_ids_are_stable_across_nested_checkouts(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text("raise RuntimeError('parent conftest was loaded')\n", encoding="utf-8")

    case_ids = []
    for name in ("baseline", "candidate"):
        checkout = tmp_path / name
        checkout.mkdir()
        (checkout / "test_behavior.py").write_text("def test_case():\n    pass\n", encoding="utf-8")
        report = run_pytest(checkout)

        assert report["status"] == "passed", report["output"]
        assert report["counts"]["total"] == 1
        case_ids.append(report["cases"][0]["id"])

    assert case_ids == ["test_behavior::test_case"] * 2


def test_pytest_counts_assertion_and_teardown_error_as_one_case(tmp_path):
    (tmp_path / "test_cleanup.py").write_text(
        "import pytest\n\n"
        "@pytest.fixture\n"
        "def cleanup():\n"
        "    yield\n"
        "    raise RuntimeError('teardown failed')\n\n"
        "def test_behavior(cleanup):\n"
        "    assert False, 'behavior regressed'\n",
        encoding="utf-8",
    )

    report = run_pytest(tmp_path)

    assert report["status"] == "error"
    assert report["counts"] == {"total": 1, "passed": 0, "failed": 0, "error": 1, "skipped": 0}
    case, = report["cases"]
    assert case["status"] == "error"
    assert "behavior regressed" in case["message"]
    assert "teardown failed" in case["message"]


def test_timeout_keeps_partial_unicode_output(tmp_path):
    command = [sys.executable, "-X", "utf8", "-c", "import time\nprint('测试开始', flush=True)\ntime.sleep(30)"]

    report = run_test_command(command, tmp_path, report_format="json", timeout_seconds=1)

    assert report["status"] == "timeout" and report["returncode"] is None
    assert report["duration_seconds"] >= 1
    assert "测试开始" in report["output"]
    assert report["cases"] == []


@pytest.mark.parametrize("report_text", [None, "{invalid", '{"cases":[{"id":"example","status":"unknown"}]}'])
def test_successful_exit_requires_a_valid_structured_report(tmp_path, report_text):
    script = "print('OK')\n"
    if report_text is not None:
        script += "from pathlib import Path\nimport sys\n"
        script += f"Path(sys.argv[-1]).write_text({report_text!r}, encoding='utf-8')\n"

    report = run_test_command([sys.executable, "-c", script], tmp_path, report_format="json")

    assert report["status"] == "error" and report["returncode"] == 0
    assert "OK" in report["output"]
    assert report["counts"]["total"] == 0 and report["cases"] == []
