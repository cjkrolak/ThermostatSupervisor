"""
Regression tests for Docker build and scan security configuration.

Covers issue #1526: Docker builds must not disable TLS certificate verification for pip.
"""

# built-in imports
import unittest
from pathlib import Path

# third-party imports

# local imports
from src import utilities as util


REPO_ROOT = Path(__file__).resolve().parent.parent


def _dockerfile_instructions(path: Path) -> str:
    """Return a Dockerfile's non-comment instructions as one string."""
    instructions = []
    continued = ""
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not continued and (not line or line.startswith("#")):
            continue
        if line.endswith("\\"):
            continued += line[:-1].strip() + " "
            continue
        instructions.append(continued + line)
        continued = ""
    if continued:
        instructions.append(continued.strip())
    return "\n".join(instructions)


class TestDockerfileTlsVerification(unittest.TestCase):
    """Dockerfiles must keep pip's default TLS verification enabled."""

    dockerfiles = ("Dockerfile", "Dockerfile.secure")

    def test_dockerfiles_do_not_disable_pip_tls_verification(self) -> None:
        """No build instruction may pass --trusted-host to pip."""
        for name in self.dockerfiles:
            with self.subTest(dockerfile=name):
                instructions = _dockerfile_instructions(REPO_ROOT / name)
                self.assertNotIn("--trusted-host", instructions)

    def test_dockerfiles_still_install_requirements(self) -> None:
        """Requirements are installed without a shell fallback hiding errors."""
        for name in self.dockerfiles:
            with self.subTest(dockerfile=name):
                instructions = _dockerfile_instructions(REPO_ROOT / name)
                pattern = r"RUN pip install -r requirements\.txt(?:\s|$)"
                self.assertRegex(instructions, pattern)
                self.assertNotRegex(instructions, r"pip install[^\n]*\|\|\s*true")


if __name__ == "__main__":
    util.log_msg.debug = True  # type: ignore[attr-defined]
    unittest.main(verbosity=2)
