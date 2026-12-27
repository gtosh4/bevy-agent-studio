#!/usr/bin/env python3
"""Run every scenario against a game binary and apply the flake policy.

    scripts/test/scenarios.py --dir <scenario dir> [--flakes <flakes.toml>]
                              [--only <name>] [--retries 1] [--bless]
                              -- <cmd...>

Two things here are load-bearing.

The verdict is the marker the binary prints, never its exit status: a Bevy
process on this stack intermittently takes a signal in graphics-driver teardown
*after* a clean exit (see scripts/env/run_app.sh for the evidence). Judging by
exit status makes runs randomly red, which is how a suite gets switched off.

The flake policy has teeth because the usual death of a scenario suite is
disablement, not failure. A quarantine is a dated promise with an owner: it
stops failing the build, but when its date passes it fails the build itself,
and an entry naming a scenario that no longer exists fails too. There is no
way to park a scenario quietly and forget it.
"""

from __future__ import annotations

import argparse
import difflib
import re
import subprocess
import sys
import tomllib
from datetime import date
from pathlib import Path

MARKER = re.compile(r"^SCENARIO (?P<status>ok|fail)\b(?P<rest>.*)$")
FIELD = re.compile(r"(\w[\w-]*)=(\S+)")
# The rewrite is textual because scenario files are hand-written: round-tripping
# through tomllib would drop every comment and reorder the keys, so a blessed
# hash would arrive in review as an unreadable diff.
HASH_LINE = re.compile(r'^(?P<head>\s*expected_hash\s*=\s*)"[^"]*"(?P<tail>.*)$')
FLAKE_FIELDS = ("scenario", "owner", "opened", "expires", "reason")


class Problem(Exception):
    """A condition the caller has to resolve; reported without a traceback."""


def parse_marker(stdout: str) -> tuple[dict | None, list[str]]:
    """The verdict and the detail lines the binary printed after it.

    Anything before the marker is the app's own noise (Bevy logs a great deal
    of it); anything after is the human-readable detail that has to reach the
    report, because a failure plus the seed is what makes a run reproducible.
    """
    lines = stdout.splitlines()
    for i, line in enumerate(lines):
        m = MARKER.match(line.strip())
        if not m:
            continue
        fields = dict(FIELD.findall(m.group("rest")))
        fields["status"] = m.group("status")
        detail = [l.rstrip() for l in lines[i + 1:] if l.strip()]
        return fields, detail
    return None, [l.rstrip() for l in lines if l.strip()]


# The flake policy's conventional filename, skipped during discovery and used
# as the default when `--flakes` is not given.
FLAKES = "flakes.toml"


def load_scenarios(directory: Path, only: str | None) -> list[tuple[Path, str, str | None]]:
    """Each scenario file with the name it declares and the hash it pins.

    The declared `name` wins over the filename, and a disagreement is an error
    rather than a silent mismatch: flake entries and the game both key off the
    declared name, so a renamed file would otherwise quietly lose its
    quarantine.

    `expected_hash` comes back too, because its absence is invisible from the
    outside: an unpinned scenario reports `ok` with a hash nobody compares, so
    only the file says whether the hash check checks anything.
    """
    if not directory.is_dir():
        raise Problem(f"scenario directory {directory} does not exist")
    out: list[tuple[Path, str, str | None]] = []
    for path in sorted(directory.glob("*.toml")):
        # The flake policy is the one other TOML file that belongs in here, and
        # putting it beside the scenarios it quarantines is the obvious place
        # to put it. Reading it as a scenario fails on its missing `name`,
        # which reads as a broken scenario rather than as a misplaced file.
        if path.name == FLAKES:
            continue
        try:
            data = tomllib.loads(path.read_text())
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise Problem(f"{path}: cannot read scenario: {exc}")
        name = data.get("name")
        if not isinstance(name, str) or not name:
            raise Problem(f"{path}: missing top-level string key `name`")
        if only and name != only:
            continue
        out.append((path, name, data.get("expected_hash")))
    if only and not out:
        raise Problem(f"no scenario named '{only}' in {directory}")
    if not out:
        raise Problem(f"no *.toml scenarios in {directory}")
    return out


def load_flakes(path: Path | None) -> dict[str, dict]:
    """The quarantine list, rejected whole if any entry is incomplete.

    Field checking happens before a single scenario runs: an entry without an
    owner or an expiry is an anonymous, permanent exemption, which is the thing
    this script exists to prevent.
    """
    if path is None:
        return {}
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise Problem(f"{path}: cannot read flake list: {exc}")
    entries: dict[str, dict] = {}
    for i, entry in enumerate(data.get("flake", [])):
        missing = [f for f in FLAKE_FIELDS if not entry.get(f)]
        if missing:
            raise Problem(f"{path}: flake entry {i + 1} is missing {', '.join(missing)}")
        for field in ("opened", "expires"):
            value = entry[field]
            if isinstance(value, date):
                entry[field] = value.isoformat()
            try:
                date.fromisoformat(str(entry[field]))
            except ValueError:
                raise Problem(f"{path}: flake entry {i + 1} has invalid {field} "
                              f"'{entry[field]}'; expected YYYY-MM-DD")
        name = entry["scenario"]
        if name in entries:
            raise Problem(f"{path}: two flake entries for scenario '{name}'")
        entries[name] = entry
    return entries


def dump_paths(path: Path, name: str) -> tuple[Path, Path]:
    """The blessed state dump and the one this run produced."""
    return path.with_name(f"{name}.state"), path.with_name(f"{name}.state.actual")


def promote_dump(path: Path, name: str) -> None:
    """Make this run's dump the baseline, alongside the hash it was blessed with.

    The two are written together on purpose: a baseline that disagreed with the
    pinned hash would produce a diff showing no difference, which is worse than
    no baseline at all.
    """
    blessed, actual = dump_paths(path, name)
    if actual.is_file():
        blessed.write_text(actual.read_text(encoding="utf-8"), encoding="utf-8")
        actual.unlink()


def dump_diff(path: Path, name: str) -> list[str]:
    """The lines that changed, which is what a hash mismatch does not say.

    `expected 9ff6, got 7a76` sends a reader back through the whole scenario by
    hand. The runner dumps the published state one line per field, so the two
    diffed name the field — the move this borrows from a project whose own
    drift instrument pairs every hash with the transcript that produced it.
    """
    blessed, actual = dump_paths(path, name)
    if not actual.is_file():
        return ["the run wrote no state dump"]
    if not blessed.is_file():
        return [f"no blessed dump at {blessed.name}; re-run with --bless once the change is intended"]
    lines = list(difflib.unified_diff(
        blessed.read_text(encoding="utf-8").splitlines(),
        actual.read_text(encoding="utf-8").splitlines(),
        fromfile=blessed.name, tofile=actual.name, lineterm="", n=1,
    ))
    # A long diff is a rewrite, not a regression to read here; the files stay on
    # disk either way and naming them is more use than printing two hundred lines.
    if len(lines) > 40:
        return lines[:40] + [f"... {len(lines) - 40} more; diff {blessed} {actual}"]
    return lines or ["the dumps are identical, so the hash was pinned from different state"]


def rebless(path: Path, digest: str) -> None:
    """Replace the expected hash in place, preserving the rest of the file."""
    lines = path.read_text().splitlines()
    for i, line in enumerate(lines):
        m = HASH_LINE.match(line)
        if m:
            lines[i] = f'{m.group("head")}"{digest}"{m.group("tail")}'
            break
    else:
        # A scenario with no hash yet gets the key in the top-level table: past
        # the first `[table]` or `[[array]]` header the key would silently
        # belong to that table instead.
        insert = next((i for i, l in enumerate(lines) if l.lstrip().startswith("[")),
                      len(lines))
        lines.insert(insert, f'expected_hash = "{digest}"')
    path.write_text("\n".join(lines) + "\n")


def invoke(cmd: list[str], scenario: Path) -> tuple[dict | None, list[str]]:
    proc = subprocess.run([*cmd, "--scenario", str(scenario)],
                          capture_output=True, text=True)
    verdict, detail = parse_marker(proc.stdout)
    if proc.stderr.strip():
        detail += [l.rstrip() for l in proc.stderr.splitlines() if l.strip()]
    if verdict is None:
        detail = [f"exit status {proc.returncode}, no verdict marker"] + detail[-20:]
    return verdict, detail


def describe(verdict: dict | None) -> str:
    if verdict is None:
        return "reason=no-marker"
    parts = []
    for key in ("seed", "step", "frames", "reason", "faults", "ambiguities", "hash"):
        if verdict.get(key):
            parts.append(f"{key}={verdict[key]}")
    return " ".join(parts)


def reason_of(verdict: dict | None) -> str:
    return "no-marker" if verdict is None else verdict.get("reason", "unknown")


def attempt(cmd: list[str], path: Path, retries: int,
            bless: bool) -> tuple[dict | None, list[str], int]:
    """Run one scenario, retrying a failure, and report how many tries it took.

    A failure that --bless will accept is not retried: the second run would
    fail identically and only cost the wall clock.
    """
    for tries in range(1, retries + 2):
        verdict, detail = invoke(cmd, path)
        if verdict is not None and verdict["status"] == "ok":
            return verdict, detail, tries
        if bless and reason_of(verdict) == "hash-mismatch" and verdict.get("hash"):
            return verdict, detail, tries
    return verdict, detail, tries


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Run scenarios against a game binary and apply the flake policy.")
    ap.add_argument("--dir", required=True, type=Path, help="directory of *.toml scenarios")
    ap.add_argument("--flakes", type=Path, help="TOML file of [[flake]] entries")
    ap.add_argument("--only", help="run just the scenario with this name")
    ap.add_argument("--retries", type=int, default=1,
                    help="extra attempts for a failing scenario (default 1)")
    ap.add_argument("--bless", action="store_true",
                    help="rewrite expected_hash from the reported hash, and pin an "
                         "unpinned scenario")
    ap.add_argument("--max-ambiguities", type=int, default=None, metavar="N",
                    help="fail a run that reports more than N pairs of unordered "
                         "systems (default: report the count, fail on nothing)")
    ap.add_argument("cmd", nargs=argparse.REMAINDER,
                    help="-- followed by the command that runs the game")
    args = ap.parse_args(argv)

    cmd = args.cmd[1:] if args.cmd and args.cmd[0] == "--" else args.cmd
    if not cmd:
        raise Problem("no command; pass it after `--`")
    if args.retries < 0:
        raise Problem("--retries cannot be negative")

    # Beside the scenarios unless told otherwise: a policy file nobody passes
    # is a policy file nobody applies, and the quarantine silently stops
    # holding.
    flakes_path = args.flakes
    if flakes_path is None and (args.dir / FLAKES).is_file():
        flakes_path = args.dir / FLAKES
    flakes = load_flakes(flakes_path)
    scenarios = load_scenarios(args.dir, args.only)

    passed = flaky = quarantined = blessed = 0
    failures: list[str] = []
    errors: list[str] = []
    today = date.today()

    for name, entry in flakes.items():
        if date.fromisoformat(entry["expires"]) < today:
            errors.append(f"ERROR flake entry for '{name}' expired {entry['expires']} "
                          f"(owner {entry['owner']}): fix the scenario or delete it, "
                          f"the quarantine is over")

    known = {name for _, name, _ in scenarios}
    if not args.only:
        for name in flakes:
            if name not in known:
                errors.append(f"ERROR flake entry names scenario '{name}', which does not "
                              f"exist in {args.dir}: delete the stale entry")

    for path, name, expected in scenarios:
        entry = flakes.get(name)
        verdict, detail, tries = attempt(cmd, path, args.retries, args.bless)
        facts = describe(verdict)

        if args.bless and verdict is not None and verdict["status"] == "fail" \
                and verdict.get("reason") == "hash-mismatch" and verdict.get("hash"):
            rebless(path, verdict["hash"])
            promote_dump(path, name)
            blessed += 1
            print(f"BLESSED name={name} {facts} — rewrote expected_hash in {path}")
            continue

        if verdict is not None and verdict["status"] == "ok":
            if not expected and verdict.get("hash"):
                # A pass against no pinned hash proves nothing, so it is either
                # pinned now or reported; it must not slip through as a pass.
                if args.bless:
                    rebless(path, verdict["hash"])
                    promote_dump(path, name)
                    blessed += 1
                    print(f"BLESSED name={name} {facts} — pinned expected_hash in {path}")
                else:
                    failures.append(name)
                    print(f"UNPINNED name={name} {facts} — no expected_hash in {path}; "
                          f"re-run with --bless to pin this hash")
                continue
            # A ceiling rather than a zero, and off unless asked for: a project
            # adopting this mid-flight has a handful on day one, and a check
            # that turns the whole suite red is a check that gets deleted. Set
            # it to the count you have, then walk it down.
            races = int(verdict.get("ambiguities") or 0)
            if args.max_ambiguities is not None and races > args.max_ambiguities:
                failures.append(name)
                print(f"FAIL name={name} {facts} — {races} unordered system pair(s), "
                      f"over the --max-ambiguities={args.max_ambiguities} ceiling")
                for line in detail:
                    print(f"  {line}")
                continue
            if tries > 1:
                flaky += 1
                print(f"FLAKY name={name} {facts} — failed {tries - 1} time(s) "
                      f"before passing; not counted as a pass")
            else:
                passed += 1
                print(f"ok name={name} {facts}")
            if entry:
                # An improvement over expectations must never break a build, so
                # this is a nudge to delete the entry, not a failure.
                print(f"  WARNING quarantined scenario '{name}' passed; "
                      f"retire the flake entry (owner {entry['owner']})")
            continue

        if entry:
            quarantined += 1
            print(f"QUARANTINED name={name} {facts} — flake entry owned by "
                  f"{entry['owner']}, expires {entry['expires']}: {entry['reason']}")
        else:
            failures.append(name)
            print(f"FAIL name={name} {facts}")
        if verdict is not None and verdict.get("reason") == "hash-mismatch":
            for line in dump_diff(path, name):
                print(f"  {line}")
        for line in detail:
            print(f"  {line}")

    for line in errors:
        print(line)

    tail = f" blessed={blessed}" if blessed else ""
    counts = f"passed={passed} flaky={flaky} quarantined={quarantined}"
    if failures or errors:
        # `failed` counts scenarios only; a policy error is reported on its own
        # line above and is why the verdict is `fail` even when it reads zero.
        print(f"SCENARIOS fail {counts} failed={len(failures)}{tail}")
        return 1
    print(f"SCENARIOS ok {counts}{tail}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as exc:
        print(f"scenarios.py: {exc}", file=sys.stderr)
        sys.exit(2)
