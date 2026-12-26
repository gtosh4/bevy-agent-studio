#!/usr/bin/env python3
"""The budget gate: does it measure, does it refuse, does it ratchet.

The behaviours worth pinning are the ones that make it backpressure rather
than a report. A gate that can be raised silently is a report; a gate that
cannot be lowered is a ratchet nobody can undo after deleting something; a
ceiling nothing can reach is decoration.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "budget.py"

spec = importlib.util.spec_from_file_location("budget", SCRIPT)
budget = importlib.util.module_from_spec(spec)
sys.modules["budget"] = budget
spec.loader.exec_module(budget)


def run(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(root), *args],
        capture_output=True,
        text=True,
    )


class Repo:
    """A throwaway repository with the shape the measures look for."""

    def __init__(self, stack, budgets: str = "", **files: str):
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        (self.root / "budgets.toml").write_text(budgets)
        for name, text in files.items():
            path = self.root / name.replace("__", "/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


class Measuring(unittest.TestCase):
    def setUp(self):
        import contextlib

        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)

    def measured(self, repo: Repo) -> dict:
        budgets, settings = budget.load(repo.root)
        return budget.measure(repo.root, settings)

    def test_a_path_dependency_is_not_a_dependency(self):
        """A crate in this repository is already counted by `crates`.

        Counting it again would make splitting one crate into two look like
        taking on a third-party dependency, which is the opposite of true.
        """
        repo = Repo(self.stack, budgets="[budgets]\n")
        repo.write("Cargo.toml", '[dependencies]\nserde = "1"\nmine = { path = "../mine" }\n')
        self.assertEqual(self.measured(repo)["dependencies"], 1)

    def test_a_dependency_table_is_not_a_dependency_either_when_it_is_a_path(self):
        repo = Repo(self.stack, budgets="[budgets]\n")
        repo.write(
            "Cargo.toml",
            '[dependencies.serde]\nversion = "1"\n\n[dependencies.mine]\npath = "../mine"\n',
        )
        self.assertEqual(self.measured(repo)["dependencies"], 1)

    def test_the_same_dependency_in_two_crates_counts_once(self):
        """The cost is the crate being in the tree, not the number of users."""
        repo = Repo(self.stack, budgets="[budgets]\n")
        repo.write("a/Cargo.toml", '[dependencies]\nserde = "1"\n')
        repo.write("b/Cargo.toml", '[dependencies]\nserde = "1"\n')
        self.assertEqual(self.measured(repo)["dependencies"], 1)

    def test_default_is_not_a_feature(self):
        """`default` is whichever of the others is on, not a build of its own."""
        repo = Repo(self.stack, budgets="[budgets]\n")
        repo.write("Cargo.toml", '[features]\ndefault = ["a"]\na = []\nb = []\n')
        self.assertEqual(self.measured(repo)["features"], 2)

    def test_pub_crate_is_not_surface(self):
        """It can be changed without telling anybody, so it is not API."""
        repo = Repo(self.stack, budgets="[budgets]\n")
        repo.write("src/lib.rs", "pub fn out() {}\npub(crate) fn inside() {}\nfn private() {}\n")
        self.assertEqual(self.measured(repo)["public_items"], 1)

    def test_build_output_is_not_measured(self):
        repo = Repo(self.stack, budgets="[budgets]\n")
        repo.write("target/debug/build/x/Cargo.toml", '[dependencies]\nwhatever = "1"\n')
        measured = self.measured(repo)
        self.assertEqual(measured["crates"], 0)
        self.assertEqual(measured["dependencies"], 0)

    def test_a_test_file_is_not_a_long_file(self):
        """Counting them moved this ceiling three times in two commits.

        Tests grow with coverage and that growth is wanted; a long-file limit
        is about a module that should have been split. A ceiling raised every
        time it fires is tracking rather than constraining.
        """
        repo = Repo(self.stack, budgets="[settings]\nlong_file_lines = 5\n\n[budgets]\n")
        long = "x = 1\n" * 20
        repo.write("src/big.rs", long)
        repo.write("tests/test_big.py", long)
        repo.write("crates/a/tests/integration.rs", long)
        self.assertEqual(self.measured(repo)["long_files"], 1)

    def test_a_parked_item_is_not_open_work(self):
        """Parking is the move that reduces what anyone has to read.

        Counting a parked item against the backlog limit would punish it.
        """
        repo = Repo(self.stack, budgets="[budgets]\n")
        repo.write("work/a.md", "---\nkind: task\nstatus: proposed\n---\n\n# A\n")
        repo.write("work/b.md", "---\nkind: task\nstatus: parked\n---\n\n# B\n")
        repo.write("work/STATUS.md", "---\nstatus: generated\n---\n")
        measured = self.measured(repo)
        self.assertEqual(measured["open_items"], 1)

    def test_active_items_counts_only_active(self):
        repo = Repo(self.stack, budgets="[budgets]\n")
        repo.write("work/a.md", "---\nkind: task\nstatus: active\n---\n\n# A\n")
        repo.write("work/b.md", "---\nkind: task\nstatus: review\n---\n\n# B\n")
        self.assertEqual(self.measured(repo)["active_items"], 1)


class Gating(unittest.TestCase):
    def setUp(self):
        import contextlib

        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)

    def over(self) -> Repo:
        repo = Repo(self.stack, budgets='[budgets.crates]\nlimit = 1\nwhy = "one"\n')
        repo.write("a/Cargo.toml", "[package]\n")
        repo.write("b/Cargo.toml", "[package]\n")
        return repo

    def test_over_budget_fails_and_names_the_measure(self):
        done = run(self.over().root)
        self.assertEqual(done.returncode, 1)
        self.assertIn("OVER: crates is 2, budgeted 1", done.stdout)

    def test_the_failure_says_how_to_proceed(self):
        """Refusing without saying what to do next is how a gate gets removed."""
        done = run(self.over().root)
        self.assertIn("--raise crates=2", done.stdout)
        self.assertIn("--why", done.stdout)

    def test_a_rise_without_a_reason_is_refused(self):
        repo = self.over()
        done = run(repo.root, "--raise", "crates=2")
        self.assertEqual(done.returncode, 2)
        self.assertIn("needs --why", done.stderr)
        self.assertIn("limit = 1", (repo.root / "budgets.toml").read_text())

    def test_a_rise_writes_the_reason_into_the_file(self):
        """The argument lands in the diff a reviewer reads. That is the mechanism."""
        repo = self.over()
        done = run(repo.root, "--raise", "crates=2", "--why", "the audio fixture needs its own")
        self.assertEqual(done.returncode, 0)
        text = (repo.root / "budgets.toml").read_text()
        self.assertIn("limit = 2", text)
        self.assertIn("the audio fixture needs its own", text)

    def test_raise_cannot_lower(self):
        """Lowering is `--tighten`, which lowers everything to what is there.

        Allowing `--raise` to lower makes one command able to both relax a
        budget and claim it was tightening it.
        """
        repo = Repo(self.stack, budgets='[budgets.crates]\nlimit = 5\nwhy = "five"\n')
        done = run(repo.root, "--raise", "crates=2", "--why", "tidy")
        self.assertEqual(done.returncode, 2)
        self.assertIn("cannot lower", done.stderr)

    def test_tighten_lowers_to_the_measurement_and_keeps_the_reason(self):
        repo = Repo(self.stack, budgets='[budgets.crates]\nlimit = 5\nwhy = "the original argument"\n')
        repo.write("a/Cargo.toml", "[package]\n")
        done = run(repo.root, "--tighten")
        self.assertEqual(done.returncode, 0)
        text = (repo.root / "budgets.toml").read_text()
        self.assertIn("limit = 1", text)
        self.assertIn("the original argument", text)

    def test_tighten_leaves_the_work_in_flight_limits_alone(self):
        """Those two are a policy, not a description of what is there.

        Tightening them to today's count sets the limit to whatever happens to
        be open; one run on a quiet day makes the next item fail for no reason.
        """
        repo = Repo(
            self.stack,
            budgets=(
                '[budgets.open_items]\nlimit = 4\nwhy = "a backlog nobody reads"\n\n'
                '[budgets.active_items]\nlimit = 1\nwhy = "one thing at a time"\n'
            ),
        )
        repo.write("work/a.md", "---\nkind: task\nstatus: proposed\n---\n\n# A\n")
        done = run(repo.root, "--tighten")
        self.assertEqual(done.returncode, 0, done.stdout)
        text = (repo.root / "budgets.toml").read_text()
        self.assertIn("limit = 4", text)
        self.assertIn("limit = 1", text)

    def test_a_rewrite_keeps_the_file_readable(self):
        """Welding the blocks together makes every later diff noisy."""
        repo = Repo(
            self.stack,
            budgets=(
                '[budgets.crates]\nlimit = 5\nwhy = "five"\n\n'
                '[budgets.features]\nlimit = 2\nwhy = "two"\n'
            ),
        )
        repo.write("a/Cargo.toml", "[package]\n")
        run(repo.root, "--tighten")
        self.assertIn('why = "five"\n\n[budgets.features]',
                      (repo.root / "budgets.toml").read_text())

    def test_tighten_never_raises(self):
        """Otherwise a run of it after an addition blesses the addition."""
        repo = Repo(self.stack, budgets='[budgets.crates]\nlimit = 1\nwhy = "one"\n')
        repo.write("a/Cargo.toml", "[package]\n")
        repo.write("b/Cargo.toml", "[package]\n")
        done = run(repo.root, "--tighten")
        self.assertEqual(done.returncode, 1)
        self.assertIn("limit = 1", (repo.root / "budgets.toml").read_text())

    def test_slack_is_reported(self):
        """A ceiling nothing can reach is decoration, and says so."""
        repo = Repo(self.stack, budgets='[budgets.crates]\nlimit = 50\nwhy = "generous"\n')
        repo.write("a/Cargo.toml", "[package]\n")
        done = run(repo.root)
        self.assertEqual(done.returncode, 0)
        self.assertIn("slack: crates", done.stdout)

    def test_an_unknown_measure_is_a_typo_not_a_new_budget(self):
        repo = Repo(self.stack, budgets='[budgets.crate]\nlimit = 1\nwhy = "typo"\n')
        done = run(repo.root)
        self.assertEqual(done.returncode, 2)
        self.assertIn("not a measure", done.stderr)

    def test_a_missing_config_says_what_to_write(self):
        import contextlib

        with contextlib.ExitStack() as stack:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            done = run(root)
            self.assertEqual(done.returncode, 2)
            self.assertIn("budgets.toml", done.stderr)
            self.assertIn("dependencies", done.stderr)


class ThisRepository(unittest.TestCase):
    def test_the_toolkit_is_inside_its_own_budgets(self):
        """The instrument is pointed at the repository that ships it."""
        done = run(ROOT)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=0)
