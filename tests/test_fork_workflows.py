"""Regression tests for fork-compatible GitHub Actions workflows."""

# built-in imports
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


def find_bash() -> str | None:
    """Find a working Bash, including Git for Windows when WSL is unavailable."""
    candidates = [shutil.which("bash")]
    if sys.platform == "win32":
        git = shutil.which("git")
        if git:
            candidates.append(str(Path(git).parent.parent / "bin" / "bash.exe"))
        for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if os.environ.get(variable):
                candidates.append(
                    str(Path(os.environ[variable]) / "Git" / "bin" / "bash.exe")
                )
    for candidate in filter(None, candidates):
        candidate = os.path.abspath(candidate)
        try:
            result = subprocess.run(
                [candidate, "-c", 'printf "%s" "$BASH_VERSION"'],
                capture_output=True,
                check=False,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0 and result.stdout:
            return candidate
    return None


class TestForkWorkflows(unittest.TestCase):
    """Exercise toggle scripts and verify privileged steps are fork-gated."""

    def require_bash(self) -> str:
        """Skip shell execution tests when no working Bash is available."""
        bash = find_bash()
        if bash is None:
            self.skipTest("A working Bash is required to exercise workflow scripts")
        return bash

    def test_toggle_scripts_handle_configuration(self) -> None:
        """GitHub defaults to enabled; Azure requires explicit configuration."""
        bash = self.require_bash()
        cases = [
            ("github-unit-tests.yml", "check-toggle", "USE_GITHUB_TESTS", "true"),
            ("trigger-ado-tests.yml", "check-ado-toggle", "USE_ADO_TESTS", None),
        ]
        for filename, job, variable, default in cases:
            script = load_steps(filename, job)[0]["run"]
            values = [
                ("true", "true"),
                ("false", "false"),
                ("", default),
                ("unexpected", None),
            ]
            for value, expected in values:
                with self.subTest(workflow=filename, value=value):
                    with tempfile.TemporaryDirectory(
                        prefix="workflow test "
                    ) as directory:
                        env = os.environ | {
                            variable: value,
                            "UNTRUSTED_PR": "false",
                            "GITHUB_OUTPUT": "output",
                        }
                        result = subprocess.run(
                            [bash, "-e", "-c", script],
                            cwd=directory,
                            env=env,
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            check=False,
                        )
                        if expected is None:
                            self.assertNotEqual(result.returncode, 0)
                            self.assertIn("::error::", result.stdout)
                        else:
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertIn(
                                f"should-run={expected}",
                                (Path(directory) / "output").read_text(
                                    encoding="utf-8"
                                ),
                            )

    def test_external_prs_run_native_tests_and_skip_azure(self) -> None:
        """External PR behavior does not depend on unavailable toggles."""
        bash = self.require_bash()
        cases = [
            ("github-unit-tests.yml", "check-toggle", "USE_GITHUB_TESTS", "true"),
            ("trigger-ado-tests.yml", "check-ado-toggle", "USE_ADO_TESTS", "false"),
        ]
        for filename, job, variable, expected in cases:
            step = load_steps(filename, job)[0]
            self.assertIn(FORK_CHECK, step["env"]["UNTRUSTED_PR"])
            self.assertIn("dependabot[bot]", step["env"]["UNTRUSTED_PR"])
            for value in ("", "true", "false", "invalid"):
                with (
                    self.subTest(workflow=filename, value=value),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    env = os.environ | {
                        variable: value,
                        "UNTRUSTED_PR": "true",
                        "GITHUB_OUTPUT": "output",
                    }
                    result = subprocess.run(
                        [bash, "-e", "-c", step["run"]],
                        cwd=directory,
                        env=env,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    output = (Path(directory) / "output").read_text(encoding="utf-8")
                    self.assertIn(f"should-run={expected}", output)
                    if job == "check-toggle":
                        self.assertIn("untrusted=true", output)

    def test_missing_azure_pat_fails(self) -> None:
        """Enabled Azure tests cannot silently succeed without their PAT."""
        bash = self.require_bash()
        steps = load_steps("trigger-ado-tests.yml", "trigger-ado-pipeline")
        script = named_step(steps, "Trigger ADO Pipeline")["run"]
        result = subprocess.run(
            [bash, "-e", "-c", script],
            env=os.environ | {"AZURE_DEVOPS_PAT": ""},
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("::error::", result.stdout)

    def test_black_checks_forks_without_writeback(self) -> None:
        """Forks use the default token and a failing read-only Black check."""
        for filename, job, command in [
            ("black-reformatter.yml", "linter_name", "black --check"),
        ]:
            with self.subTest(workflow=filename):
                steps = load_steps(filename, job)
                self.assertIn("github.token", steps[0]["with"]["token"])
                check = named_step(steps, "Check formatting on fork pull requests")
                self.assertIn(FORK_CHECK, check["if"])
                self.assertIn("dependabot[bot]", check["if"])
                self.assertIn(command, check["run"])
                self.assertNotIn("continue-on-error", check)
                for step in steps:
                    if step.get("name", "").startswith("Check ") and step != check:
                        self.assertIn(FORK_CHECK, step["if"])
                    name = step.get("name", "")
                    if name.startswith(("Format ", "Commit ", "Create ")):
                        self.assertIn(FORK_CHECK, step["if"])
                        self.assertIn("dependabot[bot]", step["if"])

    def test_black_check_distinguishes_changes_from_errors(self) -> None:
        """Only Black's formatting status enables auto-formatting."""
        bash = self.require_bash()
        steps = load_steps("black-reformatter.yml", "linter_name")
        script = named_step(steps, "Check Python files with black")["run"]
        for status, expected in [(0, "false"), (1, "true"), (123, None)]:
            with (
                self.subTest(status=status),
                tempfile.TemporaryDirectory(prefix="workflow test ") as directory,
            ):
                env = os.environ | {"GITHUB_ENV": "output"}
                result = subprocess.run(
                    [bash, "-e", "-c", f"black() {{ return {status}; }}\n{script}"],
                    cwd=directory,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
                if expected is None:
                    self.assertEqual(result.returncode, status)
                else:
                    self.assertEqual(result.returncode, 0)
                    content = (Path(directory) / "output").read_text(encoding="utf-8")
                    self.assertIn(f"formatted={expected}", content)

    def test_find_bash_falls_back_when_path_bash_is_broken(self) -> None:
        """Try Git Bash when the PATH Bash launcher fails."""
        broken = subprocess.CompletedProcess([], 1, "", "WSL unavailable")
        working = subprocess.CompletedProcess([], 0, "5.2", "")
        with (
            patch.object(sys, "platform", "win32"),
            patch.dict(os.environ, {}, clear=True),
            patch("shutil.which", side_effect=["wsl-bash", "/Git/cmd/git.exe"]),
            patch("subprocess.run", side_effect=[broken, working]) as run,
        ):
            self.assertEqual(find_bash(), os.path.abspath("/Git/bin/bash.exe"))
        self.assertEqual(run.call_count, 2)

    def test_find_bash_checks_git_install_directory(self) -> None:
        """Find Git Bash outside PATH after an unresponsive launcher."""
        working = subprocess.CompletedProcess([], 0, b"5.2", b"")
        with (
            patch.object(sys, "platform", "win32"),
            patch.dict(os.environ, {"ProgramFiles": "/apps"}, clear=True),
            patch("shutil.which", side_effect=["wsl-bash", None]),
            patch(
                "subprocess.run",
                side_effect=[subprocess.TimeoutExpired("wsl-bash", 10), working],
            ),
        ):
            self.assertEqual(find_bash(), os.path.abspath("/apps/Git/bin/bash.exe"))

    @unittest.skipIf(sys.platform == "win32", "Copying Bash requires Unix")
    def test_find_bash_with_relative_path_entry(self) -> None:
        """A shell found through a relative PATH works from another directory."""
        bash = shutil.which("bash")
        if bash is None:
            self.skipTest("Bash is required to exercise relative PATH discovery")
        with tempfile.TemporaryDirectory(dir=".") as directory:
            shutil.copy2(bash, Path(directory) / "bash")
            with patch.dict(os.environ, {"PATH": directory}):
                found = find_bash()
            self.assertEqual(found, os.path.abspath(Path(directory) / "bash"))
            with tempfile.TemporaryDirectory() as other_directory:
                result = subprocess.run(
                    [found, "-c", 'printf "%s" "$BASH_VERSION"'],
                    cwd=other_directory,
                    capture_output=True,
                    check=False,
                )
            self.assertEqual(result.returncode, 0)
            self.assertTrue(result.stdout)

    def test_find_bash_reports_missing_or_unusable_shell(self) -> None:
        """A missing or non-starting shell is reported as unavailable."""
        with (
            patch.object(sys, "platform", "linux"),
            patch("shutil.which", return_value=None),
        ):
            self.assertIsNone(find_bash())
        with (
            patch.object(sys, "platform", "linux"),
            patch("shutil.which", return_value="bash"),
            patch("subprocess.run", side_effect=OSError),
        ):
            self.assertIsNone(find_bash())

    def test_require_bash_skips_when_unavailable(self) -> None:
        """Only shell-dependent tests are skipped without a working Bash."""
        with patch(f"{__name__}.find_bash", return_value=None):
            with self.assertRaises(unittest.SkipTest):
                self.require_bash()

    def test_secret_dependent_steps_skip_forks(self) -> None:
        """Coverage artifacts remain available when gist uploads are skipped."""
        steps = load_steps("github-unit-tests.yml", "unit-tests")
        self.assertNotIn(FORK_CHECK, named_step(steps, "Upload coverage reports")["if"])
        for name in ("Upload coverage to GitHub", "Trigger SonarQube workflow"):
            self.assertIn(FORK_CHECK, named_step(steps, name)["if"])
            self.assertIn("dependabot[bot]", named_step(steps, name)["if"])
        env = named_step(steps, "Run unit tests with coverage")["env"]
        flags = [value for key, value in env.items() if key.startswith("ENABLE_")]
        self.assertEqual(len(flags), 7)
        for flag in flags:
            self.assertIn("needs.check-toggle.outputs.untrusted", flag)
            self.assertIn("'false'", flag)
        credentials = [value for value in env.values() if "secrets." in value]
        self.assertEqual(len(credentials), 16)
        for credential in credentials:
            self.assertIn("needs.check-toggle.outputs.untrusted", credential)
        self.assertIn("ci@example.invalid", env["GMAIL_USERNAME"])
        self.assertIn("unused-ci-placeholder", env["GMAIL_PASSWORD"])

    def test_dependency_changes_trigger_native_tests(self) -> None:
        """Dependency-only pull requests run the native unit-test workflow."""
        with (WORKFLOWS / "github-unit-tests.yml").open(encoding="utf-8") as workflow:
            config = yaml.load(workflow, Loader=yaml.BaseLoader)
        paths = config["on"]["pull_request"]["paths"]
        self.assertIn("requirements.txt", paths)
        self.assertIn("requirements_dev.txt", paths)

    def test_native_tests_target_develop_and_follow_toggle(self) -> None:
        """Relevant PRs to develop reach the native test job when enabled."""
        with (WORKFLOWS / "github-unit-tests.yml").open(encoding="utf-8") as workflow:
            config = yaml.load(workflow, Loader=yaml.BaseLoader)
        trigger = config["on"]["pull_request"]
        self.assertIn("develop", trigger["branches"])
        self.assertIn("**/*.py", trigger["paths"])
        job = config["jobs"]["unit-tests"]
        self.assertEqual(job["needs"], "check-toggle")
        self.assertEqual(job["if"], "needs.check-toggle.outputs.should-run == 'true'")

    def test_safety_skips_external_prs(self) -> None:
        """Safety uses secrets only for trusted PRs; dependency review still runs."""
        with (WORKFLOWS / "safety-scan.yml").open(encoding="utf-8") as workflow:
            safety = yaml.safe_load(workflow)
        self.assertEqual(safety["permissions"], {"contents": "read"})
        condition = safety["jobs"]["security"]["if"]
        self.assertIn(FORK_CHECK, condition)
        self.assertIn("== github.repository", condition)
        self.assertIn("dependabot[bot]", condition)
        steps = load_steps("dependency-review.yml", "dependency-review")
        self.assertTrue(
            any("dependency-review-action@" in step.get("uses", "") for step in steps)
        )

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
