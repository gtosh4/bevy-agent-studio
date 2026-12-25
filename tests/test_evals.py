#!/usr/bin/env python3
"""Tests for the skill-eval runner.

Sessions cost money and are stochastic, so none are started here. What is
tested is the arithmetic that turns runs into a verdict — the part that, if
wrong, would quietly declare padding valuable.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("evalrun", ROOT / "scripts" / "evals" / "run.py")
evalrun = importlib.util.module_from_spec(spec)
# @dataclass resolves annotations through sys.modules[cls.__module__]; a module
# loaded from a path is absent from it, and the decorator then fails outright
# on Python 3.13 while happening to work on later versions.
sys.modules[spec.name] = evalrun
spec.loader.exec_module(evalrun)


def run(arm: str, checks: dict, tokens: int = 100, cost: float = 0.01):
    r = evalrun.Run(arm, Path("/nonexistent"), "", tokens, cost, 1.0, 0)
    r.checks = checks
    return r


class ParseStream(unittest.TestCase):
    def test_sums_usage_across_messages(self):
        stream = "\n".join(json.dumps(e) for e in [
            {"type": "message_start", "message": {"usage": {
                "totalTokens": 100, "cost": {"total": 0.5}}}},
            {"type": "message_start", "message": {"usage": {
                "totalTokens": 50, "cost": {"total": 0.25}}}},
            {"type": "agent_end", "messages": [
                {"role": "assistant", "content": [{"type": "text", "text": "done"}]}]},
        ])
        text, tokens, cost = evalrun.parse_stream(stream)
        self.assertEqual((text, tokens, cost), ("done", 150, 0.75))

    def test_takes_the_last_assistant_text(self):
        stream = "\n".join(json.dumps(e) for e in [
            {"type": "agent_end", "messages": [
                {"role": "assistant", "content": [{"type": "text", "text": "first"}]},
                {"role": "user", "content": [{"type": "text", "text": "ignored"}]},
                {"role": "assistant", "content": [{"type": "text", "text": "last"}]},
            ]},
        ])
        self.assertEqual(evalrun.parse_stream(stream)[0], "last")

    def test_survives_non_json_lines(self):
        # The stream carries warnings from MCP servers and the like.
        stream = 'Warning: MCP server "x" failed to connect\n' + json.dumps(
            {"type": "message_start", "message": {"usage": {"totalTokens": 7, "cost": {"total": 0.1}}}})
        self.assertEqual(evalrun.parse_stream(stream)[1], 7)

    def test_a_run_that_produced_nothing_is_zero_not_an_error(self):
        self.assertEqual(evalrun.parse_stream(""), ("", 0, 0.0))


class Summarise(unittest.TestCase):
    def test_rate_is_over_assertions_times_runs(self):
        runs = [run("without", {"a": True, "b": False}),
                run("with", {"a": True, "b": True})]
        s = evalrun.summarise(runs)
        self.assertEqual(s["without"]["rate"], 0.5)
        self.assertEqual(s["with"]["rate"], 1.0)

    def test_tokens_use_the_median_not_the_sum(self):
        # One pathological session must not decide the comparison; the haiku
        # runs varied by a factor of seven between repeats of one arm.
        runs = [run("with", {"a": True}, tokens=t) for t in (100, 200, 900)]
        self.assertEqual(evalrun.summarise(runs)["with"]["tokens"], 200)

    def test_cost_is_summed_because_it_is_what_was_spent(self):
        runs = [run("with", {"a": True}, cost=c) for c in (0.1, 0.2)]
        self.assertAlmostEqual(evalrun.summarise(runs)["with"]["cost"], 0.3)


class Uninformative(unittest.TestCase):
    def test_flags_an_assertion_that_always_passes_in_both_arms(self):
        runs = [run("without", {"always": True, "moved": False}),
                run("with", {"always": True, "moved": True})]
        self.assertEqual(evalrun.uninformative(evalrun.summarise(runs), 1), ["always"])

    def test_does_not_flag_one_that_moved(self):
        runs = [run("without", {"moved": False}), run("with", {"moved": True})]
        self.assertEqual(evalrun.uninformative(evalrun.summarise(runs), 1), [])

    def test_does_not_flag_one_that_is_merely_flaky(self):
        # Passing twice out of three in both arms is a weak assertion, not an
        # uninformative one; only a clean sweep in both arms retires it.
        runs = ([run("without", {"x": p}) for p in (True, True, False)]
                + [run("with", {"x": p}) for p in (True, True, False)])
        self.assertEqual(evalrun.uninformative(evalrun.summarise(runs), 3), [])


class Prune(unittest.TestCase):
    def test_retires_into_the_case_data_without_touching_the_grader(self):
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp)
            case = {"skill": "s", "prompt": "p", "retired": ["old"]}
            (case_dir / "case.json").write_text(json.dumps(case))
            evalrun.prune(case_dir, dict(case), ["new"])
            self.assertEqual(json.loads((case_dir / "case.json").read_text())["retired"],
                             ["new", "old"])


class ShippedCases(unittest.TestCase):
    """The committed cases must stay runnable; a broken one is found at spend time otherwise."""

    def cases(self):
        return sorted(p for p in (ROOT / "evals" / "cases").iterdir() if p.is_dir())

    def test_every_case_loads_and_has_active_assertions(self):
        for case_dir in self.cases():
            case = evalrun.load_case(case_dir)
            checks = evalrun.load_checks(case_dir, case)
            active = set(checks) - set(case.get("retired", []))
            self.assertTrue(active, f"{case_dir.name} has no active assertions")

    def test_retired_names_are_real_assertions(self):
        # A typo in `retired` would silently keep scoring the assertion it
        # meant to drop.
        for case_dir in self.cases():
            case = evalrun.load_case(case_dir)
            checks = evalrun.load_checks(case_dir, case)
            for name in case.get("retired", []):
                self.assertIn(name, checks, f"{case_dir.name} retires unknown `{name}`")

    def test_a_control_case_exists(self):
        """Without a case whose skill is known to be worthless, a pass-rate
        delta of zero cannot be told from a harness that measures nothing."""
        skills = [evalrun.load_case(d)["skill"] for d in self.cases()]
        self.assertTrue(any("padded-control" in s for s in skills))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-q"] + sys.argv[1:])
