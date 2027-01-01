#!/usr/bin/env python3
"""Which tier of `tests/test_template.sh` a change earns.

The expensive half of that script builds and runs a scaffolded game, which is
four minutes of CPU that a documentation edit cannot affect. Deciding from the
changed paths is what makes it skippable without anyone having to remember, and
the failure mode of getting the rule wrong is silence: the build is skipped when
it mattered and the run still says ok. So the rule is exercised directly.

The invariant under test is one-directional. Being on the corpus list must mean
the cargo tier is provably unaffected; anything not on the list must build, even
if it looks harmless.
"""

from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "test_template.sh"


def decide(paths: list[str], *args: str) -> bool:
    env = dict(os.environ, TEMPLATE_CHANGED="\n".join(paths))
    got = subprocess.run(
        ["bash", str(SCRIPT), "--dry-run", *args],
        capture_output=True, text=True, env=env, check=True,
    )
    return got.stdout.strip() == "cargo=1"


class Skips(unittest.TestCase):
    def test_a_decision_note_does_not_rebuild_a_game(self):
        self.assertFalse(decide(["docs/decisions/2026-12-31-x.md"]))

    def test_a_work_item_does_not(self):
        self.assertFalse(decide(["work/STATUS.md", "work/a-task.md"]))

    def test_the_site_generator_does_not(self):
        self.assertFalse(decide(["scripts/docs/site.py", "scripts/docs/site.css"]))

    def test_a_skill_or_agent_definition_does_not(self):
        self.assertFalse(decide(["skills/project-docs/SKILL.md", "agents/playtester.md"]))

    def test_several_corpus_paths_together_still_do_not(self):
        self.assertFalse(decide(["README.md", "research/bevy-specific.md", "mcp/x/server.py"]))


class Builds(unittest.TestCase):
    def test_a_toolkit_crate_rebuilds(self):
        # The scaffold depends on these by path; a change here reaches the game.
        self.assertTrue(decide(["crates/scenario/src/lib.rs"]))

    def test_a_template_source_file_rebuilds(self):
        self.assertTrue(decide(["templates/common/crates/game/src/main.rs"]))

    def test_a_template_manifest_rebuilds(self):
        self.assertTrue(decide(["templates/common/Cargo.toml"]))

    def test_the_scenario_driver_rebuilds(self):
        self.assertTrue(decide(["scripts/test/scenarios.py"]))

    def test_the_scaffolder_rebuilds(self):
        self.assertTrue(decide(["scripts/new_game.py"]))

    def test_one_risky_path_among_many_safe_ones_still_rebuilds(self):
        self.assertTrue(decide(["docs/a.md", "work/b.md", "crates/agent_view/src/lib.rs"]))

    def test_an_unrecognised_path_rebuilds(self):
        # Fail safe: a path nobody classified is a path nobody has reasoned
        # about, and guessing it is harmless is how the rule goes quiet.
        self.assertTrue(decide(["some/new/thing.py"]))

    def test_nothing_changed_rebuilds(self):
        self.assertTrue(decide([]))

    def test_a_corpus_path_under_a_risky_prefix_rebuilds(self):
        # `scripts/docs/` is safe; `scripts/` at large is not.
        self.assertTrue(decide(["scripts/budget.py"]))


class Overrides(unittest.TestCase):
    def test_all_builds_even_for_a_documentation_edit(self):
        self.assertTrue(decide(["docs/a.md"], "--all"))

    def test_no_cargo_skips_even_for_a_rust_edit(self):
        self.assertFalse(decide(["crates/scenario/src/lib.rs"], "--no-cargo"))

    def test_an_unknown_flag_is_refused(self):
        got = subprocess.run(
            ["bash", str(SCRIPT), "--wiggle"], capture_output=True, text=True
        )
        self.assertEqual(got.returncode, 2)
        self.assertIn("usage", got.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
