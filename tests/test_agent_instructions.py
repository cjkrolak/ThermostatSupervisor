"""Verify that coding agents share the repository instructions."""

# built-in imports
import io
import tokenize
import unittest
from pathlib import Path

# third-party imports

# local imports
from src import utilities as util

REPO_ROOT = Path(__file__).resolve().parent.parent

IMPORT_SECTION_HEADERS = (
    "# built-in imports",
    "# third-party imports",
    "# local imports",
)

TEST_MAIN_BLOCK = """if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)"""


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

    def test_python_test_modules_use_required_main_block(self) -> None:
        """Every Python unittest module has the standard direct-run block."""
        for path in sorted((REPO_ROOT / "tests").glob("test_*.py")):
            with self.subTest(module=path.name):
                source = path.read_text(encoding="utf-8").rstrip()
                self.assertTrue(source.endswith(TEST_MAIN_BLOCK))

    def test_python_files_have_all_import_sections(self) -> None:
        """Every Python file keeps the three import section headers."""
        ignored_dirs = {
            ".git",
            ".tox",
            ".venv",
            "_build",
            "build",
            "dist",
            "env",
            "node_modules",
            "venv",
        }
        for path in sorted(REPO_ROOT.rglob("*.py")):
            relative_path = path.relative_to(REPO_ROOT)
            if ignored_dirs.intersection(relative_path.parts):
                continue
            if relative_path.parts[:2] == (".github", "agents"):
                continue

            source = path.read_text(encoding="utf-8")
            with self.subTest(module=str(relative_path)):
                section_comments = [
                    token.string
                    for token in tokenize.generate_tokens(io.StringIO(source).readline)
                    if token.type == tokenize.COMMENT
                    and token.string in IMPORT_SECTION_HEADERS
                ]
                self.assertEqual(section_comments, list(IMPORT_SECTION_HEADERS))


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
