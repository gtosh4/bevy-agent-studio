#!/usr/bin/env python3
"""Find the crate the ecosystem actually uses, instead of recalling one.

    scripts/bevy/crates.py need [topic]      what the index holds, by need
    scripts/bevy/crates.py search <query>    ask crates.io, ranked and annotated
    scripts/bevy/crates.py show <name>       one crate: version, Bevy req, pulse
    scripts/bevy/crates.py audit [path]      the manifests here, against pinned Bevy
    scripts/bevy/crates.py refresh           rebuild the index; needs network

Bevy's ecosystem turns over faster than its API. A third-party crate has to be
republished for every engine release, so the question that decides whether a
crate is usable is not whether it is good — it is whether anyone has touched it
since the engine moved. Recall cannot answer that: a model's training data holds
the crate that was standard two years and eight engine releases ago, and names
it with the same confidence either way. `bevy_editor_pls` was the editor
everyone used and its newest release wants Bevy 0.14; `big-brain` was the AI
crate and stopped at 0.15. Both are still the first answer a model gives.

So this instrument reports facts with dates on them rather than a blessed list.
Every verdict below is derived from the crate's own published dependency on
`bevy`, which is the only statement about compatibility that cannot be out of
date: it is what cargo will resolve.

**The index is a starting point, not an endorsement.** It records what crates.io
returned for a need, ranked by recent downloads, on the day it was refreshed.
Downloads measure adoption, not fitness, and nothing here has been reviewed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

# A sibling module: this script is run by path, so its own directory is already
# first on the import path.
from registry import PAUSE, Missing, Problem, api, facts, pinned, verdict

HERE = Path(__file__).resolve().parent
INDEX_PATH = HERE / "ecosystem.json"

# What a game needs, and the query that answers it. The queries are committed
# rather than the answers being hand-picked, so a refresh reproduces the index
# instead of preserving somebody's opinion from a year ago.
# `query` goes to crates.io and `match` decides relevance, and they are separate
# because crates.io requires *every* word of a query to appear: "random rng
# noise" as one query returns almost nothing, while "random" returns plenty to
# filter. One word for recall, several stems for precision.
#
# Stems, not words: `persist` catches "Persistent", which `persistence` does not.
NEEDS: dict[str, dict] = {
    "audio": {"query": "audio", "match": ["audio", "sound", "music"]},
    "physics": {"query": "physics", "match": ["physic", "collision", "rigid"]},
    "input-mapping": {"query": "input", "match": ["input", "action", "bind"]},
    "tweening": {"query": "tween", "match": ["tween", "easing", "interpolat"]},
    "particles": {"query": "particle", "match": ["particle", "vfx", "effect"]},
    "save": {"query": "save", "match": ["save", "load", "persist", "serial"]},
    "inspector": {"query": "inspector", "match": ["inspect", "editor", "debug"]},
    "tilemap": {"query": "tilemap", "match": ["tile", "ldtk", "map"]},
    "pathfinding": {"query": "pathfinding", "match": ["path", "navmesh", "navigat"]},
    "random": {"query": "random", "match": ["random", "rng", "noise"]},
    "dialogue": {"query": "dialogue", "match": ["dialog", "narrative", "yarn"]},
    "networking": {"query": "replication",
                   "match": ["replicat", "network", "multiplayer", "netcode"]},
    "asset-loading": {"query": "asset", "match": ["asset", "loading", "loader", "progress"]},
    "sprite-animation": {"query": "sprite", "match": ["sprite", "aseprite", "animation"]},
    "hex-grid": {"query": "hex", "match": ["hex", "grid"]},
}
# Words that match everything in this corpus and so decide nothing.
NOISE = {"bevy", "game", "gamedev", "plugin", "engine", "ecs", "rust"}
# Bumped whenever a stored entry changes shape, so an index written by an older
# version is ignored rather than read into a crash or, worse, a wrong column.
SCHEMA = 1
# Below this many downloads in ninety days you are a meaningful fraction of the
# crate's users. That is sometimes the right trade and it is never an accident
# to walk into, so the floor is a default rather than a rule: `--min-downloads
# 0` shows everything the filter kept.
MIN_DOWNLOADS = 1000


def relevant(fact: dict, keywords: list[str], stems: list[str]) -> bool:
    """Whether the crate's own words mention what was asked for.

    crates.io full-text search reads the readme, so a query for `inspector`
    returns a grass renderer whose readme mentions inspecting the grass. The
    crate's name, description and keywords are what its author wrote to say
    what it is, and matching against those is the difference between a list
    worth reading and a list that has to be read to be discarded.
    """
    usable = [s for s in stems if s not in NOISE and len(s) >= 3]
    if not usable:
        return True
    haystack = f"{fact['name']} {fact['description']} {' '.join(keywords)}".lower()
    return any(stem in haystack for stem in usable)


def row(fact: dict, want: str) -> str:
    if fact["engine"]:
        state = "ships with the engine"
    else:
        state = verdict(fact["bevy"], want)
    downloads = fact["recent_downloads"]
    # An audit reads the index alone and has no download figures; a column of
    # zeroes would read as "nobody uses this".
    scale = f"{downloads / 1000:.0f}k" if downloads >= 1000 else (str(downloads) if downloads else "-")
    return (f"  {fact['name']:<34} {fact['version']:>9}  bevy {fact['bevy']:<14}"
            f" {fact['updated']}  {scale:>7}/90d  {state}")


# ---------------------------------------------------------------- the commands

def do_search(args: argparse.Namespace) -> int:
    want = args.version or pinned()
    found = api(f"crates?q={urllib.parse.quote(args.query)}&keyword=bevy"
                f"&sort=recent-downloads&per_page={args.limit}")["crates"]
    if not found:
        print(f"nothing on crates.io for `{args.query}` with the bevy keyword")
        return 1
    print(f"crates.io: `{args.query}`, keyword bevy, by recent downloads, against Bevy {want}")
    shown = 0
    for crate in found:
        try:
            fact = facts(crate["name"], crate)
        except Missing as missing:
            print(f"  skipped: {missing}", file=sys.stderr)
            continue
        stems = re.findall(r"[a-z]+", args.query.lower())
        if not args.all and not relevant(fact, fact["keywords"], stems):
            continue
        shown += 1
        print(row(fact, want))
        if fact["description"]:
            print(f"      {fact['description'][:96]}")
    if not shown:
        print("  nothing whose own name, description or keywords mention it; --all to see the rest")
    print("\nRanked by downloads, which measures adoption and not fitness. Nothing here is reviewed.")
    return 0


def do_show(args: argparse.Namespace) -> int:
    want = args.version or pinned()
    fact = facts(args.name)
    print(row(fact, want))
    for key in ("description", "repository"):
        if fact[key]:
            print(f"      {key}: {fact[key]}")
    return 0 if fact["engine"] or verdict(fact["bevy"], want) == "current" else 1


def manifests(root: Path) -> list[Path]:
    return [p for p in sorted(root.glob("**/Cargo.toml"))
            if "target" not in p.parts and ".toolkit" not in p.parts]


def do_audit(args: argparse.Namespace) -> int:
    """Every third-party crate this tree depends on, against the pinned engine.

    A dependency that fell behind does not fail a build the day it happens: it
    fails when the engine is bumped, in a lock file nobody reads, as a solver
    error about a crate nobody remembers adding. Asked on purpose, the same fact
    is a sentence.
    """
    root = Path(args.path).resolve()
    want = args.version or pinned(root)
    wanted: set[str] = set()
    for manifest in manifests(root):
        text = manifest.read_text()
        # Only the dependency tables; a `[features]` entry naming a crate is
        # not a dependency and a `[package]` key is not one either.
        for block in re.findall(r"^\[(?:\w+\.)?(?:dev-|build-)?dependencies\]\n(.*?)(?=^\[|\Z)",
                                text, re.M | re.S):
            for line in block.splitlines():
                found = re.match(r"\s*([A-Za-z0-9_-]+)\s*=", line)
                if found:
                    wanted.add(found.group(1))
    # Path and workspace members are this repository's own crates, and the
    # registry has nothing to say about them.
    local = {m.parent.name for m in manifests(root)} | {"bevy"}
    third = sorted(wanted - local)
    if not third:
        print("no third-party dependencies")
        return 0
    print(f"{len(third)} third-party dependenc(ies) against Bevy {want}")
    stale = 0
    for name in third:
        try:
            # Index only, no web API: an audit runs in a pre-flight or a review
            # and must not be the thing that trips a rate limit. Downloads and
            # descriptions are for choosing a crate, not for checking one.
            fact = facts(name, {"name": name})
        except Problem as problem:
            print(f"  {name:<34} {problem}")
            continue
        # The engine publishes its subcrates in lockstep with its own version,
        # so a `bevy_*` crate already on the pinned number is part of the engine
        # rather than a dependency with an opinion about it.
        fact["engine"] = name.startswith("bevy_") and fact["version"].startswith(f"{want}.")
        print(row(fact, want))
        if not fact["engine"] and verdict(fact["bevy"], want).startswith("behind"):
            stale += 1
    if stale:
        print(f"\n{stale} dependenc(ies) do not build against Bevy {want}.")
    return 1 if stale else 0


def do_need(args: argparse.Namespace) -> int:
    if not INDEX_PATH.exists():
        raise Problem(f"no index at {INDEX_PATH}; run `crates.py refresh`")
    index = json.loads(INDEX_PATH.read_text())
    if index.get("schema") != SCHEMA:
        raise Problem(f"{INDEX_PATH.name} was written by another version; run `crates.py refresh`")
    want = args.version or pinned()
    topics = {args.topic: index["needs"][args.topic]} if args.topic else index["needs"]
    if args.topic and args.topic not in index["needs"]:
        raise Problem(f"no need called `{args.topic}`; have {', '.join(index['needs'])}")
    print(f"index fetched {index['fetched']} against Bevy {index['bevy']}"
          f"; `crates.py search <query>` asks crates.io now")
    for topic, entry in topics.items():
        print(f"\n{topic}  (query: {entry['query']})")
        for fact in entry["crates"]:
            print(row(fact, want))
    print("\nWhat crates.io returned on that date, ranked by downloads. Not endorsements,")
    print("and not a list to pick from without reading the crate.")
    return 0


def do_refresh(args: argparse.Namespace) -> int:
    """Rebuild the index, one need at a time, keeping what is already done.

    The web API rate-limits an anonymous caller hard, and a rebuild is fifteen
    searches. Writing the file after every need means a limit costs the need it
    hit and nothing else, and re-running continues from there instead of
    starting over — which, against a source that throttles, is the difference
    between a command that finishes and one that cannot.
    """
    want = args.version or pinned()
    stored = json.loads(INDEX_PATH.read_text()) if INDEX_PATH.exists() else {}
    existing = stored["needs"] if stored.get("schema") == SCHEMA else {}
    needs = {k: v for k, v in existing.items() if k in NEEDS}
    todo = {k: v for k, v in NEEDS.items() if args.only in (None, k)}
    if args.only and args.only not in NEEDS:
        raise Problem(f"no need called `{args.only}`; have {', '.join(NEEDS)}")
    if not args.all:
        # A need whose query and stems have not changed and which already has
        # crates is left alone, so a resumed run spends its requests on what is
        # missing rather than on what is already there.
        todo = {k: spec for k, spec in todo.items()
                if needs.get(k, {}).get("query") != spec["query"]
                or needs.get(k, {}).get("match") != spec["match"]
                or not needs.get(k, {}).get("crates")}
    if not todo:
        print("index is complete for every need; --all to rebuild it anyway")
        return 0
    for topic, spec in todo.items():
        query = spec["query"]
        print(f"{topic}...", file=sys.stderr, flush=True)
        found = api(f"crates?q={urllib.parse.quote(query)}&keyword=bevy"
                    f"&sort=recent-downloads&per_page=50")["crates"]
        time.sleep(PAUSE)
        crates = []
        for crate in found:
            try:
                fact = facts(crate["name"], crate)
            except Missing as missing:
                print(f"  skipped: {missing}", file=sys.stderr)
                continue
            # The engine's own crates crowd out every search and are already in
            # the tree; a crate that cannot resolve against the pinned engine is
            # the answer to a question nobody asked.
            if fact["engine"] or verdict(fact["bevy"], want) != "current":
                continue
            if not relevant(fact, fact["keywords"], spec["match"]):
                continue
            if fact["recent_downloads"] < args.min_downloads:
                continue
            crates.append({k: v for k, v in fact.items() if k != "keywords"})
            if len(crates) == args.per_need:
                break
        needs[topic] = {"query": query, "match": spec["match"], "crates": crates}
        write_index(want, needs)
    print(f"wrote {INDEX_PATH} ({sum(len(n['crates']) for n in needs.values())} crates, "
          f"{len(needs)}/{len(NEEDS)} needs)")
    return 0


def write_index(want: str, needs: dict) -> None:
    ordered = {topic: needs[topic] for topic in NEEDS if topic in needs}
    INDEX_PATH.write_text(json.dumps(
        {"schema": SCHEMA, "fetched": time.strftime("%Y-%m-%d"), "bevy": want, "needs": ordered},
        indent=2, sort_keys=False) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", help="Bevy minor to judge against; default is the pinned one")
    sub = parser.add_subparsers(dest="command", required=True)

    need = sub.add_parser("need", help="what the committed index holds, by need")
    need.add_argument("topic", nargs="?")
    need.set_defaults(run=do_need)

    search = sub.add_parser("search", help="ask crates.io now, ranked and annotated")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=12)
    search.add_argument("--all", action="store_true",
                        help="keep results whose own words do not mention the query")
    search.set_defaults(run=do_search)

    show = sub.add_parser("show", help="one crate's version, Bevy requirement and pulse")
    show.add_argument("name")
    show.set_defaults(run=do_show)

    audit = sub.add_parser("audit", help="this tree's dependencies against pinned Bevy")
    audit.add_argument("path", nargs="?", default=".")
    audit.set_defaults(run=do_audit)

    refresh = sub.add_parser("refresh", help="rebuild the index from crates.io")
    refresh.add_argument("--per-need", type=int, default=5)
    refresh.add_argument("--min-downloads", type=int, default=MIN_DOWNLOADS)
    refresh.add_argument("--only", help="rebuild one need")
    refresh.add_argument("--all", action="store_true",
                         help="rebuild needs that are already complete")
    refresh.set_defaults(run=do_refresh)

    args = parser.parse_args()
    try:
        return args.run(args)
    except Problem as problem:
        print(f"crates: {problem}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
