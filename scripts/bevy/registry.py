#!/usr/bin/env python3
"""Where a crate fact comes from: the registry index, and the web API.

Two sources, because they answer different questions and cost differently.

The **sparse registry index** at `index.crates.io` exists to be read by tools.
It is CDN-cached, unmetered, and carries every version of every crate with its
full dependency list — which is where the only durable statement about Bevy
compatibility lives, since it is literally what cargo will resolve.

The **web API** at `crates.io/api` holds what the index does not: search,
download counts, descriptions and keywords. Its edge rate-limits an anonymous
caller hard enough to abort a rebuild part way through, with no `Retry-After`
to obey, so it is used once per query and never once per crate.

Nothing here prints. Judging and presentation live in `crates.py`.
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = "https://crates.io/api/v1"
INDEX = "https://index.crates.io"
# crates.io asks for a descriptive agent. One request a second is its documented
# anonymous rate, and a refresh is one search per need.
AGENT = "bevy-agent-studio crate-facts (github.com/gtosh4/bevy-agent-studio)"
PAUSE = 1.0
BACKOFF = (5, 15, 45)
# The crates the engine publishes. A search for "audio" returns `bevy_audio`
# ahead of everything else, and reporting it as a dependency to consider is
# wrong in a way that wastes time: it is already in the tree.
ENGINE_REPO = "github.com/bevyengine/bevy"


class Problem(Exception):
    """A condition the user has to resolve; reported without a traceback."""


class Missing(Problem):
    """One crate the registry does not serve.

    Its own class because a refresh walks a search result that is a snapshot: a
    crate can be yanked or renamed between the search and the lookup, and
    losing a whole index rebuild to one of them would be absurd.
    """


# -------------------------------------------------------------------- the wire

def api(path: str) -> dict:
    url = f"{API}/{path}"
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    for wait in (*BACKOFF, None):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise Missing(f"crates.io has no `{path}`") from error
            # 429 is the one failure that is certain to pass on its own, and it
            # arrives part way through a rebuild of a hundred-odd requests.
            if error.code == 429 and wait is not None:
                print(f"  rate-limited; waiting {wait}s", file=sys.stderr, flush=True)
                time.sleep(wait)
                continue
            raise Problem(f"crates.io said {error.code} for {url}") from error
        except OSError as error:
            raise Problem(f"cannot reach crates.io: {error}") from error
    raise Problem("crates.io kept rate-limiting; try again later")


def index_path(name: str) -> str:
    """Where the sparse index files a crate, by the registry's own rule."""
    lowered = name.lower()
    if len(lowered) <= 2:
        return f"{len(lowered)}/{lowered}"
    if len(lowered) == 3:
        return f"3/{lowered[0]}/{lowered}"
    return f"{lowered[:2]}/{lowered[2:4]}/{lowered}"


def releases(name: str) -> list[dict]:
    """Every published version of a crate, oldest first, yanked ones dropped."""
    url = f"{INDEX}/{index_path(name)}"
    request = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            lines = response.read().decode("utf-8").splitlines()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise Missing(f"the registry index has no `{name}`") from error
        raise Problem(f"the registry index said {error.code} for {url}") from error
    except OSError as error:
        raise Problem(f"cannot reach the registry index: {error}") from error
    return [v for v in (json.loads(line) for line in lines if line.strip()) if not v["yanked"]]


def bevy_requirement(release: dict) -> str:
    """What this release asks cargo for, as `bevy = "..."`.

    The direct dependency is the answer when there is one, and only a `normal`
    one counts: nearly every crate here also lists `bevy` as a dev-dependency
    for its examples, and that says nothing about what a dependant resolves.

    Crates that depend on the subcrates instead — ordinary for anything that
    does not want the whole engine, `bevy_kira_audio` among them — are reported
    from whichever subcrate they do use; those share the engine's version
    number. Anything else is `-`, an honest "this crate does not say".
    """
    normal = [d for d in release["deps"] if d["kind"] == "normal"]
    for wanted in ("bevy", "bevy_ecs", "bevy_app", "bevy_asset", "bevy_render"):
        reqs = sorted({d["req"] for d in normal if d["name"] == wanted})
        if reqs:
            return ",".join(reqs)
    return "-"


def facts(name: str, meta: dict | None = None) -> dict:
    """Everything decided about one crate, in one place.

    `meta` is the crate object a search already returned. Passing it is what
    keeps a refresh to one web-API request per need instead of one per crate;
    without it this costs a request, which is fine for a single lookup.
    """
    if meta is None:
        meta = api(f"crates/{name}")["crate"]
    published = releases(meta["name"])
    if not published:
        raise Missing(f"`{meta['name']}` has no unyanked release")
    # The highest stable release is what cargo picks, and the index is ordered
    # by publication rather than by version, so the pick is made here.
    # Build metadata is separated by `+` and may itself contain a hyphen —
    # `toml 1.2.3+spec-1.1.0` is the case that caught this — so it comes off
    # before asking whether the rest is a pre-release.
    def core(version: str) -> str:
        return version.split("+", 1)[0]

    stable = [v for v in published if "-" not in core(v["vers"])] or published
    latest = max(stable, key=lambda v: [int(p) for p in re.findall(r"\d+", core(v["vers"]))])
    repository = meta.get("repository") or ""
    return {
        "name": meta["name"],
        "version": latest["vers"],
        "bevy": bevy_requirement(latest),
        # The registry index carries no dates, so this is the crate's last
        # activity of any kind rather than the date of the release above.
        "updated": (meta.get("updated_at") or "")[:10],
        "recent_downloads": meta.get("recent_downloads") or 0,
        "repository": repository,
        "engine": ENGINE_REPO in repository,
        "description": (meta.get("description") or "").strip(),
        # Not stored in the index: keywords decide relevance at fetch time and
        # would otherwise be a column nobody reads.
        "keywords": meta.get("keywords") or [],
    }


def pinned(root: Path | None = None) -> str:
    """The Bevy minor a tree builds against, read from its manifests.

    `root` is the tree being asked about, which for an audit is the game rather
    than the toolkit: a game is free to pin a different engine, and judging its
    dependencies against the toolkit's pin would be confidently wrong. The
    toolkit is the fallback, for the commands that are not about a tree.
    """
    for base in ([root] if root else []) + [HERE.parents[1]]:
        for manifest in sorted(base.glob("**/Cargo.toml"))[:60]:
            if "target" in manifest.parts:
                continue
            found = re.search(r'^\s*bevy\s*=.*?"[\^~]?(\d+\.\d+)', manifest.read_text(), re.M)
            if found:
                return found.group(1)
    raise Problem('no `bevy = "x.y"` in any manifest here')


def verdict(requirement: str, want: str) -> str:
    """Whether a release can be resolved alongside the pinned engine.

    Pre-1.0 caret requirements pin the minor — `^0.20` is `>=0.20, <0.21` — so
    for the engine's whole published history the minor *is* the compatibility
    boundary. Everything is reported with the raw requirement beside it, so a
    requirement this does not model can still be judged by eye rather than
    silently mis-ruled.
    """
    if requirement == "-":
        return "no bevy dep"
    minors = {".".join(m.split(".")[:2]) for m in re.findall(r"\d+\.\d+(?:\.\d+)?", requirement)}
    if want in minors:
        return "current"
    behind = sorted(minors)
    return f"behind: wants {', '.join(behind)}"
