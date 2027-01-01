"""Tests for the docs/work gate itself.

A validator nobody validates silently stops catching things. Each case plants
exactly one fault in a throwaway corpus and asserts the run fails naming it.
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "scripts" / "docs" / "docs_check.py"
STATUS = ROOT / "scripts" / "docs" / "work_status.py"

GOOD_DOC = """---
owns: [combat]
area: systems
status: living
---

# Combat
"""

GOOD_TASK = """---
kind: task
status: proposed
---

# Do the thing

## Goal
Why.

## Acceptance
Observable.
"""


class Corpus:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "work").mkdir()
        self.write("docs/combat.md", GOOD_DOC)
        self.write("work/do-thing.md", GOOD_TASK)

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def check(self):
        return subprocess.run(
            [sys.executable, str(CHECK), str(self.root)], capture_output=True, text=True
        )

    def status(self, *args):
        return subprocess.run(
            [sys.executable, str(STATUS), str(self.root), *args], capture_output=True, text=True
        )

    def close(self):
        self.tmp.cleanup()


class DocsCheckTest(unittest.TestCase):
    def setUp(self):
        self.c = Corpus()
        self.addCleanup(self.c.close)

    def assertFails(self, needle):
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(needle, result.stdout)

    def test_clean_corpus_passes(self):
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_owns_collision_is_an_error(self):
        self.c.write("docs/duel.md", GOOD_DOC.replace("# Combat", "# Duel"))
        self.assertFails("already owned by")

    def test_unknown_doc_kind_is_an_error(self):
        self.c.write("docs/combat.md", GOOD_DOC.replace("area: systems", "kind: refrence"))
        self.assertFails("kind `refrence`")

    def test_unknown_area_is_an_error(self):
        self.c.write("docs/combat.md", GOOD_DOC.replace("area: systems", "area: sytems"))
        self.assertFails("area `sytems`")

    def test_doc_without_owns_is_an_error(self):
        self.c.write("docs/combat.md", "---\narea: systems\n---\n\n# Combat\n")
        self.assertFails("missing front-matter `owns`")

    def test_a_repo_may_add_an_exemption_its_own_tooling_reads(self):
        # A project whose generator writes `exempt: [rollup]` means something by
        # it; the gate does not implement it, but reporting it as a typo would
        # be wrong. The list stays closed so a real typo is still caught.
        self.c.write("docs/combat.md", GOOD_DOC.replace("area: systems", "area: systems\nexempt: [rollup]"))
        self.assertFails("unknown exemption `rollup`")
        self.c.write(".docs-check.json", '{"exemptions": ["length", "owns", "rollup"]}')
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_reference_material_owns_no_topic_and_sits_in_no_area(self):
        # A write-up of another game's systems is cited by the design docs and
        # decides nothing. Demanding an area and an owned topic forces a false
        # answer, and the answer then competes for ownership with the doc that
        # actually decides the thing.
        self.c.write(
            "docs/reference-other-game.md",
            "---\nkind: reference\n---\n\n# Another game\n\n## How it handles hits\n\nx\n",
        )
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_reference_material_may_not_claim_an_area(self):
        self.c.write(
            "docs/reference-other-game.md",
            "---\nkind: reference\narea: systems\n---\n\n# Another game\n\n## How it handles hits\n\nx\n",
        )
        self.assertFails("carry no `area`")

    def test_a_doc_may_declare_that_it_owns_nothing(self):
        # An index or a roll-up of questions owns none of them: the topic
        # belongs to the doc that decides it. The exemption was in the
        # vocabulary and did nothing, so declaring it was silently useless.
        self.c.write(
            "docs/open-questions.md",
            "---\narea: systems\nexempt: [owns]\n---\n\n# Open questions\n\n## What is undecided\n\nx\n",
        )
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_task_without_acceptance_is_an_error(self):
        self.c.write("work/do-thing.md", GOOD_TASK.split("## Acceptance")[0])
        self.assertFails("missing `## Acceptance`")

    def test_planned_task_needs_a_plan(self):
        self.c.write("work/do-thing.md", GOOD_TASK.replace("status: proposed", "status: planned"))
        self.assertFails("requires a reviewable `## Plan`")

    def test_a_planned_foundation_task_owes_the_cost_of_saying_yes(self):
        # An approval is a decision with one option, and at foundation the wrong
        # one is paid for by everything built afterwards.
        self.c.write(
            "work/do-thing.md",
            GOOD_TASK.replace("status: proposed", "status: planned\nstage: foundation")
            + "\n## Plan\n1. Step.\n",
        )
        self.assertFails("requires `## Cost of yes`")

    def test_a_planned_foundation_task_with_the_brief_passes(self):
        self.c.write(
            "work/do-thing.md",
            GOOD_TASK.replace("status: proposed", "status: planned\nstage: foundation")
            + "\n## Cost of yes\nThe crate boundary.\n\n## Plan\n1. Step.\n",
        )
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_a_planned_task_at_another_stage_is_not_asked_for_one(self):
        # Outside foundation, whether a plan needs arguing is the author's
        # judgement; a rule that fired on every task would be skimmed.
        self.c.write(
            "work/do-thing.md",
            GOOD_TASK.replace("status: proposed", "status: planned\nstage: prototype")
            + "\n## Plan\n1. Step.\n",
        )
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_a_proposed_foundation_task_is_not_asked_for_one_yet(self):
        # Nobody is being asked to commit anything until it reaches `planned`.
        self.c.write(
            "work/do-thing.md",
            GOOD_TASK.replace("status: proposed", "status: proposed\nstage: foundation"),
        )
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_parked_task_needs_hardens(self):
        self.c.write("work/do-thing.md", GOOD_TASK.replace("status: proposed", "status: parked"))
        self.assertFails("parked items need `hardens`")

    def test_parked_task_is_not_asked_for_a_plan_it_never_had(self):
        # Parking suspends an item wherever it had got to. A real backlog parks
        # proposed items waiting on an event, and asking those for a plan and a
        # report declares a whole untouched corpus malformed.
        self.c.write(
            "work/do-thing.md",
            GOOD_TASK.replace("status: proposed", "status: parked\nhardens: the save file exists"),
        )
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_a_proposed_decision_owes_only_its_question(self):
        # The options and the recommendation are what planning produces; a
        # decision item exists from the moment the question blocks something.
        item = GOOD_TASK.replace("kind: task", "kind: decision").replace(
            "## Goal\nWhy.\n\n## Acceptance\nObservable.", "## Question\nWhich way?"
        )
        self.c.write("work/do-thing.md", item)
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_a_planned_decision_owes_its_analysis(self):
        item = GOOD_TASK.replace("kind: task", "kind: decision").replace(
            "status: proposed", "status: planned"
        ).replace("## Goal\nWhy.\n\n## Acceptance\nObservable.", "## Question\nWhich way?")
        self.c.write("work/do-thing.md", item)
        self.assertFails("requires `## Options`")

    def test_harness_instruction_files_are_not_design_docs(self):
        # CLAUDE.md owns no topic, sits in no area, and its examples cite
        # headings that are meant to be fictional.
        self.c.write("docs/CLAUDE.md", "# How to work here\n\nCite as *Heading* in `doc.md`.\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_dangling_needs_is_an_error(self):
        self.c.write(
            "work/do-thing.md", GOOD_TASK.replace("status: proposed", "status: proposed\nneeds: [ghost]")
        )
        self.assertFails("does not exist")

    def test_doc_citing_a_work_item_is_an_error(self):
        self.c.write("docs/combat.md", GOOD_DOC + "\nSee work/do-thing for the plan.\n")
        self.assertFails("deleted when the item closes")

    def test_closed_status_is_rejected(self):
        self.c.write("work/do-thing.md", GOOD_TASK.replace("status: proposed", "status: closed"))
        self.assertFails("closed items are deleted")

    def test_generated_doc_needs_its_marker(self):
        self.c.write("docs/rollup.md", "---\nstatus: generated\n---\n\n# Rollup\n")
        self.assertFails("carries no `<!-- generated")

    def test_long_doc_warns_unless_exempt(self):
        body = GOOD_DOC + "\n".join(f"line {i}" for i in range(500))
        self.c.write("docs/combat.md", body)
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("split it or add", result.stdout)

        self.c.write("docs/combat.md", body.replace("status: living", "status: living\nexempt: [length]"))
        self.assertNotIn("split it or add", self.c.check().stdout)


class StageTest(unittest.TestCase):
    """The ladder: an item outside the project's stage is recorded, not started."""

    def setUp(self):
        self.c = Corpus()
        self.addCleanup(self.c.close)

    def at(self, stage):
        self.c.write(".docs-check.json", '{"stage": "%s"}' % stage)

    def item(self, **front):
        lines = "\n".join(f"{k}: {v}" for k, v in front.items())
        self.c.write(
            "work/later.md",
            f"---\nkind: task\n{lines}\n---\n\n# Later\n\n## Goal\nWhy.\n\n## Acceptance\nObservable.\n",
        )

    def test_no_declared_stage_changes_nothing(self):
        """A corpus that predates the ladder is not retroactively wrong."""
        self.item(status="proposed", stage="live")
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_an_item_for_a_later_stage_must_be_parked(self):
        """Otherwise it reads as work anybody may pick up now."""
        self.at("prototype")
        self.item(status="proposed", stage="live")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("a later stage (`live`)", result.stdout)

    def test_an_item_for_an_earlier_stage_must_be_parked_too(self):
        """The more serious direction: something already being built on, unfinished."""
        self.at("production")
        self.item(status="proposed", stage="foundation")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("an earlier stage (`foundation`)", result.stdout)

    def test_parking_it_is_the_escape_hatch(self):
        self.at("prototype")
        self.item(status="parked", stage="live", hardens="the first paying player")
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_an_item_in_the_current_stage_needs_no_parking(self):
        self.at("prototype")
        self.item(status="proposed", stage="prototype")
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_an_item_with_no_stage_is_unconstrained(self):
        """Declaring the stage is a project's choice, item by item."""
        self.at("prototype")
        self.item(status="proposed")
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_an_unknown_stage_on_an_item_is_a_typo(self):
        self.at("prototype")
        self.item(status="proposed", stage="protoype")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("stage `protoype`", result.stdout)

    def test_an_unknown_stage_in_the_config_is_a_typo(self):
        self.at("shipping")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn(".docs-check.json", result.stdout)

    def test_the_stage_is_reported_on_every_run(self):
        """What is cheap to change now is the first thing a session needs."""
        self.at("slice")
        self.assertIn("stage slice", self.c.check().stdout)

    def test_status_carries_the_stage(self):
        self.at("slice")
        self.c.status()
        text = (self.c.root / "work" / "STATUS.md").read_text()
        self.assertIn("Stage: **slice**", text)


class OutlineShapeTest(unittest.TestCase):
    """The shape rules that make md_outline/md_locate worth calling."""

    def setUp(self):
        self.c = Corpus()
        self.addCleanup(self.c.close)

    def test_duplicate_heading_is_an_error(self):
        self.c.write("docs/combat.md", GOOD_DOC + "\n## Hits\n\nx\n\n## Hits\n\ny\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("citations become ambiguous", result.stdout)

    def test_file_without_headings_is_an_error(self):
        self.c.write("docs/combat.md", "---\nowns: [combat]\narea: systems\n---\n\njust prose\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("md_outline cannot route into it", result.stdout)

    def test_vague_heading_warns(self):
        self.c.write("docs/combat.md", GOOD_DOC + "\n## Notes\n\nx\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("carries no search terms", result.stdout)

    def test_oversized_section_warns(self):
        body = GOOD_DOC + "\n## Hit resolution\n\n" + "\n".join(f"line {i}" for i in range(90))
        self.c.write("docs/combat.md", body)
        self.assertIn("retrieval returns all of it", self.c.check().stdout)

    def test_citation_to_missing_heading_is_an_error(self):
        self.c.write("docs/combat.md", GOOD_DOC + "\n## Hit resolution\n\nx\n")
        self.c.write("work/do-thing.md", GOOD_TASK + "\nSee *Telegraphs* in `combat.md`.\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("has no such heading", result.stdout)

    def test_citation_to_missing_file_is_an_error(self):
        self.c.write("work/do-thing.md", GOOD_TASK + "\nSee *Hits* in `ghost.md`.\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("does not exist", result.stdout)

    def test_an_unambiguous_prefix_of_a_heading_resolves(self):
        # Headings in a corpus like this are sentences; citing the whole of one
        # inside a sentence of your own does not read.
        self.c.write(
            "docs/combat.md",
            GOOD_DOC + "\n## Hits are integer shapes, resolved on the server\n\nText.\n",
        )
        self.c.write("docs/duel.md", GOOD_DOC.replace("# Combat", "# Duel").replace(
            "owns: [combat]", "owns: [duel]"
        ) + "\nSee *Hits are integer shapes* in `combat.md`.\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_an_ambiguous_prefix_is_an_error(self):
        self.c.write(
            "docs/combat.md",
            GOOD_DOC
            + "\n## Hits are integer shapes\n\nA.\n\n## Hits are integer shapes on the server\n\nB.\n",
        )
        self.c.write("docs/duel.md", GOOD_DOC.replace("# Combat", "# Duel").replace(
            "owns: [combat]", "owns: [duel]"
        ) + "\nSee *Hits are* in `combat.md`.\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("matches 2 headings", result.stdout)

    def test_a_prefix_must_end_on_a_word_boundary(self):
        # `Charge` must not silently resolve to `Charges`, which is a different
        # section making a different claim.
        self.c.write("docs/combat.md", GOOD_DOC + "\n## Charges and how they build\n\nText.\n")
        self.c.write("docs/duel.md", GOOD_DOC.replace("# Combat", "# Duel").replace(
            "owns: [combat]", "owns: [duel]"
        ) + "\nSee *Charge* in `combat.md`.\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("has no such heading", result.stdout)

    def test_resolving_citation_passes(self):
        self.c.write("docs/combat.md", GOOD_DOC + "\n## Hit resolution\n\nx\n")
        self.c.write("work/do-thing.md", GOOD_TASK + "\nSee *Hit resolution* in `combat.md`.\n")
        result = self.c.check()
        self.assertEqual(result.returncode, 0, result.stdout)


class WorkStatusTest(unittest.TestCase):
    def setUp(self):
        self.c = Corpus()
        self.addCleanup(self.c.close)

    def test_check_fails_before_generation_and_passes_after(self):
        self.assertEqual(self.c.status("--check").returncode, 1)
        self.assertEqual(self.c.status().returncode, 0)
        self.assertEqual(self.c.status("--check").returncode, 0)

    def test_check_fails_once_an_item_changes(self):
        self.c.status()
        self.c.write("work/other.md", GOOD_TASK.replace("# Do the thing", "# Other"))
        result = self.c.status("--check")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("stale", result.stdout)

    def test_generated_status_passes_the_docs_gate(self):
        self.c.status()
        self.assertEqual(self.c.check().returncode, 0)


if __name__ == "__main__":
    unittest.main()
