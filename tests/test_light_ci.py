"""Acceptance tests: offer and install a light CI for a repository without CI (Issue 1310).

In a repository with no CI the merge gate never sees a passed run, so a human
merged every PR in the web UI and nothing proposed another way. Now:

* ``presubmit.py pr --create`` prints ``LIGHT_CI: offer repo=<owner/repo>`` when
  the base has no workflow file, its head commit has no check run and no commit
  status, and no ``light_ci_offered`` event names the repository. A failed
  lookup prints ``LIGHT_CI: unknown`` and changes nothing else;
* ``tools/templates/light-ci/`` holds a script (``run <commit>`` /
  ``mark <sha> --repo R``) and a workflow that only reads the mark.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tests import test_presubmit as base  # noqa: E402  (a module, so its tests are not collected twice)

TEMPLATES = REPO / "tools" / "templates" / "light-ci"
DOC = "docs/operations/light-ci.md"
BASE_SHA = "a" * 40

FAKE_GH = """#!{python}
import json, sys
from pathlib import Path
root = Path({root!r})
args = " ".join(sys.argv[1:])
with (root / "gh-log.txt").open("a", encoding="utf-8") as fh:
    fh.write(args + "\\n")
cfg = json.loads((root / "gh.json").read_text(encoding="utf-8"))
if cfg["fail"] and cfg["fail"] in args:
    sys.exit("gh: Resource not accessible (HTTP 403)")
if args.startswith("pr create"):
    print("https://github.com/o/p/pull/12")
elif args.startswith("pr view"):
    print("main")
elif "contents/.github/workflows" in args:
    if not cfg["workflows"]:
        sys.exit("gh: Not Found (HTTP 404)")
    print("ci.yml")
elif "/check-runs" in args:
    print(cfg["checks"])
elif "/status" in args:
    print(cfg["statuses"])
elif "/commits/" in args:
    print("{sha}")
else:
    sys.exit("unexpected gh call: " + args)
"""


@unittest.skipIf(os.name == "nt", "the fake gh is a script with a shebang (POSIX only)")
class OfferTests(unittest.TestCase):
    def gh_returns(self, *, workflows: bool = False, checks: int = 0, statuses: int = 0,
                   fail: str = "") -> None:
        fake = self.tmp / "bin"
        fake.mkdir(exist_ok=True)
        gh = fake / "gh"
        gh.write_text(FAKE_GH.format(python=sys.executable, root=str(self.tmp), sha=BASE_SHA),
                      encoding="utf-8")
        gh.chmod(0o755)
        (self.tmp / "gh.json").write_text(json.dumps(
            {"workflows": workflows, "checks": checks, "statuses": statuses, "fail": fail}),
            encoding="utf-8")

    def create(self, task: str) -> list[str]:
        wdir = self.worker(task)
        self.commit(wdir, "work")
        done = self.tool("pr", "--task", task, "--create", "--title", "work",
                         "--body-file", str(self.body("body\n")))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.last(done), "PRESUBMIT_PR: created https://github.com/o/p/pull/12")
        return [line for line in done.stdout.splitlines() if line.startswith("LIGHT_CI:")]

    def test_a_repo_without_ci_is_offered_once(self):
        self.gh_returns()
        self.assertEqual(self.create("a1"), ["LIGHT_CI: offer repo=o/p"])
        # What the secretary records when the offer is made (any letter case).
        self.sql("INSERT INTO events (occurred_at, actor, kind, payload_json) VALUES "
                 "('2027-01-01T00:00:00.000Z', 'secretary', 'light_ci_offered', ?)",
                 (json.dumps({"repo": "O/P", "task": "a1"}),))
        (self.tmp / "gh-log.txt").unlink()
        self.assertEqual(self.create("a2"), [])
        log = (self.tmp / "gh-log.txt").read_text(encoding="utf-8")
        self.assertNotIn("api ", log, "a recorded repository needs no lookup")

    def assert_quiet(self, task: str, **found) -> None:
        self.gh_returns(**found)
        self.assertEqual(self.create(task), [])
        # Quiet because it looked, not because nothing is implemented.
        self.assertIn("api ", (self.tmp / "gh-log.txt").read_text(encoding="utf-8"))

    def test_a_workflow_means_no_offer(self):
        self.assert_quiet("b1", workflows=True)

    def test_a_check_run_means_no_offer(self):
        self.assert_quiet("b2", checks=1)

    def test_a_commit_status_means_no_offer(self):
        self.assert_quiet("b3", statuses=2)

    def test_a_failed_lookup_is_not_read_as_no_ci(self):
        for n, fail in enumerate(("/status", "/check-runs", "contents/")):
            with self.subTest(fail=fail):
                self.gh_returns(fail=fail)
                lines = self.create(f"c{n}")
                self.assertEqual(len(lines), 1, lines)
                self.assertTrue(lines[0].startswith("LIGHT_CI: unknown repo=o/p"), lines)


for _name in ("setUp", "git", "config", "registry", "sql", "worker", "commit", "tool", "body", "last"):
    setattr(OfferTests, _name, getattr(base.PresubmitTests, _name))


@unittest.skipIf(os.name == "nt", "the template is a bash script")
class ScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        (self.repo / "scripts").mkdir(parents=True)
        source = TEMPLATES / "local-tests.sh"
        self.assertTrue(source.is_file(), f"missing {source}")
        self.template = source.read_text(encoding="utf-8")
        self.script = self.repo / "scripts" / "local-tests.sh"
        fake = self.tmp / "bin"
        fake.mkdir()
        gh = fake / "gh"
        gh.write_text(f'#!/bin/sh\n[ -z "$GH_DOWN" ] || exit 1\nprintf "%s " "$@" >> "{self.tmp}/gh-log.txt"\n',
                      encoding="utf-8")
        gh.chmod(0o755)
        self.env = {**os.environ, "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}", "GH_DOWN": ""}
        self.git("init", "-q", "-b", "main")
        (self.repo / ".gitignore").write_text("deps/\n", encoding="utf-8")
        (self.repo / "pass.txt").write_text("ok\n", encoding="utf-8")
        self.sha = self.command("test -f pass.txt")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *base.ID, *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def command(self, test_command: str) -> str:
        """Set the one line a repository changes, commit, return the commit."""
        self.assertEqual(self.template.count("\nTEST_COMMAND=''\n"), 1)
        quoted = "'" + test_command.replace("'", "'\\''") + "'"
        self.script.write_text(self.template.replace("\nTEST_COMMAND=''\n", f"\nTEST_COMMAND={quoted}\n"),
                               encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", test_command or "unset")
        return self.git("rev-parse", "HEAD")

    def sh(self, *args: str, **env: str) -> int:
        return subprocess.run(["bash", str(self.script), *args], cwd=self.repo, env={**self.env, **env},
                              capture_output=True, text=True, timeout=60).returncode

    def mark(self, sha: str, **env: str) -> int:
        return self.sh("mark", sha, "--repo", "o/r", **env)

    def marked(self) -> str:
        log = self.tmp / "gh-log.txt"
        return log.read_text(encoding="utf-8") if log.exists() else ""

    def test_a_passed_commit_is_marked(self):
        (self.repo / "deps").mkdir()
        (self.repo / "deps" / "lib").write_text("ignored files stay usable\n", encoding="utf-8")
        self.assertEqual(self.sh("run", "HEAD"), 0)
        self.assertEqual(self.marked(), "")
        self.assertEqual(self.mark(self.sha), 0)
        for part in (f"repos/o/r/statuses/{self.sha}", "state=success", "context=local-tests"):
            self.assertIn(part, self.marked())
        self.assertNotEqual(self.mark(self.sha, GH_DOWN="1"), 0)

    def test_a_failure_records_nothing_and_drops_the_earlier_pass(self):
        sha = self.command('test -z "$BROKEN"')
        self.assertEqual(self.sh("run", sha), 0)
        self.assertNotEqual(self.sh("run", sha, BROKEN="1"), 0)
        self.assertNotEqual(self.mark(sha), 0)
        sha = self.command("false; true")
        self.assertNotEqual(self.sh("run", sha), 0, "an earlier failing command must fail the run")
        self.assertNotEqual(self.mark(sha), 0)
        self.assertEqual(self.marked(), "")

    def test_only_the_commit_itself_is_tested(self):
        self.assertNotEqual(self.sh("run", "HEAD~0^{tree}"), 0)
        (self.repo / "pass.txt").write_text("edited\n", encoding="utf-8")
        self.assertNotEqual(self.sh("run", self.sha), 0, "edited tracked file")
        self.git("checkout", "-q", "--", "pass.txt")
        (self.repo / "new.txt").write_text("x\n", encoding="utf-8")
        self.assertNotEqual(self.sh("run", self.sha), 0, "untracked file")
        (self.repo / "new.txt").unlink()
        old = self.sha
        self.command("test -f pass.txt && true")
        self.assertNotEqual(self.sh("run", old), 0, "HEAD is another commit")
        sha = self.command("echo changed >> pass.txt")
        self.assertNotEqual(self.sh("run", sha), 0, "the tests edited a tracked file")
        self.assertNotEqual(self.mark(sha), 0)

    def test_an_unrecorded_sha_or_a_changed_command_cannot_be_marked(self):
        self.assertNotEqual(self.mark(self.sha), 0)
        self.assertEqual(self.sh("run", "HEAD"), 0)
        self.assertNotEqual(self.mark("b" * 40), 0)
        self.script.write_text(self.script.read_text(encoding="utf-8").replace(
            "TEST_COMMAND='test -f pass.txt'", "TEST_COMMAND='true'"), encoding="utf-8")
        self.assertNotEqual(self.mark(self.sha), 0)
        self.assertEqual(self.marked(), "")

    def test_an_unset_command_fails(self):
        sha = self.command("")
        self.assertNotEqual(self.sh("run", sha), 0)


@unittest.skipIf(os.name == "nt", "the workflow step is bash")
class WorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        source = TEMPLATES / "local-tests.yml"
        self.assertTrue(source.is_file(), f"missing {source}")
        self.text = source.read_text(encoding="utf-8")

    def step(self) -> str:
        head, sep, rest = self.text.partition("        run: |\n")
        self.assertTrue(sep, "no run block")
        lines = []
        for line in rest.splitlines():
            if line.strip() and not line.startswith("          "):
                break
            lines.append(line)
        return textwrap.dedent("\n".join(lines))

    def test_it_reads_the_mark_and_nothing_else(self):
        self.assertIn("\non:\n  pull_request:\n", self.text)
        self.assertIn("\npermissions:\n  statuses: read\n", self.text)
        for absent in ("push:", "pull_request_target", "write"):
            self.assertNotIn(absent, self.text)
        # No action is used (no checkout). "statuses:" ends in "uses:", so look for the key itself.
        self.assertNotRegex(self.text, r"(?m)^\s*(- )?uses:")
        self.assertNotIn("${{", self.step(), "outside values reach the shell through env only")
        name = (TEMPLATES / "acceptance-check").read_text(encoding="utf-8").strip()
        self.assertIn(f"\n    name: {name}\n", self.text)

    def test_only_a_success_mark_passes(self):
        import tempfile

        self.assertIsNotNone(shutil.which("jq"), "jq is needed")
        step = self.step()
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp)
            (fake / "sleep").write_text("#!/bin/sh\n", encoding="utf-8")
            (fake / "gh").write_text(
                '#!/bin/sh\n[ -z "$GH_DOWN" ] || exit 1\n'
                'while [ $# -gt 0 ]; do [ "$1" = --jq ] && filter=$2; shift; done\n'
                'printf "%s" "$STATUS" | jq -r "$filter"\n', encoding="utf-8")
            for name in ("sleep", "gh"):
                (fake / name).chmod(0o755)

            def run(context: str, state: str, down: str = "") -> int:
                env = {**os.environ, "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}", "REPO": "o/r",
                       "SHA": BASE_SHA, "GH_TOKEN": "x", "GH_DOWN": down,
                       "STATUS": json.dumps({"statuses": [{"context": context, "state": state}]})}
                return subprocess.run(["bash", "-e", "-c", step], env=env, capture_output=True,
                                      text=True, timeout=60).returncode

            self.assertEqual(run("local-tests", "success"), 0)
            for args in (("other", "success"), ("local-tests", "failure"), ("local-tests", "error"),
                         ("local-tests", "pending"), ("local-tests", "success", "1")):
                self.assertNotEqual(run(*args), 0, args)


class WordingTests(unittest.TestCase):
    def test_the_refusals_and_the_event_list_name_the_way(self):
        from tools import acceptance_merge_hook as hook

        self.assertIn(DOC, hook.FORM)
        source = (REPO / "tools" / "acceptance_merge_hook.py").read_text(encoding="utf-8")
        self.assertEqual(source.count(DOC), 2)
        self.assertTrue((REPO / DOC).is_file())
        self.assertIn("| `light_ci_offered` |",
                      (REPO / "docs" / "journal-events.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
