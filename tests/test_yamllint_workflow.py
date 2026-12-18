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

# third-party imports
import yaml

# local imports
from src import utilities as util
from tests import unit_test_common as utc


def _is_yamlfix_available():
    """Check if yamlfix command is available in the system."""
    return shutil.which("yamlfix") is not None


class TestYamlLintWorkflow(utc.UnitTest):
    """Test YAML linting workflow functionality."""

    def setUp(self):
        """Set up test environment."""
        self.repo_root = Path(__file__).parent.parent
        self.yamllint_config = self.repo_root / ".yamllint"
        self.yamllint_workflow = (
            self.repo_root / ".github" / "workflows" / "yamllint.yml"
        )
        self.yaml_formatter_workflow = (
            self.repo_root / ".github" / "workflows" / "yaml-formatter.yml"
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

    def test_yamllint_workflow_exists(self):
        """Test that yamllint workflow file exists."""
        self.assertTrue(
            self.yamllint_workflow.exists(), "yamllint workflow file should exist"
        )

    def test_yaml_formatter_workflow_exists(self):
        """Test that yaml-formatter workflow file exists."""
        self.assertTrue(
            self.yaml_formatter_workflow.exists(),
            "yaml-formatter workflow file should exist",
        )

    def test_shared_yamllint_workflow_call(self) -> None:
        """The push lint job calls the shared workflow with local configuration."""
        workflow = yaml.load(
            self.yamllint_workflow.read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        self.assertEqual(workflow["on"], ["push"])
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        self.assertEqual(
            workflow["jobs"]["yamllint"]["uses"],
            "cjkrolak/shared_workflows/.github/workflows/yamllint.yml@develop",
        )

    def test_shared_yaml_formatter_workflow_call(self) -> None:
        """The formatter preserves its triggers and passes the optional token."""
        workflow = yaml.load(
            self.yaml_formatter_workflow.read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        self.assertEqual(
            workflow["on"]["push"]["branches"],
            ["develop", "feature/*", "bugfix/*", "hotfix/*"],
        )
        self.assertEqual(workflow["on"]["pull_request"]["branches"], ["develop"])
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        job = workflow["jobs"]["formatter_name"]
        self.assertEqual(
            job["uses"],
            "cjkrolak/shared_workflows/.github/workflows/yaml-formatter.yml@develop",
        )
        self.assertEqual(
            job["secrets"],
            {"yaml_formatter_token": "${{ secrets.THERMOSTATSUPERVISOR_PR }}"},
        )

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

    def test_yamllint_workflow_is_valid(self):
        """Test that yamllint workflow file passes its own linting."""
        result = subprocess.run(
            [
                "yamllint",
                "--config-file",
                str(self.yamllint_config),
                "--format",
                "parsable",
                str(self.yamllint_workflow),
            ],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
        )
        output = result.stdout + result.stderr
        self.assertEqual(
            result.returncode,
            0,
            f"yamllint workflow should pass linting:\n{output}",
        )

    def test_yaml_formatter_workflow_is_valid(self):
        """Test that yaml-formatter workflow file passes its own linting."""
        result = subprocess.run(
            [
                "yamllint",
                "--config-file",
                str(self.yamllint_config),
                "--format",
                "parsable",
                str(self.yaml_formatter_workflow),
            ],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
        )
        output = result.stdout + result.stderr
        self.assertEqual(
            result.returncode,
            0,
            f"yaml-formatter workflow should pass linting:\n{output}",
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
