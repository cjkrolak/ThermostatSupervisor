"""Regression tests for fork-compatible GitHub Actions workflows."""

# built-in imports
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

# third-party imports
import yaml

# local imports
from src import utilities as util

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
FORK_CHECK = "github.event.pull_request.head.repo.full_name"


def load_steps(filename: str, job: str) -> list:
    """Load a job's steps from an existing workflow."""
    with (WORKFLOWS / filename).open(encoding="utf-8") as workflow:
        return yaml.safe_load(workflow)["jobs"][job]["steps"]


def named_step(steps: list, name: str) -> dict:
    """Return a workflow step by name."""
    return next(step for step in steps if step.get("name") == name)


class TestForkWorkflows(unittest.TestCase):
    """Exercise toggle scripts and verify privileged steps are fork-gated."""

    def test_toggle_scripts_require_explicit_configuration(self) -> None:
        """Only explicit true and false values enable or disable tests."""
        cases = [
            ("github-unit-tests.yml", "check-toggle", "USE_GITHUB_TESTS"),
            ("trigger-ado-tests.yml", "check-ado-toggle", "USE_ADO_TESTS"),
        ]
        for filename, job, variable in cases:
            script = load_steps(filename, job)[0]["run"]
            values = [
                ("true", "true"),
                ("false", "false"),
                ("", None),
                ("unexpected", None),
            ]
            for value, expected in values:
                with self.subTest(workflow=filename, value=value):
                    with tempfile.NamedTemporaryFile() as output:
                        env = os.environ | {
                            variable: value,
                            "GITHUB_OUTPUT": output.name,
                        }
                        result = subprocess.run(
                            ["bash", "-e", "-c", script],
                            env=env,
                            capture_output=True,
                            text=True,
                            check=False,
                        )
                        if expected is None:
                            self.assertNotEqual(result.returncode, 0)
                            self.assertIn("::error::", result.stdout)
                        else:
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertIn(
                                f"should-run={expected}", Path(output.name).read_text()
                            )

    def test_missing_azure_pat_fails(self) -> None:
        """Enabled Azure tests cannot silently succeed without their PAT."""
        steps = load_steps("trigger-ado-tests.yml", "trigger-ado-pipeline")
        script = named_step(steps, "Trigger ADO Pipeline")["run"]
        result = subprocess.run(
            ["bash", "-e", "-c", script],
            env=os.environ | {"AZURE_DEVOPS_PAT": ""},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("::error::", result.stdout)

    def test_formatters_check_forks_without_writeback(self) -> None:
        """Forks use the default token and a failing read-only format check."""
        for filename, job, command in [
            ("black-reformatter.yml", "linter_name", "black --check"),
            ("yaml-formatter.yml", "formatter_name", "yamlfix --check"),
        ]:
            with self.subTest(workflow=filename):
                steps = load_steps(filename, job)
                self.assertIn("github.token", steps[0]["with"]["token"])
                check = named_step(steps, "Check formatting on fork pull requests")
                self.assertIn(FORK_CHECK, check["if"])
                self.assertIn(command, check["run"])
                self.assertNotIn("continue-on-error", check)
                for step in steps:
                    if step.get("name", "").startswith("Check ") and step != check:
                        self.assertIn(FORK_CHECK, step["if"])
                    name = step.get("name", "")
                    if name.startswith(("Format ", "Commit ", "Create ")):
                        self.assertIn(FORK_CHECK, step["if"])

    def test_black_check_distinguishes_changes_from_errors(self) -> None:
        """Only Black's formatting status enables auto-formatting."""
        steps = load_steps("black-reformatter.yml", "linter_name")
        script = named_step(steps, "Check Python files with black")["run"]
        for status, expected in [(0, "false"), (1, "true"), (123, None)]:
            with self.subTest(status=status), tempfile.NamedTemporaryFile() as output:
                env = os.environ | {"GITHUB_ENV": output.name}
                result = subprocess.run(
                    ["bash", "-e", "-c", f"black() {{ return {status}; }}\n{script}"],
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if expected is None:
                    self.assertEqual(result.returncode, status)
                else:
                    self.assertEqual(result.returncode, 0)
                    content = Path(output.name).read_text()
                    self.assertIn(f"formatted={expected}", content)

    def test_secret_dependent_steps_skip_forks(self) -> None:
        """Coverage artifacts remain available when gist uploads are skipped."""
        steps = load_steps("github-unit-tests.yml", "unit-tests")
        self.assertNotIn(FORK_CHECK, named_step(steps, "Upload coverage reports")["if"])
        for name in ("Upload coverage to GitHub", "Trigger SonarQube workflow"):
            self.assertIn(FORK_CHECK, named_step(steps, name)["if"])

    def test_fork_version_and_package_steps_are_read_only(self) -> None:
        """Fork version checks do not commit, and PR builds do not publish."""
        steps = load_steps("auto-version-increment.yml", "version-check")
        fork_step = named_step(steps, "Check version on fork pull requests")
        self.assertIn("--dry-run", fork_step["run"])
        self.assertIn(FORK_CHECK, named_step(steps, "Push version increment")["if"])
        steps = load_steps("python-publish.yml", "deploy")
        publish = named_step(steps, "Publish package")
        self.assertIn("github.event_name == 'release'", publish["if"])


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
