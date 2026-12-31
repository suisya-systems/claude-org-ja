"""A commit that was marked and then fails a rerun loses its success mark."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests import test_light_ci as light  # noqa: E402  (a module, so its tests are not collected twice)


@unittest.skipIf(os.name == "nt", "the template is a bash script")
class RerunTests(unittest.TestCase):
    def test_a_failed_rerun_withdraws_the_success_mark(self):
        t = light.ScriptTests("test_a_passed_commit_is_marked")
        t.setUp()
        self.addCleanup(t.doCleanups)
        sha = t.command('test -z "$BROKEN"')
        self.assertNotEqual(t.sh("run", sha, BROKEN="1"), 0)
        self.assertEqual(t.marked(), "", "never marked: nothing to withdraw")
        self.assertEqual(t.sh("run", sha), 0)
        self.assertEqual(t.mark(sha), 0)
        self.assertNotIn("state=failure", t.marked())
        self.assertNotEqual(t.sh("run", sha, BROKEN="1"), 0)
        self.assertIn("state=failure", t.marked())


if __name__ == "__main__":
    unittest.main()
