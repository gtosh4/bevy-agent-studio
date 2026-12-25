#!/usr/bin/env python3
"""Measure whether the software-render path is byte-stable, instead of assuming it.

    scripts/env/determinism.py [--runs N] [--caps CAPS] [--vector-width W]
                               [--contrast-caps CAPS] [--contrast-vector-width W]
                               [--no-contrast] [--out-dir DIR]

Every visual check in this toolkit rests on lavapipe producing the same pixels
twice. lavapipe JIT-compiles shaders with LLVM tuned to the CPU it finds, and
Mesa's shader cache is not keyed on those CPU features, so "the same image"
is not the same thing as "the same pixels". This renders one fixed scene N
times and compares the files byte for byte, then renders the same scene again
under a *different* CPU-capability pin: that second series is what shows
whether the pin is load-bearing or decorative.

The method is the one Bevy used to qualify its own screenshot baselines
(bevyengine/bevy#16488): run it N times and diff, before trusting a baseline.

A third phase renders under the pin into a cache the *other* pin just wrote,
which is the cross-machine hazard Red Hat KB 6998839 describes: the shader
cache is not keyed on CPU features, so a cache carried between machines can
hand back code compiled for a CPU that is not this one.

A blank frame is never stable output. The fixture refuses to report success for
a uniform frame, and this fails a series whose frames carry fewer distinct
pixel values than `--min-distinct`, because N identical blank images compare
equal and would otherwise read as the strongest possible result.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURE = ROOT / "fixtures" / "render" / "Cargo.toml"
MARKER = "RENDER ok"
# The fixture's scene covers a lit floor, two shaded primitives and a shadow;
# its distinct-value counter stops at 65. Anything in single digits is not that
# scene, whatever it is.
MIN_DISTINCT = 16


class Problem(Exception):
    """A condition the user has to resolve; reported without a traceback."""


def render(out: Path, env: dict[str, str]) -> tuple[str, int]:
    """Render once, returning the fixture's report line and its distinct count.

    Goes through run_app.sh rather than invoking cargo directly because a Bevy
    process here can take a signal in driver teardown after a clean exit; the
    marker and the file are the verdict.
    """
    out.unlink(missing_ok=True)
    cmd = [
        str(ROOT / "scripts" / "env" / "run_app.sh"),
        "--expect", MARKER,
        "--expect-file", str(out),
        "--",
        str(ROOT / "scripts" / "env" / "dev.sh"), "--cpu",
        "cargo", "run", "--release", "--manifest-path", str(FIXTURE),
        "--", "--out", str(out),
    ]
    done = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    report = next((ln for ln in done.stdout.splitlines() if ln.startswith(MARKER)), "")
    if done.returncode != 0 or not report:
        tail = "\n".join((done.stdout + done.stderr).strip().splitlines()[-15:])
        raise Problem(f"render failed (exit {done.returncode}):\n{tail}")
    fields = dict(
        field.split("=", 1) for field in report.split() if "=" in field
    )
    return report, int(fields.get("distinct", 0))


def series(label: str, runs: int, out_dir: Path, caps: str | None,
           width: str | None) -> dict[str, object]:
    """Render the same scene `runs` times under one capability setting."""
    env = dict(os.environ)
    if caps:
        env["BEVY_DEV_CPU_CAPS"] = caps
    if width:
        env["BEVY_DEV_VECTOR_WIDTH"] = width

    digests: list[str] = []
    distincts: list[int] = []
    reported = ""
    for index in range(runs):
        out = out_dir / f"{label}-{index + 1}.png"
        report, distinct = render(out, env)
        digests.append(hashlib.sha256(out.read_bytes()).hexdigest())
        distincts.append(distinct)
        reported = report
        print(f"  {label} run {index + 1}/{runs}  {digests[-1][:16]}  distinct={distinct}")

    return {
        "label": label,
        "digests": digests,
        "distinct": min(distincts),
        "report": reported,
        "stable": len(set(digests)) == 1,
    }


def shared_cache_probe(out_dir: Path, caps: tuple[str | None, str | None],
                       contrast: tuple[str, str]) -> str:
    """Render under one pin into a cache another pin just wrote.

    Mesa's shader cache is keyed on the shader, not on the CPU features the
    cached code was compiled for, so this is the shape of the cross-machine
    hazard Red Hat KB 6998839 describes: the second render is the one that
    would read code it did not compile. Returns the digest it produced, which
    the caller compares against both series.
    """
    shared = out_dir / "shared-cache"
    shutil.rmtree(shared, ignore_errors=True)
    shared.mkdir(parents=True)

    env = dict(os.environ)
    env["BEVY_DEV_SHADER_CACHE"] = str(shared)
    env["BEVY_DEV_CPU_CAPS"], env["BEVY_DEV_VECTOR_WIDTH"] = contrast
    render(out_dir / "shared-cache-warm.png", env)

    if caps[0]:
        env["BEVY_DEV_CPU_CAPS"] = caps[0]
    else:
        env.pop("BEVY_DEV_CPU_CAPS")
    if caps[1]:
        env["BEVY_DEV_VECTOR_WIDTH"] = caps[1]
    else:
        env.pop("BEVY_DEV_VECTOR_WIDTH")
    out = out_dir / "shared-cache-read.png"
    render(out, env)
    return hashlib.sha256(out.read_bytes()).hexdigest()


def verdict(result: dict[str, object]) -> list[str]:
    """What one series proves, and what disqualifies it."""
    problems = []
    unique = sorted(set(result["digests"]))
    if len(unique) != 1:
        problems.append(
            f"{result['label']}: {len(unique)} distinct outputs across "
            f"{len(result['digests'])} runs: {', '.join(d[:16] for d in unique)}"
        )
    if int(result["distinct"]) < MIN_DISTINCT:
        problems.append(
            f"{result['label']}: frames carry {result['distinct']} distinct pixel "
            f"values (< {MIN_DISTINCT}); identical near-blank frames are not stability"
        )
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render one fixed scene N times and compare the files byte for byte.")
    parser.add_argument("--runs", type=int, default=5,
                        help="renders per series (default 5)")
    parser.add_argument("--caps", default=None,
                        help="GALLIUM_OVERRIDE_CPU_CAPS for the baseline series; "
                             "default is whatever scripts/env/dev.sh pins")
    parser.add_argument("--vector-width", default=None,
                        help="LP_NATIVE_VECTOR_WIDTH for the baseline series")
    parser.add_argument("--contrast-caps", default="avx",
                        help="capabilities for the contrast series (default avx)")
    parser.add_argument("--contrast-vector-width", default="256",
                        help="vector width for the contrast series (default 256)")
    parser.add_argument("--no-contrast", action="store_true",
                        help="only measure the pinned series")
    parser.add_argument("--out-dir", default="tmp/determinism",
                        help="where the rendered frames go (default tmp/determinism)")
    args = parser.parse_args()

    if args.runs < 2:
        print("determinism.py: --runs must be at least 2 to compare anything", file=sys.stderr)
        return 2

    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        results = [series("pinned", args.runs, out_dir, args.caps, args.vector_width)]
        if not args.no_contrast:
            results.append(series("contrast", args.runs, out_dir,
                                  args.contrast_caps, args.contrast_vector_width))
    except Problem as problem:
        print(f"determinism.py: {problem}", file=sys.stderr)
        return 1

    print()
    for result in results:
        print(f"{result['label']}: {result['report']}")
        print(f"{result['label']}: sha256 {sorted(set(result['digests']))[0]}")

    problems = [line for result in results for line in verdict(result)]

    # The contrast series is evidence either way and never a failure: if its
    # hash differs, the pin is what makes the baseline hold; if it matches, the
    # pin is insurance rather than the cause, and that is the finding — but it
    # is only knowable by running both.
    if len(results) == 2:
        same = results[0]["digests"][0] == results[1]["digests"][0]
        print(f"pin is load-bearing: {'no, both pins agree' if same else 'yes, hashes differ'}")

        try:
            shared = shared_cache_probe(
                out_dir, (args.caps, args.vector_width),
                (args.contrast_caps, args.contrast_vector_width))
        except Problem as problem:
            print(f"determinism.py: {problem}", file=sys.stderr)
            return 1
        print(f"shared cache, pinned read: sha256 {shared}")
        if shared == results[0]["digests"][0]:
            print("shared cache: no stale reuse observed; the pinned pixels came back")
        elif shared == results[1]["digests"][0]:
            problems.append(
                "shared cache: a run under the pin returned the other pin's pixels — "
                "cached code compiled under different CPU capabilities was reused")
        else:
            problems.append(
                f"shared cache: produced a third image ({shared[:16]}), matching neither series")

    for problem in problems:
        print(f"determinism.py: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
