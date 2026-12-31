#!/usr/bin/env python3
"""Budgets on the things that get bigger, and a reason attached to every rise.

    scripts/budget.py [repo-root]
    scripts/budget.py --raise dependencies=14 --why "lightyear needs its own serde"
    scripts/budget.py --tighten

Software does not become complicated in a decision somebody would have argued
about. It becomes complicated one reasonable addition at a time, each of which
is smaller than the cost of objecting to it, and the cost is paid later by
whoever has to hold the whole thing in their head. An agent makes this worse in
a specific way: it is tireless, it never finds an addition tedious, and asked to
make something work it will add rather than reconsider.

So the backpressure here is not a rule in a document, which an agent reads and
agrees with and then adds a crate anyway. It is **a number that is in the way**.

Seven measures, each a thing that is cheap to add and expensive to have:

| Measure | Why this one |
|---|---|
| `crates` | a crate is a boundary, and a boundary nobody needed is indirection |
| `dependencies` | the only number here that someone else gets to change under you |
| `features` | every flag doubles the configurations that are supposed to work |
| `public_items` | API surface is the part you cannot take back |
| `long_files` | a file past the limit is a split somebody decided not to do |
| `open_items` | a backlog nobody can read is a backlog nobody prioritises |
| `active_items` | work in flight is work not finished; the limit is the point |

The mechanism is the bless mechanism this repository already uses for state
hashes, with one addition: **a rise needs a reason, and the reason goes in the
file.** `--raise` refuses without `--why`, so every ceiling in `budgets.toml`
carries the argument for its current value, and raising one is a line in a diff
that a reviewer reads. Nothing here forbids anything. It makes the question
"do we need this" get asked once, in writing, by the person adding the thing.

Two smaller behaviours keep the numbers honest in the other direction. A budget
well above its measure is reported as **slack**: it is not constraining
anything, and a ceiling nobody can reach is decoration. `--tighten` pulls every
budget down to what the repository currently is, which is the move to make
after deleting something, and it never raises.

The measures are deliberately crude — regular expressions over source, not a
compiler. A crude measure that runs in a second and is in everybody's way beats
an exact one that runs in a minute and gets switched off, and none of these is
load-bearing enough to need the exact figure. What matters is the direction.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

CONFIG = "budgets.toml"

DEFAULT_SETTINGS = {
    # A file past this is a split somebody decided not to do. Matches the
    # docs corpus's own limit so there is one number in this repository for
    # "too long to hold in your head".
    "long_file_lines": 400,
    # Directories that are never measured: build output, vendored history, and
    # the scratch trees the instruments write into.
    "exclude": ["target", ".git", "out", "tmp", "node_modules"],
}

# `pub(crate)` and friends are not surface: they are visible inside the crate
# and can be changed without telling anyone. Only bare `pub` counts.
PUBLIC = re.compile(r"^\s*pub\s+(?:async\s+)?(?:fn|struct|enum|trait|type|const|static|mod)\b", re.M)
# A dependency table heading, and the key that starts a dependency line.
DEP_TABLE = re.compile(r"^\[(?:[\w-]+\.)?(?:dev-|build-)?dependencies\]\s*$")
DEP_SECTION = re.compile(r"^\[(?:[\w-]+\.)?(?:dev-|build-)?dependencies\.([\w-]+)\]\s*$")
TABLE = re.compile(r"^\[.*\]\s*$")
KEY = re.compile(r"^([\w-]+)\s*=")
PATH_DEP = re.compile(r"\bpath\s*=")


class Problem(Exception):
    """A condition the caller has to resolve; reported without a traceback."""


# ------------------------------------------------------------------ measuring


def sources(root: Path, settings: dict, suffix: str) -> list[Path]:
    excluded = set(settings["exclude"])
    out = []
    for path in root.rglob(f"*{suffix}"):
        if any(part in excluded for part in path.relative_to(root).parts):
            continue
        if path.is_file():
            out.append(path)
    return out


def manifests(root: Path, settings: dict) -> list[Path]:
    return [p for p in sources(root, settings, ".toml") if p.name == "Cargo.toml"]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def count_dependencies(root: Path, settings: dict) -> int:
    """Third-party crates this repository has taken on, counted once each.

    Path dependencies are excluded: a crate in this repository is already
    counted by `crates`, and counting it twice would make splitting a crate
    look like taking on a dependency.
    """
    names: set[str] = set()
    for manifest in manifests(root, settings):
        in_deps = False
        # The name of the dependency whose own table we are inside, if any. A
        # `[dependencies.serde]` block carries its keys on later lines, so
        # whether it is a path dependency is only known at the next heading.
        entry: str | None = None
        is_path = False

        # A sentinel heading so the last table is closed by the same code path
        # as every other one.
        lines = read(manifest).splitlines() + ["[end]"]
        for line in lines:
            if TABLE.match(line):
                if entry is not None and not is_path:
                    names.add(entry)
                section = DEP_SECTION.match(line)
                entry = section.group(1) if section else None
                is_path = False
                in_deps = bool(DEP_TABLE.match(line))
                continue
            if entry is not None:
                if PATH_DEP.match(line.strip()):
                    is_path = True
                continue
            if not in_deps:
                continue
            key = KEY.match(line)
            if key and not PATH_DEP.search(line):
                names.add(key.group(1))
    return len(names)


def count_features(root: Path, settings: dict) -> int:
    """Feature flags, excluding `default`.

    `default` is not a configuration anyone has to keep working separately; it
    is whichever of the others is on. Every other flag is a build that is
    supposed to compile and is usually never built.
    """
    total = 0
    for manifest in manifests(root, settings):
        in_features = False
        for line in read(manifest).splitlines():
            if TABLE.match(line):
                in_features = line.strip() in ("[features]", "[workspace.features]")
                continue
            if in_features:
                key = KEY.match(line)
                if key and key.group(1) != "default":
                    total += 1
    return total


def count_public_items(root: Path, settings: dict) -> int:
    """Public items in this repository's crates. **Templates are excluded.**

    This ceiling is for the surface a dependent must learn and this repository
    must keep working. A scaffold's `pub struct MainCamera` is neither: nothing
    imports it, and the game it is copied into owns it. Counting them moved the
    number by twelve when one template became a 2D and a 3D variant, which
    changed nobody's import list — the same disease the long-file ceiling had
    with test files, and the same treatment.
    """
    total = 0
    for path in sources(root, settings, ".rs"):
        if "templates" in path.relative_to(root).parts:
            continue
        total += len(PUBLIC.findall(read(path)))
    return total


def count_long_files(root: Path, settings: dict) -> int:
    """Source files over the limit. **Test files are excluded.**

    They were counted at first and the ceiling then moved three times in two
    commits, every time because a test file had grown — which is the growth
    this project wants. A ceiling that is raised whenever it fires is tracking
    rather than constraining, and the fix is the measure rather than the
    number: what a long-file limit is for is a *module* that should have been
    split, and a test file is a list.

    A file is a test when it is under a `tests/` directory or its name starts
    with `test_`, which is both languages' convention here.
    """
    limit = settings["long_file_lines"]
    total = 0
    for suffix in (".rs", ".py", ".sh"):
        for path in sources(root, settings, suffix):
            rel = path.relative_to(root)
            if "tests" in rel.parts or path.name.startswith("test_"):
                continue
            if read(path).count("\n") + 1 > limit:
                total += 1
    return total


def work_items(root: Path) -> list[dict]:
    items = []
    work = root / "work"
    if not work.is_dir():
        return items
    for path in sorted(work.glob("*.md")):
        if path.name == "STATUS.md":
            continue
        text = read(path)
        match = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
        front = match.group(1) if match else ""
        status = re.search(r"^status:\s*(\S+)\s*$", front, re.M)
        items.append({"path": path, "status": status.group(1) if status else ""})
    return items


# Budgets that are a policy rather than a description. The other five measure
# what the repository *is*, so pulling the ceiling down to the measurement is
# always right. These two say what is *allowed to be in flight*, and tightening
# them to today's count sets the limit to however much happens to be open — one
# run of `--tighten` on a quiet day makes the next item fail for no reason, and
# the limit stops being a decision anybody took.
POLICY = {"open_items", "active_items"}


MEASURES = {
    "crates": lambda root, s: len(manifests(root, s)),
    "dependencies": count_dependencies,
    "features": count_features,
    "public_items": count_public_items,
    "long_files": count_long_files,
    # Parked items are excluded: parking is the mechanism for *not* carrying
    # something, and counting a parked item against the backlog limit would
    # punish the one move that reduces what anybody has to read.
    "open_items": lambda root, s: sum(1 for i in work_items(root) if i["status"] != "parked"),
    "active_items": lambda root, s: sum(1 for i in work_items(root) if i["status"] == "active"),
}


# ------------------------------------------------------------------- the file


def load(root: Path) -> tuple[dict, dict]:
    path = root / CONFIG
    if not path.is_file():
        raise Problem(
            f"no {CONFIG} in {root}. Write one: a budget per measure, each with a "
            f"`why`. Measures are {', '.join(MEASURES)}."
        )
    doc = tomllib.loads(read(path))
    settings = dict(DEFAULT_SETTINGS)
    settings.update(doc.get("settings", {}))
    budgets = doc.get("budgets", {})
    for name in budgets:
        if name not in MEASURES:
            raise Problem(f"{CONFIG} budgets `{name}`, which is not a measure")
    return budgets, settings


def rewrite(root: Path, name: str, limit: int, why: str) -> None:
    """Rewrite one budget in place, keeping the file's comments and order.

    Textual, like the scenario runner's hash blessing and for the same reason:
    this file is hand-written and its comments are the argument. Round-tripping
    it through a TOML writer would drop them, and the argument is the point.
    """
    path = root / CONFIG
    text = read(path)
    header = re.search(rf"^\[budgets\.{re.escape(name)}\]\s*$", text, re.M)
    block = f'[budgets.{name}]\nlimit = {limit}\nwhy = "{why}"\n'
    if not header:
        text = text.rstrip("\n") + "\n\n" + block
    else:
        end = re.compile(r"^\[", re.M).search(text, header.end())
        # The blank line goes back: this file is read by people, and a rewrite
        # that silently welds the blocks together makes every later diff noisy
        # for a reason nobody can see.
        tail = "\n" + text[end.start():] if end else ""
        text = text[: header.start()] + block + tail
    path.write_text(text, encoding="utf-8")


# ------------------------------------------------------------------ reporting


def measure(root: Path, settings: dict) -> dict[str, int]:
    return {name: fn(root, settings) for name, fn in MEASURES.items()}


def report(budgets: dict, actual: dict[str, int]) -> int:
    over, slack = [], []
    rows = []
    for name in MEASURES:
        got = actual[name]
        budget = budgets.get(name)
        if budget is None:
            rows.append((name, got, "—", "unbudgeted"))
            continue
        limit = budget["limit"]
        if got > limit:
            over.append((name, got, limit))
            mark = "OVER"
        elif limit > got * 2 + 2:
            slack.append((name, got, limit))
            mark = "slack"
        else:
            mark = "ok"
        rows.append((name, got, limit, mark))

    width = max(len(name) for name in MEASURES)
    for name, got, limit, mark in rows:
        print(f"  {name:<{width}}  {got:>5}  / {str(limit):>5}  {mark}")

    for name, got, limit in slack:
        print(
            f"slack: {name} is budgeted at {limit} and measures {got}. A ceiling "
            f"nothing can reach constrains nothing — lower it, or `--tighten`."
        )
    for name, got, limit in over:
        print(
            f"OVER: {name} is {got}, budgeted {limit}. Either this is not needed, "
            f"or it is: `--raise {name}={got} --why '<the argument>'`."
        )
    if over:
        print(f"budget: {len(over)} over")
        return 1
    print(f"budget: ok, {len(budgets)} budget(s), {len(slack)} with slack")
    return 0


# ------------------------------------------------------------------- the tool


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--raise", dest="raises", action="append", metavar="NAME=N",
                    help="raise a budget; requires --why")
    ap.add_argument("--why", help="the argument for the rise, written into the file")
    ap.add_argument("--tighten", action="store_true",
                    help="lower every budget to what the repository currently is")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    try:
        budgets, settings = load(root)
        actual = measure(root, settings)

        if args.raises:
            if not args.why:
                raise Problem(
                    "a rise needs --why. The reason is the whole mechanism: a ceiling "
                    "nobody had to argue for is a ceiling that moves every week."
                )
            if '"' in args.why:
                raise Problem("--why cannot contain a double quote")
            for spec in args.raises:
                name, _, value = spec.partition("=")
                if name not in MEASURES:
                    raise Problem(f"`{name}` is not a measure; try {', '.join(MEASURES)}")
                if not value.isdigit():
                    raise Problem(f"`{spec}` is not NAME=<number>")
                new = int(value)
                old = budgets.get(name, {}).get("limit")
                if old is not None and new < old:
                    raise Problem(
                        f"--raise cannot lower {name} from {old} to {new}; use --tighten, "
                        "which lowers every budget to what is actually there"
                    )
                rewrite(root, name, new, args.why)
                print(f"raised {name} to {new}: {args.why}")
            budgets, settings = load(root)

        if args.tighten:
            for name, budget in budgets.items():
                if name in POLICY:
                    continue
                if actual[name] < budget["limit"]:
                    rewrite(root, name, actual[name], budget["why"])
                    print(f"tightened {name} to {actual[name]}")
            budgets, _ = load(root)

        return report(budgets, actual)
    except Problem as problem:
        print(f"budget: {problem}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
