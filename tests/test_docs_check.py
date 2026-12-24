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

    def test_unknown_area_is_an_error(self):
        self.c.write("docs/combat.md", GOOD_DOC.replace("area: systems", "area: sytems"))
        self.assertFails("area `sytems`")

    def test_doc_without_owns_is_an_error(self):
        self.c.write("docs/combat.md", "---\narea: systems\n---\n\n# Combat\n")
        self.assertFails("missing front-matter `owns`")

    def test_task_without_acceptance_is_an_error(self):
        self.c.write("work/do-thing.md", GOOD_TASK.split("## Acceptance")[0])
        self.assertFails("missing `## Acceptance`")

    def test_planned_task_needs_a_plan(self):
        self.c.write("work/do-thing.md", GOOD_TASK.replace("status: proposed", "status: planned"))
        self.assertFails("requires a reviewable `## Plan`")

    def test_parked_task_needs_hardens(self):
        self.c.write("work/do-thing.md", GOOD_TASK.replace("status: proposed", "status: parked"))
        self.assertFails("parked items need `hardens`")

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
