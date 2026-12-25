#!/usr/bin/env python3
"""Establish a current Bevy fact instead of recalling a stale one.

    scripts/bevy/facts.py find <symbol>        where it is defined, in the pinned version
    scripts/bevy/facts.py examples <query>     which shipped example demonstrates it
    scripts/bevy/facts.py check [paths...]     reject identifiers Bevy has renamed away
    scripts/bevy/facts.py renames [--refresh]  show (or rebuild) the rename map
    scripts/bevy/facts.py install-hook         wire `check` into .git/hooks/pre-commit

Bevy breaks APIs roughly every three months, and the resource that dominated its
training data is frozen around 0.14 and marked unmaintained upstream. A model
therefore recalls Bevy confidently and wrongly. The compiler catches that
eventually, but it is slow and, on a rename, says nothing about the replacement.

`check` closes that gap: it reads a map built from Bevy's own migration guides
and fails with the new name in the message, so the fix needs no search. `find`
and `examples` are the other half — the procedure for answering an API question
from the vendored sources, which are already on disk and cost milliseconds.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAP_PATH = HERE / "renames.json"
GUIDE_URL = ("https://raw.githubusercontent.com/bevyengine/bevy-website/main/"
             "content/learn/migration-guides/{pair}.md")
# Older releases publish one file per pull request under a per-release
# directory and the compiled page only embeds a shortcode, so both shapes have
# to be read or everything before 0.17 silently yields nothing.
TREE_URL = ("https://api.github.com/repos/bevyengine/bevy-website/git/trees/"
            "main?recursive=1")
RAW_URL = "https://raw.githubusercontent.com/bevyengine/bevy-website/main/{path}"
SHORTCODE = re.compile(r"\{\{\s*migration_guides\(")
# 0.14 is the floor on purpose: bevy_cheatbook, which dominated Bevy's presence
# in training data, is frozen there and marked unmaintained, so renames from
# that release onward are exactly the ones a model gets wrong.
GUIDE_PAIRS = ["0.14-to-0.15", "0.15-to-0.16", "0.16-to-0.17",
               "0.17-to-0.18", "0.18-to-0.19", "0.19-to-0.20"]

CODE = r"`([^`\n]+)`"
# Bevy's guides are prose, not a mandated format, so these are the phrasings
# that actually recur. Precision beats recall: a false positive blocks a commit,
# while a miss only costs the compile error we had anyway.
PATTERNS = [
    re.compile(CODE + r"\s+(?:has been|have been|was|were|is|are)?\s*renamed\s+to\s+" + CODE),
    re.compile(CODE + r"\s+is\s+now\s+(?:called|named)\s+" + CODE),
    re.compile(CODE + r"\s+is\s+now\s+" + CODE),
    re.compile(CODE + r"\s*->\s*" + CODE),
    # Bulk renames are published as a two-column old/new table, and they are
    # the largest single source of pairs: one table carried thirteen.
    re.compile(r"^\|\s*" + CODE + r"\s*\|\s*" + CODE + r"\s*\|"),
]
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*$")
# Renames are often announced for several names at once — "`A`, `B` and `C` are
# now known as `X`, `Y` and `Z`" — which is how the Event-to-Message rename, the
# single most consequential one for recall, is written.
PARALLEL = re.compile(
    r"(?P<old>(?:`[^`\n]+`[,\s]+(?:and\s+)?){1,}`[^`\n]+`)"
    r"\s*,?\s+(?:are|is)\s+now\s+known\s+as\s+"
    r"(?P<new>(?:`[^`\n]+`[,\s]+(?:and\s+)?){1,}`[^`\n]+`)")
SPAN = re.compile(CODE)
# `Events<E>` and `foo()` name the same items as `Events` and `foo`; the
# decoration is syntax, not part of the identifier being renamed.
DECORATION = re.compile(r"<[^<>]*>|\(\)")
# A Rust file's own comments and strings are not code we are judging, and a
# migration note quoting the old name must not trip the hook.
LINE_COMMENT = re.compile(r"//.*$")


class Problem(Exception):
    """A condition the user has to resolve; reported without a traceback."""


# ---------------------------------------------------------------- vendored src

def registry_root() -> Path:
    cargo = Path(os.environ.get("CARGO_HOME", Path.home() / ".cargo"))
    src = cargo / "registry" / "src"
    if not src.is_dir():
        raise Problem(f"no cargo registry at {src}; run a build first")
    return src


def pinned_version(start: Path) -> str:
    """The Bevy version this tree builds against, read from a manifest.

    Asking cargo would be authoritative but costs a subprocess and a lock; the
    dependency line is unambiguous enough, and a wrong guess surfaces at once as
    a missing crate directory rather than as silently stale answers.
    """
    for base in [start, *start.parents]:
        for manifest in sorted(base.glob("**/Cargo.toml"))[:40]:
            if "target" in manifest.parts:
                continue
            m = re.search(r'^\s*bevy\s*=\s*.*?"[\^~]?(\d+\.\d+(?:\.\d+)?)',
                          manifest.read_text(), re.M)
            if m:
                return m.group(1)
    raise Problem("no `bevy = \"x.y\"` dependency found; pass --version")


def resolve_version(req: str) -> str:
    """The vendored version a dependency requirement actually resolves to.

    A manifest says `bevy = "0.20"` while the registry holds `bevy-0.20.1`,
    because that is what cargo picked. Treating the requirement as a prefix and
    taking the highest match reproduces that choice without asking cargo, which
    would cost a subprocess and a lock on every lookup.
    """
    found: set[str] = set()
    for index in registry_root().iterdir():
        for p in index.glob("bevy-*"):
            v = p.name[len("bevy-"):]
            if p.is_dir() and (v == req or v.startswith(req + ".")):
                found.add(v)
    if not found:
        raise Problem(
            f"no vendored bevy matching {req} under {registry_root()}; "
            f"`cargo fetch` first, or pass --version with one that is present"
        )
    return max(found, key=lambda v: [int(x) for x in re.findall(r"\d+", v)])


def crate_dirs(version: str) -> list[Path]:
    """Every vendored bevy crate at exactly this version."""
    out: list[Path] = []
    for index in registry_root().iterdir():
        out += [p for p in index.glob(f"bevy*-{version}") if p.is_dir()]
    if not out:
        raise Problem(f"no vendored bevy {version} crates under {registry_root()}")
    return sorted(out)


def have_rg() -> bool:
    return subprocess.run(["which", "rg"], capture_output=True).returncode == 0


def search_sources(pattern: str, dirs: list[Path], limit: int) -> list[str]:
    cmd = (["rg", "--no-heading", "--line-number", "--color=never", "-e", pattern]
           if have_rg() else ["grep", "-rnE", pattern])
    hits: list[str] = []
    for d in dirs:
        src = d / "src"
        if not src.is_dir():
            continue
        proc = subprocess.run([*cmd, str(src)], capture_output=True, text=True)
        for line in proc.stdout.splitlines():
            hits.append(line)
            if len(hits) >= limit:
                return hits
    return hits


def cmd_find(args: argparse.Namespace) -> int:
    version = resolve_version(args.version or pinned_version(Path.cwd()))
    dirs = crate_dirs(version)
    sym = args.symbol
    # Definitions first: that is the question being asked. Bare mentions follow
    # only when nothing defines the name, which is itself the answer when a
    # symbol was removed.
    defs = search_sources(
        rf"^\s*(pub(\([^)]*\))?\s+)?(struct|enum|trait|fn|type|const|macro_rules!)\s+{re.escape(sym)}\b",
        dirs, args.limit)
    print(f"bevy {version}: {len(dirs)} crates vendored")
    if defs:
        print(f"definition of `{sym}`:")
        for line in defs:
            print(f"  {line}")
        return 0
    uses = search_sources(rf"\b{re.escape(sym)}\b", dirs, args.limit)
    if not uses:
        print(f"`{sym}` does not appear in bevy {version} sources at all.")
        known = load_map().get("renames", {}).get(sym)
        if known:
            print(f"  it was renamed to `{known['to']}` in {known['version']}")
        return 1
    print(f"no definition of `{sym}`; it is only referenced:")
    for line in uses:
        print(f"  {line}")
    return 0


def cmd_examples(args: argparse.Namespace) -> int:
    """Search the generated example index that ships inside the bevy crate."""
    version = resolve_version(args.version or pinned_version(Path.cwd()))
    readme = next((d / "examples" / "README.md" for d in crate_dirs(version)
                   if (d / "examples" / "README.md").is_file()), None)
    if readme is None:
        raise Problem(f"no examples/README.md in the vendored bevy {version}")
    needle = args.query.lower()
    rows = [l for l in readme.read_text().splitlines()
            if l.startswith("[") and needle in l.lower()]
    if not rows:
        print(f"no example matches {args.query!r} in bevy {version}")
        return 1
    print(f"bevy {version} examples matching {args.query!r}:")
    for row in rows[:args.limit]:
        print(f"  {row}")
    print(f"\nsource: {readme}")
    return 0


# ------------------------------------------------------------------- rename map

def pairs_in(line: str) -> list[tuple[str, str]]:
    """Every (old, new) pair a single guide line announces."""
    out: list[tuple[str, str]] = []
    for m in PARALLEL.finditer(line):
        olds = SPAN.findall(m.group("old"))
        news = SPAN.findall(m.group("new"))
        if len(olds) == len(news):
            out += list(zip(olds, news))
    if out:
        return out
    for pat in PATTERNS:
        out += pat.findall(line)
    return out


def extract(text: str, version: str) -> dict[str, dict]:
    """Pull rename pairs out of one migration guide.

    The guides say "is now" about far more than renames — behaviour, defaults,
    optionality — so a pair is kept only when both sides are identifier-like and
    the name actually changes. Everything else is prose we cannot act on.
    """
    found: dict[str, dict] = {}
    for line in text.splitlines():
        for old, new in pairs_in(line):
            old = DECORATION.sub("", old.strip())
            new = DECORATION.sub("", new.strip())
            if not (IDENT.match(old) and IDENT.match(new)):
                continue
            if old == new:
                continue
            # A type renamed to a method, or the reverse, is a sentence we have
            # misread: `BorderRect` "is now" `all` describes a field being
            # replaced, and banning the still-existing type would reject
            # correct code.
            if ("::" not in old and "::" not in new
                    and old[:1].isupper() != new[:1].isupper()):
                continue
            tail_old, tail_new = old.split("::")[-1], new.split("::")[-1]
            kind = "rename" if tail_old != tail_new else "move"
            # A move leaves the name valid, so only the full old path is worth
            # banning; a bare tail would reject correct code.
            banned = old if kind == "move" or "::" in old else tail_old
            found.setdefault(banned, {
                "to": new, "version": version, "kind": kind,
                "evidence": line.strip()[:200],
            })
    return found


def get(url: str) -> str:
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            return resp.read().decode()
    except Exception as exc:
        raise Problem(f"fetching {url} failed: {exc}")


def fetch(pair: str, tree: list[str]) -> str:
    """The guide text for one release pair, whichever shape it is published in."""
    page = get(GUIDE_URL.format(pair=pair))
    if not SHORTCODE.search(page):
        return page
    version = pair.split("-to-")[1]
    prefix = f"release-content/{version}/migration-guides/"
    parts = [page]
    for path in (p for p in tree if p.startswith(prefix) and p.endswith(".md")):
        # Guide filenames are derived from pull-request titles, so some carry
        # non-ASCII characters that a raw URL cannot hold unencoded.
        parts.append(get(RAW_URL.format(path=urllib.parse.quote(path))))
    if len(parts) == 1:
        raise Problem(f"{pair} embeds a shortcode but {prefix} holds no guides")
    return "\n\n".join(parts)


def verify_absent(renames: dict[str, dict], version: str) -> int:
    """Mark each entry by whether the old name is really gone from the sources.

    Prose is read by a regex, so some pairs are misread. The pinned sources
    settle it: a name that still has a definition there is not stale, whatever
    a guide sentence looked like, and the hook must never reject it. One search
    over every crate answers the whole map.
    """
    tails = sorted({old.split("::")[-1] for old in renames})
    alts = "|".join(re.escape(t) for t in tails)
    pattern = (rf"^\s*(pub(\([^)]*\))?\s+)?(struct|enum|trait|fn|type|const|static|mod|union)"
               rf"\s+({alts})\b")
    present: set[str] = set()
    defined = re.compile(pattern)
    for line in search_sources(pattern, crate_dirs(version), limit=200_000):
        m = defined.search(line.split(":", 2)[-1])
        if m:
            present.add(m.group(4))
    for old, info in renames.items():
        info["still_defined"] = old.split("::")[-1] in present
    return sum(1 for i in renames.values() if not i["still_defined"])


def build_map(version: str) -> dict:
    # One tree listing serves every per-release directory, so the fan-out of
    # per-pull-request files costs one extra request rather than one per release.
    tree = [e["path"] for e in json.loads(get(TREE_URL)).get("tree", [])]
    renames: dict[str, dict] = {}
    for pair in GUIDE_PAIRS:
        guide = extract(fetch(pair, tree), pair.split("-to-")[1])
        # Later releases win: a symbol renamed twice should point at the name
        # that exists now, not at an intermediate one that is also gone.
        renames.update(guide)
        print(f"  {pair}: {len(guide)} rename(s)", file=sys.stderr)
    gone = verify_absent(renames, version)
    print(f"  verified against bevy {version}: {gone} of {len(renames)} really gone",
          file=sys.stderr)
    return {
        "source": "bevyengine/bevy-website content/learn/migration-guides",
        "pairs": GUIDE_PAIRS,
        "verified_against": version,
        "renames": dict(sorted(renames.items())),
    }


def load_map() -> dict:
    if not MAP_PATH.is_file():
        raise Problem(f"{MAP_PATH} missing; run `facts.py renames --refresh`")
    return json.loads(MAP_PATH.read_text())


def cmd_renames(args: argparse.Namespace) -> int:
    if args.refresh:
        doc = build_map(resolve_version(args.version or pinned_version(Path.cwd())))
        MAP_PATH.write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n")
        print(f"renames: wrote {MAP_PATH} ({len(doc['renames'])} entries)")
        return 0
    doc = load_map()
    items = doc["renames"].items()
    if args.query:
        q = args.query.lower()
        items = [(k, v) for k, v in items if q in k.lower() or q in v["to"].lower()]
    for old, info in items:
        mark = "" if blocking(old, info) else "  [advisory]"
        print(f"{old} -> {info['to']}  ({info['version']}, {info['kind']}){mark}")
    print(f"\n{len(list(items))} of {len(doc['renames'])} entries", file=sys.stderr)
    return 0


# ----------------------------------------------------------------------- check

def blocking(old: str, info: dict) -> bool:
    """Whether a hit should fail a commit rather than merely be reported.

    Two independent conditions, both required. The name must be gone from the
    pinned sources, which is ground truth rather than a reading of prose. And
    it must be distinctive: a bare lowercase method name like `paused` collides
    with ordinary code, so banning it would reject correct programs, while a
    qualified path or a CamelCase type name is safe to act on.
    """
    if info.get("still_defined", False):
        return False
    if "::" in old:
        return True
    return bool(re.match(r"^[A-Z][A-Za-z0-9_]{3,}$", old))


def scan(path: Path, renames: dict) -> list[tuple[int, str, dict]]:
    hits: list[tuple[int, str, dict]] = []
    try:
        text = path.read_text()
    except (UnicodeDecodeError, OSError):
        return hits
    for n, raw in enumerate(text.splitlines(), 1):
        line = LINE_COMMENT.sub("", raw)
        for old, info in renames.items():
            if not blocking(old, info):
                continue
            pattern = re.escape(old) if "::" in old else rf"\b{re.escape(old)}\b"
            if re.search(pattern, line):
                hits.append((n, old, info))
    return hits


def rust_files(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            out += [f for f in path.rglob("*.rs") if "target" not in f.parts]
        elif path.suffix == ".rs":
            out.append(path)
    return out


def staged_rust() -> list[Path]:
    proc = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
                          capture_output=True, text=True)
    return [Path(l) for l in proc.stdout.split() if l.endswith(".rs") and Path(l).is_file()]


def cmd_check(args: argparse.Namespace) -> int:
    renames = load_map()["renames"]
    files = staged_rust() if args.staged else rust_files(args.paths or ["."])
    failures = 0
    for f in files:
        for n, old, info in scan(f, renames):
            print(f"{f}:{n}: `{old}` was {info['kind']}d to `{info['to']}` in Bevy "
                  f"{info['version']}", file=sys.stderr)
            failures += 1
    if failures:
        print(f"\nbevy-facts: {failures} stale identifier(s) in {len(files)} file(s). "
              f"`scripts/bevy/facts.py renames <name>` for context.", file=sys.stderr)
        return 1
    print(f"bevy-facts: {len(files)} file(s) clean")
    return 0


HOOK = """#!/usr/bin/env bash
# Installed by scripts/bevy/facts.py. Rejects identifiers Bevy renamed away,
# naming the replacement, so a stale recall costs seconds instead of a build.
# The path is repo-relative because a hook runs from the repository root, and
# an absolute one would break the moment the checkout moves.
set -e
{chain}./{script} check --staged
"""
CHAINED = "pre-commit.chained"


def hook_text(root: Path, chained: bool, script: str | None) -> str:
    # A caller that reaches this file through a symlink knows the path the hook
    # should use; resolving ours would escape the repository and strand it.
    rel = script or os.path.relpath(Path(__file__).resolve(), root)
    if rel.startswith(".."):
        raise Problem(f"{rel} is outside {root}; the hook would not be portable")
    chain = f'"$(dirname "$0")/{CHAINED}" "$@"\n' if chained else ""
    return HOOK.format(chain=chain, script=rel)


def install_hook(root: Path, script: str | None = None) -> tuple[Path, str]:
    """Install the pre-commit hook, preserving one that is already there.

    `git init` copies whatever is in the user's hook template directory, so an
    unrelated hook is the normal case rather than the exception. Refusing then
    means the check is never installed anywhere; replacing silently would
    discard the user's own check. Chaining keeps both, and the moved file is
    named so it is obvious what happened.
    """
    hooks = root / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    hook = hooks / "pre-commit"
    existing = hook.read_text() if hook.is_file() else ""

    if "facts.py" in existing:
        # Ours already, possibly chaining something. Rewrite in place so a
        # moved checkout gets a corrected relative path.
        hook.write_text(hook_text(root, (hooks / CHAINED).is_file(), script))
        hook.chmod(0o755)
        return hook, "updated"

    if existing.strip():
        if (hooks / CHAINED).is_file():
            raise Problem(f"{hooks / CHAINED} already exists; merge the hooks by hand")
        hook.rename(hooks / CHAINED)
        (hooks / CHAINED).chmod(0o755)
        hook.write_text(hook_text(root, True, script))
        hook.chmod(0o755)
        return hook, f"installed, chaining the previous hook as {CHAINED}"

    hook.write_text(hook_text(root, False, script))
    hook.chmod(0o755)
    return hook, "installed"


def cmd_install_hook(args: argparse.Namespace) -> int:
    root = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                          capture_output=True, text=True)
    if root.returncode != 0:
        raise Problem("not a git repository")
    hook, how = install_hook(Path(root.stdout.strip()))
    print(f"install-hook: {hook} {how}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("find", help="where a symbol is defined in the pinned version")
    f.add_argument("symbol")
    f.add_argument("--version")
    f.add_argument("--limit", type=int, default=20)
    f.set_defaults(fn=cmd_find)

    e = sub.add_parser("examples", help="which shipped example demonstrates something")
    e.add_argument("query")
    e.add_argument("--version")
    e.add_argument("--limit", type=int, default=20)
    e.set_defaults(fn=cmd_examples)

    c = sub.add_parser("check", help="reject identifiers Bevy has renamed away")
    c.add_argument("paths", nargs="*")
    c.add_argument("--staged", action="store_true", help="only files staged for commit")
    c.set_defaults(fn=cmd_check)

    r = sub.add_parser("renames", help="show or rebuild the rename map")
    r.add_argument("query", nargs="?")
    r.add_argument("--refresh", action="store_true", help="refetch the migration guides")
    r.add_argument("--version", help="bevy version to verify the map against")
    r.set_defaults(fn=cmd_renames)

    h = sub.add_parser("install-hook", help="wire `check` into .git/hooks/pre-commit")
    h.set_defaults(fn=cmd_install_hook)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as exc:
        print(f"bevy-facts: {exc}", file=sys.stderr)
        sys.exit(2)
