#!/usr/bin/env python3
"""Tests for the software-render determinism measurement.

No render is started here: a render needs the container and costs seconds. What
is tested is the verdict, which is the part that can quietly turn the whole
measurement into a lie — N identical frames are the strongest-looking result
this can print, and N identical *blank* frames look exactly the same.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "determinism", ROOT / "scripts" / "env" / "determinism.py")
determinism = importlib.util.module_from_spec(spec)
# A module loaded from a path is absent from sys.modules, and decorators that
# resolve annotations through it fail outright on Python 3.13.
sys.modules[spec.name] = determinism
spec.loader.exec_module(determinism)


def result(label="pinned", digests=("a" * 64,) * 5, distinct=65):
    return {"label": label, "digests": list(digests), "distinct": distinct,
            "report": "", "stable": len(set(digests)) == 1}


class Verdict(unittest.TestCase):
    def test_identical_rich_frames_pass(self):
        self.assertEqual(determinism.verdict(result()), [])

    def test_a_differing_frame_is_reported_with_both_digests(self):
        problems = determinism.verdict(
            result(digests=("a" * 64, "a" * 64, "b" * 64)))
        self.assertEqual(len(problems), 1)
        self.assertIn("2 distinct outputs", problems[0])
        self.assertIn("aaaaaaaaaaaaaaaa", problems[0])
        self.assertIn("bbbbbbbbbbbbbbbb", problems[0])

    def test_identical_blank_frames_are_not_stability(self):
        """The failure this measurement could silently produce: a renderer that
        drew nothing at all repeats perfectly."""
        problems = determinism.verdict(result(distinct=1))
        self.assertEqual(len(problems), 1)
        self.assertIn("distinct pixel values", problems[0])

    def test_a_frame_with_no_pixel_data_fails(self):
        self.assertTrue(determinism.verdict(result(distinct=0)))

    def test_blankness_and_instability_are_reported_separately(self):
        problems = determinism.verdict(
            result(digests=("a" * 64, "b" * 64), distinct=1))
        self.assertEqual(len(problems), 2)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-q"] + sys.argv[1:])
