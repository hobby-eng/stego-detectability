"""Regressions for the small programs after AUD-023: a program that fails in a test is named with what it said."""
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import collect as tearDownModule, refuse_overrides as setUpModule, run_server, said  # noqa: E402,F401


class CommandLineTests(unittest.TestCase):
    def test_a_failed_program_is_named_with_what_it_said(self):
        """AUD-023-ARC005: the message has the program, both codes and the end of its error as visible text."""
        with self.assertRaisesRegex(AssertionError, r"(?s)^merge_shards\.py: expected exit 0, got exit 2, .*usage:"):
            run_server("merge_shards.py", code=0)
        done = subprocess.CompletedProcess([], 1, stderr="x" * 5000 + "\x1b[2J\nlast line")
        self.assertTrue(said(done).endswith("\\x1b[2J\nlast line"))
        self.assertLess(len(said(done)), 1600)
        self.assertIn("standard error: empty", said(subprocess.CompletedProcess([], 1, stderr=b"")))


if __name__ == "__main__":
    from suite import main
    main()
