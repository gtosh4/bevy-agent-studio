#!/usr/bin/env python3
"""Tests for the scenario driver.

These run the real script against a fake game binary rather than stubbing the
subprocess, because the behaviour worth protecting is exactly what happens at
the process boundary: a verdict marker arriving alongside a signal death, a
binary that prints no marker at all, and a flake entry that has outlived its
promise. A mocked runner would prove none of it.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "test" / "scenarios.py"
spec = importlib.util.spec_from_file_location("scenariodrv", SCRIPT)
scenariodrv = importlib.util.module_from_spec(spec)
# @dataclass resolves annotations through sys.modules[cls.__module__]; a module
# loaded from a path is absent from it, and the decorator then fails outright
# on Python 3.13 while happening to work on later versions.
sys.modules[spec.name] = scenariodrv
spec.loader.exec_module(scenariodrv)

# The fake game: one attempt counter per scenario on disk, so a plan can say
# "fail, then pass" and the driver's retry is what advances it.
FAKE = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

args = sys.argv[1:]
scenario = Path(args[args.index("--scenario") + 1])
name = scenario.stem
plan = json.loads(Path(os.environ["FAKE_PLAN"]).read_text())[name]
state = Path(os.environ["FAKE_STATE"]) / (name + ".count")
n = int(state.read_text()) if state.exists() else 0
state.write_text(str(n + 1))
step = plan[min(n, len(plan) - 1)]
print("INFO bevy_render: noise before the marker")
print(step["out"])
for line in step.get("detail", []):
    print(line)
sys.exit(step.get("exit", 0))
'''


def ok(name, seed=7, digest="0123456789abcdef"):
    return f"SCENARIO ok name={name} seed={seed} steps=3 frames=120 faults=none hash={digest}"


def fail(name, reason="assert", seed=7, step=2, digest="0123456789abcdef"):
    return (f"SCENARIO fail name={name} seed={seed} step={step} reason={reason} "
            f"faults=none hash={digest}")


class Harness:
    """A scenario directory, a plan for the fake binary, and a way to run."""

    def __init__(self, root: Path):
        self.root = root
        self.dir = root / "scenarios"
        self.dir.mkdir()
        self.state = root / "state"
        self.state.mkdir()
        self.plan_path = root / "plan.json"
        self.bin = root / "fake_game.py"
        self.bin.write_text(FAKE)
        self.plan: dict[str, list[dict]] = {}

    def scenario(self, name: str, body: str | None = None) -> Path:
        path = self.dir / f"{name}.toml"
        default = f'name = "{name}"\nseed = 7\nexpected_hash = "0123456789abcdef"\n'
        path.write_text(body if body is not None else default)
        return path

    def flakes(self, text: str) -> Path:
        path = self.root / "flakes.toml"
        path.write_text(text)
        return path

    def run(self, *extra: str) -> subprocess.CompletedProcess:
        self.plan_path.write_text(json.dumps(self.plan))
        env = {"PATH": "/usr/bin:/bin", "FAKE_PLAN": str(self.plan_path),
               "FAKE_STATE": str(self.state)}
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--dir", str(self.dir), *extra,
             "--", sys.executable, str(self.bin)],
            capture_output=True, text=True, env=env)


class DriverCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.h = Harness(Path(self.tmp.name))


class Verdict(DriverCase):
    def test_marker_beats_a_signal_death_in_driver_teardown(self):
        self.h.scenario("alpha")
        # 139 is the SIGSEGV that NVIDIA/llvmpipe teardown produces after a
        # clean AppExit; the run has already succeeded by then.
        self.h.plan["alpha"] = [{"out": ok("alpha"), "exit": 139}]
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ok name=alpha", r.stdout)
        self.assertIn("SCENARIOS ok passed=1 flaky=0 quarantined=0", r.stdout)

    def test_a_clean_exit_without_a_marker_is_a_failure(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": "all good, honest", "exit": 0}]
        r = self.h.run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL name=alpha reason=no-marker", r.stdout)
        self.assertIn("SCENARIOS fail passed=0 flaky=0 quarantined=0 failed=1", r.stdout)

    def test_failure_report_echoes_the_detail_lines_and_the_seed(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": fail("alpha", seed=42),
                                 "detail": ["expected hp 3, got 0"]}]
        r = self.h.run("--retries", "0")
        self.assertIn("seed=42", r.stdout)
        self.assertIn("expected hp 3, got 0", r.stdout)

    def test_load_error_marker_without_step_or_hash_still_parses(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": "SCENARIO fail name=alpha seed=7 "
                                        "reason=load-error faults=none"}]
        r = self.h.run("--retries", "0")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL name=alpha seed=7 reason=load-error", r.stdout)


class Retry(DriverCase):
    def test_passing_on_retry_is_flaky_not_a_pass(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": fail("alpha")}, {"out": ok("alpha")}]
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("FLAKY name=alpha", r.stdout)
        self.assertNotIn("ok name=alpha", r.stdout)
        self.assertIn("SCENARIOS ok passed=0 flaky=1 quarantined=0", r.stdout)

    def test_failing_twice_fails(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": fail("alpha")}]
        r = self.h.run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL name=alpha", r.stdout)


class FlakePolicy(DriverCase):
    def entry(self, scenario="alpha", expires="2999-01-01"):
        return self.h.flakes(f'''[[flake]]
scenario = "{scenario}"
owner = "gordon"
opened = "2026-12-25"
expires = "{expires}"
reason = "physics step is nondeterministic under load"
''')

    def test_a_quarantined_failure_does_not_fail_the_run(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": fail("alpha")}]
        r = self.h.run("--flakes", str(self.entry()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("QUARANTINED name=alpha", r.stdout)
        self.assertIn("gordon", r.stdout)
        self.assertIn("SCENARIOS ok passed=0 flaky=0 quarantined=1", r.stdout)

    def test_an_expired_entry_fails_a_run_in_which_everything_passed(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": ok("alpha")}]
        r = self.h.run("--flakes", str(self.entry(expires="2020-01-01")))
        self.assertEqual(r.returncode, 1)
        self.assertIn("expired 2020-01-01", r.stdout)
        self.assertIn("fix the scenario or delete it", r.stdout)
        self.assertIn("SCENARIOS fail", r.stdout)

    def test_an_entry_for_a_missing_scenario_fails(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": ok("alpha")}]
        r = self.h.run("--flakes", str(self.entry(scenario="deleted-long-ago")))
        self.assertEqual(r.returncode, 1)
        self.assertIn("deleted-long-ago", r.stdout)
        self.assertIn("SCENARIOS fail", r.stdout)

    def test_a_quarantined_scenario_that_passes_only_warns(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": ok("alpha")}]
        r = self.h.run("--flakes", str(self.entry()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("WARNING", r.stdout)
        self.assertIn("SCENARIOS ok passed=1", r.stdout)

    def test_an_entry_missing_a_field_is_rejected_before_anything_runs(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": ok("alpha")}]
        flakes = self.h.flakes('[[flake]]\nscenario = "alpha"\nopened = "2026-12-25"\n'
                               'reason = "why"\n')
        r = self.h.run("--flakes", str(flakes))
        self.assertEqual(r.returncode, 2)
        self.assertIn("owner", r.stderr)
        self.assertIn("expires", r.stderr)
        self.assertFalse(list((Path(self.tmp.name) / "state").iterdir()))



class AmbiguityCeiling(DriverCase):
    """`--max-ambiguities` turns a reported count into a gate.

    The count itself is produced by the game binary, so what is tested here is
    only the driver's half: that the field survives parsing, that the ceiling
    is off unless asked for, and that it is a ceiling rather than a zero.
    """

    @staticmethod
    def verdict(name, races):
        return (f"SCENARIO ok name={name} seed=7 steps=3 frames=120 faults=none "
                f"ambiguities={races} hash=0123456789abcdef")

    def test_the_count_is_reported_without_failing_anything(self):
        """Default is a number in the output, not a gate. A project adopting
        this mid-flight has a handful on day one, and a check that turns the
        suite red is a check that gets switched off."""
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": self.verdict("alpha", 3)}]
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ambiguities=3", r.stdout)

    def test_over_the_ceiling_fails_and_names_the_ceiling(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": self.verdict("alpha", 3),
                                 "detail": ["  ambiguity Update :: a and b both touch Hp"]}]
        r = self.h.run("--max-ambiguities", "2")
        self.assertEqual(r.returncode, 1)
        self.assertIn("3 unordered system pair(s)", r.stdout)
        self.assertIn("--max-ambiguities=2", r.stdout)
        # The pairs are the actionable part; a count alone sends the reader
        # back to run the binary by hand.
        self.assertIn("a and b both touch Hp", r.stdout)

    def test_exactly_at_the_ceiling_passes(self):
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": self.verdict("alpha", 2)}]
        r = self.h.run("--max-ambiguities", "2")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ok name=alpha", r.stdout)

    def test_a_binary_that_reports_no_count_is_not_failed_by_a_zero_ceiling(self):
        """An older game binary, or one built without the scenario feature's
        newest field, prints no `ambiguities=`. Reading that as zero is right;
        reading it as "unknown, therefore fail" would break every game that has
        not rebuilt."""
        self.h.scenario("alpha")
        self.h.plan["alpha"] = [{"out": ok("alpha")}]
        r = self.h.run("--max-ambiguities", "0")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class FlakesBesideTheScenarios(DriverCase):
    """`scenarios/flakes.toml` is the obvious place to put the policy.

    The scaffolded game put it there and the driver read it as a scenario,
    failing on its missing `name` — which reads as a broken scenario rather
    than as a misplaced file, and was found by running a fresh scaffold rather
    than by any test here.
    """

    def policy(self, **over) -> Path:
        entry = {
            "scenario": "alpha", "owner": "someone", "opened": "2020-01-01",
            "expires": "2999-01-01", "reason": "flaky on the shared runner",
        }
        entry.update(over)
        body = "[[flake]]\n" + "".join(f'{k} = "{v}"\n' for k, v in entry.items())
        path = self.h.dir / "flakes.toml"
        path.write_text(body)
        return path

    def test_it_is_not_read_as_a_scenario(self):
        self.h.scenario("alpha")
        self.policy(scenario="something-else", expires="2999-01-01")
        r = self.h.run()
        # The stale-entry error proves the file was parsed as a policy; what
        # matters here is that it was not parsed as a scenario.
        self.assertNotIn("missing top-level string key", r.stdout + r.stderr)

    def test_it_is_applied_without_being_named(self):
        """A policy file nobody passes is a quarantine that silently stopped."""
        self.h.scenario("alpha")
        self.policy()
        self.h.plan["alpha"] = [{"status": "fail", "reason": "assert"}]
        r = self.h.run()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("quarantined", r.stdout)

    def test_an_explicit_flakes_argument_still_wins(self):
        self.h.scenario("alpha")
        elsewhere = self.h.flakes(
            '[[flake]]\nscenario = "alpha"\nowner = "someone"\n'
            'opened = "2020-01-01"\nexpires = "2999-01-01"\nreason = "elsewhere"\n'
        )
        self.h.plan["alpha"] = [{"status": "fail", "reason": "assert"}]
        r = self.h.run("--flakes", str(elsewhere))
        self.assertEqual(r.returncode, 0, r.stdout)


class NameMismatch(DriverCase):
    def test_a_file_whose_name_key_disagrees_is_keyed_by_the_declared_name(self):
        self.h.scenario("alpha", 'name = "renamed"\nseed = 7\n'
                                 'expected_hash = "0123456789abcdef"\n')
        self.h.plan["alpha"] = [{"out": ok("renamed")}]
        r = self.h.run()
        self.assertIn("name=renamed", r.stdout)

    def test_a_scenario_without_a_name_key_is_an_error(self):
        self.h.scenario("alpha", "seed = 7\n")
        r = self.h.run()
        self.assertEqual(r.returncode, 2)
        self.assertIn("name", r.stderr)


class Bless(DriverCase):
    BODY = '''# why this scenario exists: the damage pipeline regressed twice
name = "alpha"
seed = 7
expected_hash = "deadbeefdeadbeef"  # blessed 2026-12-01
[[step]]
action = "wait"
'''

    def test_rewrites_only_the_hash_line_and_keeps_comments(self):
        path = self.h.scenario("alpha", self.BODY)
        self.h.plan["alpha"] = [{"out": fail("alpha", reason="hash-mismatch",
                                             digest="abcdef0123456789")}]
        r = self.h.run("--bless")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("BLESSED name=alpha", r.stdout)
        self.assertIn("blessed=1", r.stdout)
        after = path.read_text()
        self.assertIn('expected_hash = "abcdef0123456789"  # blessed 2026-12-01', after)
        self.assertIn("# why this scenario exists", after)
        self.assertIn("[[step]]", after)
        self.assertEqual(after.splitlines()[1:3], self.BODY.splitlines()[1:3])

    def test_pins_a_scenario_that_was_never_pinned(self):
        body = '# damage replay, hand-written\nname = "alpha"\nseed = 7\n[[step]]\naction = "wait"\n'
        path = self.h.scenario("alpha", body)
        self.h.plan["alpha"] = [{"out": ok("alpha", digest="abcdef0123456789")}]
        r = self.h.run("--bless")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("BLESSED name=alpha", r.stdout)
        self.assertIn("blessed=1", r.stdout)
        after = path.read_text()
        self.assertIn("# damage replay, hand-written", after)
        parsed = scenariodrv.tomllib.loads(after)
        self.assertEqual(parsed["expected_hash"], "abcdef0123456789")
        self.assertEqual(parsed["step"], [{"action": "wait"}])

    def test_an_unpinned_scenario_fails_an_otherwise_green_run(self):
        self.h.scenario("alpha", 'name = "alpha"\nseed = 7\n')
        self.h.scenario("bravo")
        self.h.plan["alpha"] = [{"out": ok("alpha")}]
        self.h.plan["bravo"] = [{"out": ok("bravo")}]
        r = self.h.run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("UNPINNED name=alpha", r.stdout)
        self.assertIn("--bless", r.stdout)
        self.assertIn("SCENARIOS fail passed=1 flaky=0 quarantined=0 failed=1", r.stdout)

    def test_a_hash_mismatch_reports_the_field_that_changed(self):
        # A hash mismatch alone sends a reader back through the whole scenario
        # by hand. The runner dumps the published state one line per field, and
        # the driver diffs it against the blessed baseline.
        self.h.scenario("drifts")
        (self.h.dir / "drifts.state").write_text("output.count = 2\nphase = \"Running\"\n")
        (self.h.dir / "drifts.state.actual").write_text("output.count = 3\nphase = \"Running\"\n")
        self.h.plan["drifts"] = [{"out": fail("drifts", reason="hash-mismatch", digest="beef")}]

        result = self.h.run()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("-output.count = 2", result.stdout)
        self.assertIn("+output.count = 3", result.stdout)

    def test_blessing_promotes_the_dump_with_the_hash(self):
        # The two move together: a baseline that disagreed with the pinned hash
        # would produce a diff showing no difference, which is worse than none.
        self.h.scenario("drifts")
        actual = self.h.dir / "drifts.state.actual"
        actual.write_text("output.count = 3\n")
        self.h.plan["drifts"] = [{"out": fail("drifts", reason="hash-mismatch", digest="beef")}]

        result = self.h.run("--bless")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual((self.h.dir / "drifts.state").read_text(), "output.count = 3\n")
        self.assertFalse(actual.exists(), "the run's dump is consumed, not left to go stale")
        self.assertIn('expected_hash = "beef"', (self.h.dir / "drifts.toml").read_text())

    def test_a_mismatch_without_a_baseline_says_so(self):
        self.h.scenario("drifts")
        (self.h.dir / "drifts.state.actual").write_text("output.count = 3\n")
        self.h.plan["drifts"] = [{"out": fail("drifts", reason="hash-mismatch", digest="beef")}]

        result = self.h.run()
        self.assertIn("no blessed dump", result.stdout)

    def test_bless_does_not_excuse_any_other_reason(self):
        self.h.scenario("alpha", self.BODY)
        self.h.plan["alpha"] = [{"out": fail("alpha", reason="assert")}]
        r = self.h.run("--bless")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL name=alpha", r.stdout)

    def test_a_file_without_the_key_gains_it_above_the_first_table(self):
        path = self.h.scenario("alpha", 'name = "alpha"\nseed = 7\n[[step]]\naction = "wait"\n')
        self.h.plan["alpha"] = [{"out": fail("alpha", reason="hash-mismatch",
                                             digest="abcdef0123456789")}]
        r = self.h.run("--bless")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('expected_hash = "abcdef0123456789"', path.read_text())
        self.assertEqual(scenariodrv.tomllib.loads(path.read_text())["expected_hash"],
                         "abcdef0123456789")


class Ordering(DriverCase):
    def test_scenarios_run_in_sorted_order_and_only_selects_one(self):
        for name in ("charlie", "alpha", "bravo"):
            self.h.scenario(name)
            self.h.plan[name] = [{"out": ok(name)}]
        r = self.h.run()
        names = [l.split("name=")[1].split()[0] for l in r.stdout.splitlines()
                 if l.startswith("ok ")]
        self.assertEqual(names, ["alpha", "bravo", "charlie"])

        r = self.h.run("--only", "bravo")
        self.assertIn("ok name=bravo", r.stdout)
        self.assertNotIn("alpha", r.stdout)


class ParseMarker(unittest.TestCase):
    def test_takes_the_marker_out_of_surrounding_noise(self):
        verdict, detail = scenariodrv.parse_marker(
            "INFO wgpu: picked adapter\n" + ok("alpha") + "\nreplay: seed 7\n")
        self.assertEqual(verdict["status"], "ok")
        self.assertEqual(verdict["name"], "alpha")
        self.assertEqual(detail, ["replay: seed 7"])

    def test_no_marker_yields_none(self):
        self.assertIsNone(scenariodrv.parse_marker("nothing here\n")[0])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-q"] + sys.argv[1:])
