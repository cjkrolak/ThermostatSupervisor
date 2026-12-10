"""Tests for the Black workflow's checkout and formatting behavior."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml


class TestBlackWorkflow(unittest.TestCase):
    """Verify token fallback and formatting checks in the workflow."""

    def setUp(self) -> None:
        """Load the workflow and index its named steps."""
        path = Path(__file__).resolve().parents[1]
        path /= ".github/workflows/black-reformatter.yml"
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.job = workflow["jobs"]["linter_name"]
        self.steps = {step.get("name", ""): step for step in self.job["steps"]}

    def test_read_only_pull_requests_cannot_push(self) -> None:
        """Missing secrets fall back to checkout credentials and check only."""
        checkout = self.job["steps"][0]
        self.assertEqual(
            checkout["with"]["token"],
            "${{ secrets.THERMOSTATSUPERVISOR_PR || github.token }}",
        )
        self.assertEqual(
            self.job["env"]["AUTO_FORMAT"],
            "${{ secrets.THERMOSTATSUPERVISOR_PR != '' }}",
        )
        for name in (
            "Check Python files with black",
            "Check Jupyter notebooks with black",
        ):
            self.assertEqual(
                self.steps[name]["continue-on-error"],
                "${{ env.AUTO_FORMAT == 'true' }}",
            )
        for name in (
            "Format Python files and Jupyter notebooks",
            "Commit changes for non-develop branches",
            "Create pull request for develop branch",
        ):
            self.assertIn("env.AUTO_FORMAT == 'true'", self.steps[name]["if"])
        commit = self.steps["Commit changes for non-develop branches"]
        self.assertEqual(
            commit["env"]["TARGET_BRANCH"],
            "${{ github.head_ref || github.ref_name }}",
        )
        self.assertIn('git push origin "HEAD:$TARGET_BRANCH"', commit["run"])

    def test_black_check_records_result_under_bash_errexit(self) -> None:
        """Both clean and unformatted output record their result under bash -e."""
        script = self.steps["Check Python files with black"]["run"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            bash_env = path / "bash_env"
            bash_env.write_text('black() { return "$BLACK_RESULT"; }\n')
            for result, formatted in ((0, "false"), (1, "true")):
                with self.subTest(result=result):
                    github_env = path / "github_env"
                    github_env.write_text("")
                    env = os.environ | {
                        "BASH_ENV": str(bash_env),
                        "BLACK_RESULT": str(result),
                        "GITHUB_ENV": str(github_env),
                    }
                    completed = subprocess.run(
                        [
                            "bash",
                            "--noprofile",
                            "--norc",
                            "-eo",
                            "pipefail",
                            "-c",
                            script,
                        ],
                        env=env,
                        check=False,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(completed.returncode, result)
                    self.assertEqual(github_env.read_text(), f"formatted={formatted}\n")


if __name__ == "__main__":
    unittest.main()
