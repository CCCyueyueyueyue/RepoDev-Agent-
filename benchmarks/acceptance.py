"""Run independent acceptance checks against a local benchmark checkout."""

import argparse
import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path


def click_stdin_suite():
    import click
    from click.testing import CliRunner

    @click.command()
    @click.argument("source", type=click.File("r"))
    def copy_lines(source):
        for line in source:
            click.echo(line, nl=False)

    @click.command()
    @click.option("--hide-input", is_flag=True)
    def ask_for_name(hide_input):
        click.prompt("Name", hide_input=hide_input)

    class ClickStdinAcceptance(unittest.TestCase):
        def assert_copied(self, result, expected):
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertEqual(result.stdout, expected)
            self.assertEqual(result.stderr, "")

        def test_copies_multiple_lines_from_stdin(self):
            payload = "first line\nlast line without a newline"
            result = CliRunner().invoke(copy_lines, ["-"], input=payload)
            self.assert_copied(result, payload)

        def test_empty_stdin_exits_successfully(self):
            result = CliRunner().invoke(copy_lines, ["-"], input="")
            self.assert_copied(result, "")

        def test_reading_a_regular_file_still_works(self):
            payload = "file line one\nfile line two\n"
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "input.txt"
                path.write_text(payload, encoding="utf-8", newline="\n")
                result = CliRunner().invoke(copy_lines, [str(path)])
            self.assert_copied(result, payload)

        def test_prompt_without_input_still_aborts(self):
            for args in ([], ["--hide-input"]):
                with self.subTest(args=args):
                    result = CliRunner().invoke(ask_for_name, args, input="")
                    self.assertEqual(result.exit_code, 1, result.output)
                    self.assertIn("Aborted!", result.stderr)

    return unittest.defaultTestLoader.loadTestsFromTestCase(ClickStdinAcceptance)


def packaging_markers_suite():
    from packaging.markers import InvalidMarker, Marker

    class PackagingMarkersAcceptance(unittest.TestCase):
        def assert_lock_marker(self, expression, expected, environment=None):
            try:
                actual = Marker(expression).evaluate(environment, context="lock_file")
            except InvalidMarker as error:
                self.fail(f"Lock-file marker rejected: {error}")
            self.assertIs(actual, expected)

        def test_extras_uses_set_membership(self):
            environment = {"extras": {"pdf-tools", "network"}}
            self.assert_lock_marker('"pdf-tools" in extras', True, environment)
            self.assert_lock_marker('"pdf" in extras', False, environment)

        def test_dependency_group_normalization_and_negation(self):
            environment = {"dependency_groups": {"doc-check"}}
            self.assert_lock_marker('"DOC_check" in dependency_groups', True, environment)
            self.assert_lock_marker('"lint" not in dependency_groups', True, environment)

        def test_unspecified_lock_file_sets_are_empty(self):
            self.assert_lock_marker('"charts" in extras or "build" in dependency_groups', False)

        def test_legacy_extra_remains_compatible(self):
            self.assertTrue(Marker('extra == "DOC_check"').evaluate({"extra": "doc-check"}))

        def test_unknown_marker_variable_is_still_rejected(self):
            with self.assertRaises(InvalidMarker):
                Marker('"pdf-tools" in unknown_group')

    return unittest.defaultTestLoader.loadTestsFromTestCase(PackagingMarkersAcceptance)


CASES = {
    "click-2939": ("click", click_stdin_suite),
    "packaging-885": ("packaging", packaging_markers_suite),
}


class _AcceptanceResult(unittest.TextTestResult):
    _precedence = {"passed": 0, "skipped": 1, "failed": 2, "error": 3}

    def __init__(self, stream, descriptions, verbosity):
        super().__init__(stream, descriptions, verbosity)
        self.cases: dict[str, dict[str, str]] = {}

    def _record(self, test, status: str, message: str = "") -> None:
        # Report each top-level test once, including failures from its subtests.
        test = getattr(test, "test_case", test)
        test_id = test.id().removeprefix(f"{type(test).__module__}.").rsplit(".<locals>.", 1)[-1]
        entry = self.cases.setdefault(test_id, {"id": test_id, "status": status, "message": ""})
        if self._precedence[status] > self._precedence[entry["status"]]:
            entry["status"] = status
        if message:
            entry["message"] = "\n".join(filter(None, (entry["message"], message)))

    def addSuccess(self, test):
        super().addSuccess(test)
        self._record(test, "passed")

    def addFailure(self, test, error):
        super().addFailure(test, error)
        self._record(test, "failed", self.failures[-1][1])

    def addError(self, test, error):
        super().addError(test, error)
        self._record(test, "error", self.errors[-1][1])

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._record(test, "skipped", reason)

    def addExpectedFailure(self, test, error):
        super().addExpectedFailure(test, error)
        self._record(test, "skipped", self.expectedFailures[-1][1])

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._record(test, "failed", "Unexpected success")

    def addSubTest(self, test, subtest, error):
        super().addSubTest(test, subtest, error)
        if error is None:
            return
        if issubclass(error[0], test.failureException):
            self._record(test, "failed", f"{subtest}\n{self.failures[-1][1]}")
        else:
            self._record(test, "error", f"{subtest}\n{self.errors[-1][1]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("checkout", type=Path, help="Path to the local upstream checkout")
    parser.add_argument("--report-json", type=Path, help="Write per-test results to this path")
    args = parser.parse_args()
    package, build_suite = CASES[args.case]
    source = args.checkout.resolve() / "src"
    expected_module = source / package / "__init__.py"
    if not expected_module.is_file():
        parser.error(f"Expected a checkout containing {expected_module}")

    sys.path.insert(0, str(source))
    module = importlib.import_module(package)
    if Path(module.__file__).resolve() != expected_module.resolve():
        parser.error(f"Expected {package} from {source}, imported {module.__file__}")
    result = unittest.TextTestRunner(verbosity=2, resultclass=_AcceptanceResult).run(build_suite())
    if args.report_json is not None:
        report = {"cases": list(result.cases.values())}
        args.report_json.write_text(json.dumps(report, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
