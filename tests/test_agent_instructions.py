"""Verify that coding agents share the repository instructions."""

import ast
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

    def test_python_test_modules_have_main_guard(self) -> None:
        """Every Python test module starts unittest when run as a module."""
        for path in sorted((REPO_ROOT / "tests").glob("test_*.py")):
            with self.subTest(module=path.name):
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                guards = [
                    node
                    for node in tree.body
                    if isinstance(node, ast.If)
                    and ast.unparse(node.test) == "__name__ == '__main__'"
                ]
                self.assertTrue(guards, "Missing __main__ guard")
                calls = (
                    node
                    for guard in guards
                    for statement in guard.body
                    for node in ast.walk(statement)
                )
                self.assertTrue(
                    any(
                        isinstance(node, ast.Call)
                        and ast.unparse(node.func) == "unittest.main"
                        for node in calls
                    ),
                    "Missing unittest.main() in __main__ guard",
                )


if __name__ == "__main__":
    unittest.main()
