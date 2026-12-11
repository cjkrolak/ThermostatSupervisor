"""Verify that coding agents share the repository instructions."""

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestAgentInstructions(unittest.TestCase):
    """Check the shared instructions and Claude Code pointer."""

    def test_shared_instructions_exist(self) -> None:
        """The root instructions contain the project's development guidance."""
        instructions = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("### Project Context", instructions)
        self.assertIn("### Python Instructions", instructions)

    def test_claude_imports_shared_instructions(self) -> None:
        """Claude Code imports the same root instructions."""
        pointer = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertEqual(pointer, "@AGENTS.md\n")


if __name__ == "__main__":
    unittest.main()
