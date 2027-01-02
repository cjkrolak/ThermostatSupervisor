"""Verify the SonarQube sync reusable workflow caller."""

# built-in imports
import unittest
from pathlib import Path

# third-party imports
import yaml

# local imports
from src import utilities as util


class TestSonarqubeSyncWorkflow(unittest.TestCase):
    """Check the sync schedule, dispatch inputs, and shared workflow contract."""

    def setUp(self) -> None:
        """Load the workflow without converting the Actions on key to a boolean."""
        path = (
            Path(__file__).parent.parent / ".github/workflows/sync-sonarqube-issues.yml"
        )
        self.workflow = yaml.load(
            path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader
        )

    def test_triggers_and_concurrency(self) -> None:
        """Keep scheduled and manual syncs serialized with existing defaults."""
        triggers = self.workflow["on"]
        self.assertEqual(triggers["schedule"], [{"cron": "0 13 * * 1"}])
        inputs = triggers["workflow_dispatch"]["inputs"]
        defaults = (("branch", "develop"), ("impact_severities", "BLOCKER,HIGH"))
        for name, default in defaults:
            with self.subTest(name=name):
                self.assertEqual(inputs[name]["default"], default)
                self.assertEqual(inputs[name]["required"], "true")
                self.assertEqual(inputs[name]["type"], "string")
        self.assertEqual(self.workflow["permissions"], {"issues": "write"})
        self.assertEqual(
            self.workflow["concurrency"],
            {"group": "sync-sonarqube-issues", "cancel-in-progress": "false"},
        )

    def test_shared_workflow_inputs_and_secret(self) -> None:
        """Forward manual choices and scheduled fallbacks without exposing the token."""
        job = self.workflow["jobs"]["sync"]
        self.assertEqual(
            job["uses"],
            "cjkrolak/shared_workflows/.github/workflows/"
            "sonarqube-monitoring.yml@develop",
        )
        self.assertEqual(
            job["with"],
            {
                "project_key": "${{ vars.SONAR_PROJECT_KEY }}",
                "branch": "${{ inputs.branch || 'develop' }}",
                "impact_severities": (
                    "${{ inputs.impact_severities || 'BLOCKER,HIGH' }}"
                ),
            },
        )
        self.assertEqual(job["secrets"], {"sonar_token": "${{ secrets.SONAR_TOKEN }}"})


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
