"""Regression tests for cumulative unittest result reporting."""

# built-in imports
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

# third-party imports

# local imports
from src import utilities as util
from tests import unit_test_common as utc


class CumulativeTestResultTest(unittest.TestCase):
    """Verify failure events and completed tests are counted independently."""

    def test_mixed_test_and_subtest_outcomes(self) -> None:
        """Report every failed subtest and ordinary failure exactly once."""

        class SampleTests(unittest.TestCase):
            def test_subtests(self) -> None:
                """Exercise passing, failing, erroring, and skipped subtests."""
                with self.subTest(case="pass"):
                    pass
                with self.subTest(case="fail"):
                    self.fail("subtest assertion")
                with self.subTest(case="error"):
                    raise ValueError("subtest error")
                with self.subTest(case="skip"):
                    self.skipTest("subtest skipped")
                with self.subTest(case="second error"):
                    raise RuntimeError("another error")

            def test_failure_and_teardown_error(self) -> None:
                """Generate two failure events from a single test."""
                self.addCleanup(self.raise_cleanup_error)
                self.fail("ordinary failure")

            def raise_cleanup_error(self) -> None:
                """Simulate a cleanup error."""
                raise RuntimeError("cleanup error")

            def test_success(self) -> None:
                """A successful subtest should not add a failure."""
                with self.subTest(case="success"):
                    pass

            @unittest.skip("skipped test")
            def test_skip(self) -> None:
                """Exercise a skipped test."""
                pass

        output = StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(SampleTests)
        with redirect_stdout(output), patch.object(
            utc._thread_locals, "use_runner_metrics", create=True
        ):
            result = utc.CumulativeTimeTestRunner(stream=StringIO()).run(suite)

        self.assertEqual(result.testsRun, 4)
        self.assertEqual(result.tests_completed, 4)
        self.assertEqual(result.tests_passed, 1)
        self.assertEqual(result.tests_failed, 5)
        self.assertEqual(len(result.skipped), 2)
        expected = {
            (str(test), label)
            for label, entries in (("FAIL", result.failures), ("ERROR", result.errors))
            for test, _ in entries
        }
        actual = {
            (item["name"], item["error"].split(":", 1)[0])
            for item in result.failed_tests
        }
        self.assertEqual(actual, expected)
        self.assertEqual(
            len(result.failed_tests), len(result.failures) + len(result.errors)
        )
        self.assertIn("Failed tests (5):", output.getvalue())
        self.assertIn("case='second error'", output.getvalue())

    def test_class_fixture_error_is_reported(self) -> None:
        """Report fixture errors even when no individual test starts."""

        class BrokenFixture(unittest.TestCase):
            @classmethod
            def setUpClass(cls) -> None:
                """Simulate an error before a test starts."""
                raise RuntimeError("fixture error")

            def test_never_runs(self) -> None:
                """Provide a test blocked by the fixture error."""
                pass

        output = StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(BrokenFixture)
        with redirect_stdout(output), patch.object(
            utc._thread_locals, "use_runner_metrics", create=True
        ):
            result = utc.CumulativeTimeTestRunner(stream=StringIO()).run(suite)

        self.assertEqual(result.tests_completed, 0)
        self.assertEqual(result.tests_failed, 1)
        self.assertEqual(result.failed_tests[0]["name"], str(result.errors[0][0]))
        self.assertIn("ERROR: fixture error", output.getvalue())

    def test_failfast_stops_after_first_failed_subtest(self) -> None:
        """Preserve unittest fail-fast behavior when a subtest fails."""

        class FailFastTests(unittest.TestCase):
            def test_subtests(self) -> None:
                """Stop before the second subtest."""
                with self.subTest(case=1):
                    self.fail("first")
                with self.subTest(case=2):
                    self.fail("second")

        output = StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(FailFastTests)
        with redirect_stdout(output), patch.object(
            utc._thread_locals, "use_runner_metrics", create=True
        ):
            result = utc.CumulativeTimeTestRunner(stream=StringIO(), failfast=True).run(
                suite
            )

        self.assertEqual(result.tests_completed, 1)
        self.assertEqual(result.tests_failed, 1)
        self.assertEqual(len(result.failures), 1)
        self.assertIn("case=1", result.failed_tests[0]["name"])
        self.assertNotIn("case=2", output.getvalue())


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
