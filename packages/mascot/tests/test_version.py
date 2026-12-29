"""Versión de tres números y comando --version."""
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from clawd import __version__, bridge  # noqa: E402


class VersionTests(unittest.TestCase):
    def test_tres_numeros(self):
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        self.assertEqual(__version__, "6.6.1")

    def test_cli_version(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = bridge.main(["--version"])
        self.assertEqual(code, 0)
        self.assertEqual(buf.getvalue().strip(), f"Clawd {__version__}")


if __name__ == "__main__":
    unittest.main()
