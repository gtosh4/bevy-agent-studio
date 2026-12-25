#!/usr/bin/env python3
"""Measure whether a skill earns the tokens it costs.

    scripts/evals/run.py [case...] [--repeat N] [--budget USD] [--dry-run] [--prune]

Every public skill collection mixes real content with padding, and nothing in
them distinguishes the two. This runs each case twice from a fresh session —
once with the skill under test, once without — and reports the delta in pass
rate and in tokens. A skill that moves no assertion is padding with a price,
and deleting it is the finding.

Both arms start from `--no-skills`, so the only difference between them is the
one skill loaded with `--skill`. Other skills are absent from both rather than
present in both, which keeps a second skill from supplying the answer.

The grader never runs inside the workspace the agent wrote to, and never uses
the agent's own report of what it did. Models edit tests to pass them, so the
only trustworthy signal is what the files say afterwards, judged by code the
run could not reach.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CASES = ROOT / "evals" / "cases"
# A case that needs longer than this has stopped being an eval and become a
# task; a case that costs more is not worth running twice per arm per repeat.
DEFAULT_MAX_TIME = "300"
DEFAULT_MAX_COST = "1.50"
# Placeholder a case workspace writes where it needs this checkout's path. An
# `.mcp.json` naming the bundled server is the only use so far, and it is why
# the substitution exists at all: a committed workspace cannot hard-code the
# absolute path of a machine it has never seen.
TOOLKIT_TOKEN = "{{TOOLKIT}}"


class Problem(Exception):
    """A condition the user has to resolve; reported without a traceback."""


@dataclass
class Run:
    """One session: what it cost, and what it left behind."""
    arm: str
    workspace: Path
    text: str
    tokens: int
    cost: float
    seconds: float
    exit_code: int
    checks: dict[str, bool] = field(default_factory=dict)


# --------------------------------------------------------------------- running

def parse_stream(stdout: str) -> tuple[str, int, float]:
    """Total tokens, total cost, and the final assistant text.

    Usage is reported per message rather than once at the end, so the totals
    are a sum. Cache reads are counted: they are cheaper, not free, and a skill
    that bloats the prompt shows up here.
    """
    tokens = 0
    cost = 0.0
    text = ""
    for line in stdout.splitlines():
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "message_start":
            usage = event.get("message", {}).get("usage") or {}
            tokens += usage.get("totalTokens", 0)
            cost += (usage.get("cost") or {}).get("total", 0.0)
        elif event.get("type") == "agent_end":
            for msg in reversed(event.get("messages", [])):
                if msg.get("role") != "assistant":
                    continue
                parts = [c.get("text", "") for c in msg.get("content", [])
                         if c.get("type") == "text"]
                if parts:
                    text = "\n".join(parts)
                    break
    return text, tokens, cost


def run_arm(case: dict, case_dir: Path, arm: str, model: str | None) -> Run:
    """One headless session in a scratch copy of the case's workspace."""
    workspace = Path(tempfile.mkdtemp(prefix=f"eval-{case_dir.name}-{arm}-"))
    setup = case_dir / "workspace"
    if setup.is_dir():
        shutil.copytree(setup, workspace, dirs_exist_ok=True)
        # A workspace that wires an MCP server has to name where the server
        # lives, and that path is this checkout's. Substituted after the copy
        # so the committed file stays machine-independent, and in both arms
        # equally: the server is part of the repository the case is pretending
        # to be, not part of the skill under test.
        for path in workspace.rglob("*"):
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if TOOLKIT_TOKEN in text:
                path.write_text(text.replace(TOOLKIT_TOKEN, str(ROOT)), encoding="utf-8")

    cmd = ["omp", "-p", "--mode", "json", "--cwd", str(workspace),
           "--max-time", str(case.get("maxTime", DEFAULT_MAX_TIME)),
           "--max-cost", str(case.get("maxCost", DEFAULT_MAX_COST)),
           "--no-skills"]
    if model or case.get("model"):
        cmd += ["--model", model or case["model"]]
    if arm == "with":
        # A bare name is one of the toolkit's own skills; a path lets a case
        # point at a fixture, which is how the control case works.
        ref = case["skill"]
        skill = ROOT / ref if "/" in ref else ROOT / "skills" / ref
        if not (skill / "SKILL.md").is_file():
            raise Problem(f"no skill at {skill}/SKILL.md")
        cmd += ["--skill", str(skill)]
    cmd.append(case["prompt"])

    started = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = time.monotonic() - started
    text, tokens, cost = parse_stream(proc.stdout)
    return Run(arm, workspace, text, tokens, cost, elapsed, proc.returncode)


# --------------------------------------------------------------------- grading

def load_checks(case_dir: Path, case: dict) -> dict:
    """Every `check_*` function a case's grader defines.

    Two cases that ask the same question share one grader, so the control case
    is judged by exactly the code that judges the real one — a second copy
    could drift and would make the comparison meaningless.
    """
    ref = case.get("grader")
    path = (ROOT / ref) if ref else (case_dir / "grade.py")
    if not path.is_file():
        raise Problem(f"{case_dir.name} has no grader at {path}; a case without one proves nothing")
    spec = importlib.util.spec_from_file_location(f"grade_{case_dir.name}", path)
    mod = importlib.util.module_from_spec(spec)
    # Registered before execution: a grader using @dataclass or typing lookups
    # resolves them through sys.modules, and a path-loaded module is not there.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return {n[len("check_"):]: getattr(mod, n)
            for n in dir(mod) if n.startswith("check_")}


def grade(run: Run, checks: dict, retired: set[str]) -> None:
    for name, fn in checks.items():
        if name in retired:
            continue
        try:
            run.checks[name] = bool(fn(run.workspace, run))
        except Exception as exc:  # a grader that explodes is a failed check
            print(f"    grader {name} raised {exc!r}", file=sys.stderr)
            run.checks[name] = False


# ------------------------------------------------------------------- reporting

def summarise(runs: list[Run]) -> dict:
    names = sorted({n for r in runs for n in r.checks})
    out = {}
    for arm in ("without", "with"):
        arm_runs = [r for r in runs if r.arm == arm]
        passes = {n: sum(1 for r in arm_runs if r.checks.get(n)) for n in names}
        out[arm] = {
            "runs": len(arm_runs),
            "passes": passes,
            "rate": (sum(passes.values()) / (len(names) * len(arm_runs))) if names and arm_runs else 0.0,
            "tokens": statistics.median([r.tokens for r in arm_runs]) if arm_runs else 0,
            "cost": sum(r.cost for r in arm_runs),
        }
    return out


def uninformative(summary: dict, repeats: int) -> list[str]:
    """Assertions that passed every time in both arms.

    They cost a grader and tell nobody anything: the skill did not move them,
    and neither did its absence. Keeping them inflates the pass rate and hides
    the assertions that do discriminate.
    """
    out = []
    for name, hits in summary["with"]["passes"].items():
        if hits == repeats and summary["without"]["passes"].get(name) == repeats:
            out.append(name)
    return sorted(out)


def report(name: str, summary: dict, dead: list[str]) -> None:
    w, o = summary["with"], summary["without"]
    delta = w["rate"] - o["rate"]
    extra = w["tokens"] - o["tokens"]
    verdict = ("earns its cost" if delta > 0 else
               "NO measured benefit" if extra > 0 else "no effect")
    print(f"\n{name}: {verdict}")
    print(f"  pass rate   without {o['rate']:.0%}   with {w['rate']:.0%}   "
          f"delta {delta:+.0%}")
    print(f"  tokens      without {o['tokens']:,}   with {w['tokens']:,}   "
          f"delta {extra:+,}")
    print(f"  spend       ${o['cost'] + w['cost']:.3f}")
    for check in sorted(w["passes"]):
        print(f"    {check:<34} {o['passes'].get(check, 0)} -> {w['passes'][check]}")
    if dead:
        print(f"  uninformative (passed in both arms every time): {', '.join(dead)}")


# ----------------------------------------------------------------------- driver

def load_case(case_dir: Path) -> dict:
    path = case_dir / "case.json"
    if not path.is_file():
        raise Problem(f"{case_dir} has no case.json")
    case = json.loads(path.read_text())
    for key in ("skill", "prompt"):
        if key not in case:
            raise Problem(f"{path} is missing `{key}`")
    return case


def prune(case_dir: Path, case: dict, dead: list[str]) -> None:
    """Retire assertions that discriminate nothing, in the case's own data.

    Retiring is a data edit rather than a rewrite of the grader, so it is
    reviewable in a diff and reversible by deleting a line.
    """
    retired = sorted(set(case.get("retired", [])) | set(dead))
    case["retired"] = retired
    (case_dir / "case.json").write_text(json.dumps(case, indent=2) + "\n")
    print(f"  retired {len(dead)} assertion(s) in {case_dir.name}/case.json")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cases", nargs="*", help="case names (default: all)")
    ap.add_argument("--repeat", type=int, default=1,
                    help="sessions per arm; above 1 turns a pass/fail into a rate")
    ap.add_argument("--budget", type=float, default=2.0,
                    help="refuse to start if the estimated spend exceeds this (USD)")
    ap.add_argument("--model", help="override the model for every case")
    ap.add_argument("--dry-run", action="store_true",
                    help="validate cases and print the plan without spending")
    ap.add_argument("--prune", action="store_true",
                    help="retire assertions that passed in both arms every time")
    ap.add_argument("--keep", action="store_true", help="keep the scratch workspaces")
    args = ap.parse_args(argv)

    if not CASES.is_dir():
        raise Problem(f"no cases at {CASES}")
    names = args.cases or sorted(p.name for p in CASES.iterdir() if (p / "case.json").is_file())
    if not names:
        raise Problem(f"no cases found under {CASES}")

    plan = []
    for name in names:
        case_dir = CASES / name
        case = load_case(case_dir)
        checks = load_checks(case_dir, case)
        active = sorted(set(checks) - set(case.get("retired", [])))
        if not active:
            raise Problem(f"{name} has no active assertions; every one was retired")
        plan.append((case_dir, case, checks, active))

    sessions = len(plan) * 2 * args.repeat
    ceiling = sum(float(c.get("maxCost", DEFAULT_MAX_COST)) for _, c, _, _ in plan) * 2 * args.repeat
    print(f"{len(plan)} case(s), {sessions} session(s), worst case ${ceiling:.2f}")
    for case_dir, case, _, active in plan:
        print(f"  {case_dir.name}: skill={case['skill']} assertions={len(active)}"
              f" retired={len(case.get('retired', []))} grader={case.get('grader', 'grade.py')}")
    if args.dry_run:
        return 0
    if ceiling > args.budget:
        raise Problem(f"worst case ${ceiling:.2f} exceeds --budget {args.budget:.2f}; "
                      f"raise it deliberately")
    if not shutil.which("omp"):
        raise Problem("`omp` is not on PATH; the runner needs it to start a session")

    failures = 0
    for case_dir, case, checks, _ in plan:
        retired = set(case.get("retired", []))
        runs: list[Run] = []
        for _ in range(args.repeat):
            for arm in ("without", "with"):
                run = run_arm(case, case_dir, arm, args.model)
                grade(run, checks, retired)
                runs.append(run)
                print(f"  {case_dir.name} [{arm}] {run.seconds:.0f}s "
                      f"{run.tokens:,} tok ${run.cost:.3f} "
                      f"{sum(run.checks.values())}/{len(run.checks)}")
        summary = summarise(runs)
        dead = uninformative(summary, args.repeat)
        report(case_dir.name, summary, dead)
        if args.prune and dead:
            prune(case_dir, case, dead)
        if summary["with"]["rate"] <= summary["without"]["rate"] and summary["with"]["tokens"] > summary["without"]["tokens"]:
            failures += 1
        if not args.keep:
            for run in runs:
                shutil.rmtree(run.workspace, ignore_errors=True)

    if failures:
        print(f"\n{failures} skill(s) cost tokens and moved no assertion.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as exc:
        print(f"evals: {exc}", file=sys.stderr)
        sys.exit(2)
