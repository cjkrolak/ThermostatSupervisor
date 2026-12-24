#!/usr/bin/env python3
"""
Unit test for YAML linting CI workflow validation.
Tests that yamllint configuration works and catches common YAML issues.
"""

# built-in imports
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# third-party imports
import yaml

# local imports
from src import utilities as util
from tests import unit_test_common as utc
from tests.test_fork_workflows import find_bash


def _is_yamlfix_available():
    """Check if yamlfix command is available in the system."""
    return shutil.which("yamlfix") is not None


class TestYamlWorkflowShellAvailability(unittest.TestCase):
    """Verify shell-dependent workflow checks handle unavailable Bash."""

    def test_shell_workflow_checks_skip_without_bash(self) -> None:
        """Both shell-dependent checks skip when no working Bash is found."""
        case = TestYamlLintWorkflow()
        with patch(f"{__name__}.find_bash", return_value=None):
            for check in (
                case.test_detect_yaml_changes,
                case.test_shared_action_branch_must_be_configured,
            ):
                with self.subTest(check=check.__name__):
                    with self.assertRaises(unittest.SkipTest):
                        check()


class TestYamlLintWorkflow(utc.UnitTest):
    """Test YAML linting workflow functionality."""

    def require_bash(self) -> str:
        """Skip shell execution tests when no working Bash is available."""
        bash = find_bash()
        if bash is None:
            self.skipTest("A working Bash is required to exercise workflow scripts")
        return bash

    def setUp(self):
        """Set up test environment."""
        self.repo_root = Path(__file__).parent.parent
        self.yamllint_config = self.repo_root / ".yamllint"
        self.yaml_quality_workflow = (
            self.repo_root / ".github" / "workflows" / "yaml-quality.yml"
        )
        self.workflow = yaml.load(
            self.yaml_quality_workflow.read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        self.trigger_ado_workflow = (
            self.repo_root / ".github" / "workflows" / "trigger-ado-tests.yml"
        )
        self.github_unit_tests_workflow = (
            self.repo_root / ".github" / "workflows" / "github-unit-tests.yml"
        )
        self.ado_pipeline = self.repo_root / ".github" / "azure-pipelines.yml"

    def test_yamllint_config_exists(self):
        """Test that yamllint configuration file exists."""
        self.assertTrue(
            self.yamllint_config.exists(), "yamllint configuration file should exist"
        )

    def test_yaml_quality_workflow_exists(self):
        """Test that the shared YAML quality workflow exists."""
        self.assertTrue(
            self.yaml_quality_workflow.exists(),
            "yaml quality workflow file should exist",
        )

    def test_shared_yaml_actions_use_configured_branch(self) -> None:
        """Both jobs call the shared actions using a repository variable."""
        for job, action in (
            ("yamllint", "yamllint"),
            ("yamlfix", "yaml-formatter"),
        ):
            with self.subTest(job=job):
                steps = self.workflow["jobs"][job]["steps"]
                self.assertEqual(
                    steps[0]["with"]["repository"], "cjkrolak/shared_workflows"
                )
                self.assertEqual(
                    steps[0]["with"]["ref"], "${{ vars.SHARED_ACTION_BRANCH }}"
                )
                self.assertEqual(steps[0]["with"]["path"], "shared-workflows")
                self.assertEqual(steps[0]["with"]["persist-credentials"], "false")
                self.assertEqual(
                    steps[1]["uses"], f"./shared-workflows/actions/{action}"
                )

    def test_yaml_quality_workflow_pr_trigger(self) -> None:
        """Run quality checks only for YAML changes in PRs into develop."""
        triggers = self.workflow["on"]
        yaml_paths = ["**/*.yml", "**/*.yaml"]
        self.assertEqual(list(triggers), ["pull_request"])
        self.assertEqual(triggers["pull_request"]["branches"], ["develop"])
        self.assertEqual(triggers["pull_request"]["paths"], yaml_paths)
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        for job in ("yamllint", "yamlfix"):
            self.assertEqual(
                self.workflow["jobs"][job]["if"],
                "needs.changes.outputs.yaml == 'true'",
            )

    def test_yaml_formatter_receives_existing_token(self) -> None:
        """Pass the existing formatter secret through the shared action input."""
        formatter = self.workflow["jobs"]["yamlfix"]["steps"][1]
        self.assertEqual(
            formatter["with"]["yaml_formatter_token"],
            "${{ secrets.THERMOSTATSUPERVISOR_PR }}",
        )

    def test_detect_yaml_changes(self) -> None:
        """Only added or modified YAML files enable checks on pull requests."""
        bash = self.require_bash()
        steps = self.workflow["jobs"]["changes"]["steps"]
        script = next(step["run"] for step in steps if step.get("id") == "changes")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def git(*args: str) -> str:
                return subprocess.check_output(
                    ["git", *args], cwd=root, text=True, stderr=subprocess.PIPE
                ).strip()

            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            (root / "existing.yml").write_text("value: old\n", encoding="utf-8")
            (root / "existing.txt").write_text("text\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "base")
            base_sha = git("rev-parse", "HEAD")

            cases = (
                ("add YAML", "new.yaml", "add", "yaml=true"),
                ("modify YAML", "existing.yml", "modify", "yaml=true"),
                ("delete YAML", "existing.yml", "delete", "yaml=false"),
                ("add text", "new.txt", "add", "yaml=false"),
                ("rename to YAML", "new.yaml", "rename", "yaml=true"),
            )
            for label, name, operation, expected in cases:
                with self.subTest(case=label):
                    if operation == "delete":
                        (root / name).unlink()
                    elif operation == "rename":
                        (root / "existing.txt").rename(root / name)
                    else:
                        path = root / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text("value: new\n", encoding="utf-8")
                    git("add", "-A")
                    git("commit", "-qm", label)
                    output = root / "output"
                    subprocess.run(
                        [bash, "-e", "-c", script],
                        cwd=root,
                        env=os.environ
                        | {
                            "BASE_SHA": base_sha,
                            "HEAD_SHA": git("rev-parse", "HEAD"),
                            "GITHUB_OUTPUT": str(output),
                        },
                        check=True,
                    )
                    self.assertEqual(
                        output.read_text(encoding="utf-8").strip(), expected
                    )
                    git("reset", "--hard", base_sha)
                    git("clean", "-fdq")

    def test_shared_action_branch_must_be_configured(self) -> None:
        """Require an explicit trusted shared-action ref before running checks."""
        bash = self.require_bash()
        steps = self.workflow["jobs"]["changes"]["steps"]
        script = next(
            step["run"]
            for step in steps
            if step.get("name") == "Validate shared action branch"
        )
        for branch, expected in (("", 1), ("develop", 0)):
            with self.subTest(branch=branch):
                result = subprocess.run(
                    [bash, "-e", "-c", script],
                    env=os.environ | {"SHARED_ACTION_BRANCH": branch},
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, expected)

    def test_yamllint_config_is_valid(self):
        """Test that yamllint configuration is valid YAML."""
        result = subprocess.run(
            [
                "yamllint",
                "--config-file",
                str(self.yamllint_config),
                "--format",
                "parsable",
                str(self.yamllint_config),
            ],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
        )
        output = result.stdout + result.stderr
        self.assertEqual(
            result.returncode,
            0,
            f"yamllint config should be valid:\n{output}",
        )

    def test_yaml_quality_workflow_is_valid(self):
        """Test that the YAML quality workflow passes its own linting."""
        result = subprocess.run(
            [
                "yamllint",
                "--config-file",
                str(self.yamllint_config),
                "--format",
                "parsable",
                str(self.yaml_quality_workflow),
            ],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
        )
        output = result.stdout + result.stderr
        self.assertEqual(
            result.returncode,
            0,
            f"yaml quality workflow should pass linting:\n{output}",
        )

    def test_trigger_ado_workflow_exists(self):
        """Test that trigger-ado-tests workflow file exists."""
        self.assertTrue(
            self.trigger_ado_workflow.exists(),
            "trigger-ado-tests workflow file should exist",
        )

    def test_trigger_ado_workflow_is_valid(self):
        """Test that trigger-ado-tests workflow file passes linting."""
        result = subprocess.run(
            [
                "yamllint",
                "--config-file",
                str(self.yamllint_config),
                "--format",
                "parsable",
                str(self.trigger_ado_workflow),
            ],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
        )
        output = result.stdout + result.stderr
        self.assertEqual(
            result.returncode,
            0,
            f"trigger-ado-tests workflow should pass linting:\n{output}",
        )

    def test_github_unit_tests_workflow_exists(self):
        """Test that github-unit-tests workflow file exists."""
        self.assertTrue(
            self.github_unit_tests_workflow.exists(),
            "github-unit-tests workflow file should exist",
        )

    def test_github_unit_tests_workflow_is_valid(self):
        """Test that github-unit-tests workflow file passes linting."""
        result = subprocess.run(
            [
                "yamllint",
                "--config-file",
                str(self.yamllint_config),
                "--format",
                "parsable",
                str(self.github_unit_tests_workflow),
            ],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
        )
        output = result.stdout + result.stderr
        self.assertEqual(
            result.returncode,
            0,
            f"github-unit-tests workflow should pass linting:\n{output}",
        )

    def test_github_unit_tests_lint_bypass_conditions(self):
        """Test github-unit-tests workflow skips post-lint steps on lint failure."""
        content = self.github_unit_tests_workflow.read_text(encoding="utf-8")
        # Lint step must have an id so subsequent steps can reference it
        self.assertIn(
            "id: lint",
            content,
            "github-unit-tests workflow should assign id 'lint' to the lint step",
        )
        post_lint_steps = [
            "Upload coverage reports",
            "Upload coverage to GitHub",
            "Trigger SonarQube workflow",
        ]
        for step_name in post_lint_steps:
            self.assertRegex(
                content,
                rf"- name: {re.escape(step_name)}\n"
                r"(?:[ ]{8,}.*\n)*?[ ]{8,}if: (?:>-\n[ ]{10,})?"
                r"steps\.lint\.outcome == 'success'",
                f"github-unit-tests step '{step_name}' should be gated with "
                "if: steps.lint.outcome == 'success'",
            )

    def test_ado_pipeline_lint_bypass_conditions(self):
        """Test that ADO pipeline skips post-lint steps on lint failure."""
        content = self.ado_pipeline.read_text()
        # Lint step must set the lintPassed variable on success
        self.assertIn(
            "##vso[task.setvariable variable=lintPassed]true",
            content,
            "ADO pipeline lint step should set lintPassed variable on success",
        )
        post_lint_steps = [
            "Publish Code Coverage Results to ADO",
            "Upload Coverage Data to GitHub Gist",
            "Trigger SonarQube GitHub Workflow",
        ]
        for step_name in post_lint_steps:
            # condition may be inline or a multiline block scalar (>-)
            self.assertRegex(
                content,
                rf"displayName: {re.escape(step_name)}\n"
                r"(?:[ ]{4,}.*\n)*?[ ]{4,}condition: "
                r"(?:>-\n[ ]{14,}|)"
                r"and\(succeededOrFailed\(\), "
                r"eq\(variables\['lintPassed'\], 'true'\)\)",
                f"ADO pipeline step '{step_name}' should be gated with "
                "condition: and(succeededOrFailed(), "
                "eq(variables['lintPassed'], 'true'))",
            )

    def test_yamllint_catches_common_issues(self):
        """Test that yamllint catches common formatting issues."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yml", delete=False) as f:
            # Create a YAML file with intentional issues
            f.write("key: value with trailing spaces   \n")
            f.write(
                "another_key: very long line that exceeds the maximum "
                "line length configured in yamllint config which "
                "should trigger an error\n"
            )
            f.write("missing_newline_at_end: true")
            temp_file = f.name

        try:
            result = subprocess.run(
                [
                    "yamllint",
                    "--config-file",
                    str(self.yamllint_config),
                    "--format",
                    "parsable",
                    temp_file,
                ],
                capture_output=True,
                text=True,
            )
            output = result.stdout + result.stderr
            # Should fail due to issues
            self.assertNotEqual(
                result.returncode,
                0,
                f"yamllint should catch formatting issues:\n{output}",
            )
            # Should report specific issues
            self.assertIn("trailing-spaces", output)
            self.assertIn("line-length", output)
            self.assertIn("new-line-at-end-of-file", output)
        finally:
            os.unlink(temp_file)

    @unittest.skipIf(not _is_yamlfix_available(), "yamlfix not available")
    def test_yamlfix_command_available(self):
        """Test that yamlfix command is available."""
        result = subprocess.run(
            ["yamlfix", "--version"], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, "yamlfix command should be available")

    @unittest.skipIf(not _is_yamlfix_available(), "yamlfix not available")
    def test_yamlfix_can_fix_issues(self):
        """Test that yamlfix can fix common YAML formatting issues."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yml", delete=False) as f:
            # Create a YAML file with issues that yamlfix can fix
            f.write("version: 2\n")
            f.write("jobs:\n")
            f.write("  build:\n")
            f.write("    runs-on: ubuntu-latest")  # missing newline
            temp_file = f.name

        try:
            # Check that yamlfix detects issues
            check_result = subprocess.run(
                ["yamlfix", "--check", temp_file], capture_output=True, text=True
            )
            self.assertNotEqual(
                check_result.returncode, 0, "yamlfix should detect formatting issues"
            )

            # Apply fixes
            fix_result = subprocess.run(
                ["yamlfix", temp_file], capture_output=True, text=True
            )
            self.assertEqual(
                fix_result.returncode,
                0,
                f"yamlfix should fix issues: {fix_result.stderr}",
            )

            # Verify file was fixed
            verify_result = subprocess.run(
                ["yamlfix", "--check", temp_file], capture_output=True, text=True
            )
            self.assertEqual(
                verify_result.returncode,
                0,
                "yamlfix should report no issues after fixing",
            )
        finally:
            os.unlink(temp_file)


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
