---
kind: decision
status: decided
date: 2026-12-27
title: "Crate discovery ships as facts with dates, not a list of blessed crates"
tags: [process, ecosystem, bevy]
---

# Crate discovery ships as facts with dates, not a list of blessed crates

**Context:** A project needs conventions for the ecosystem crates it reaches for — audio, physics,
save, input, and the rest. The obvious shape is a curated list: *use `bevy_kira_audio` for audio,
`avian` for physics*. That is what everyone asks for, and it is the wrong artefact.

A Bevy crate has to be republished for every engine release. So the question that decides whether
a crate can be used is not whether it is good; it is whether anyone has touched it since the
engine moved. A list answers the first question and goes silently wrong about the second, at a
rate of roughly four times a year.

The failure is already measurable in recall. `bevy_editor_pls` was the editor everyone used and
its newest release wants Bevy 0.14, eight releases back. `big-brain` was the utility-AI crate and
stopped at 0.15. Both are still a confident first answer from a model, in the same register as
something current, and nothing about either name says otherwise. A curated list written today
would have the same property by spring — except that it would carry this repository's authority,
which makes it worse than no list at all.

**Decision:** `scripts/bevy/crates.py` reports facts with dates on them. `need` reads a committed
index, `search` asks crates.io now, `show` answers for one crate, `audit` checks what a tree
already depends on. Every compatibility verdict is derived from the crate's own published
dependency on `bevy`.

The index at `scripts/bevy/ecosystem.json` is explicitly a starting point and not an endorsement:
what crates.io returned for each need, filtered to crates that resolve against the pinned engine,
ranked by recent downloads, on the day it was refreshed. The queries are committed rather than the
answers hand-picked, so a refresh reproduces the index instead of preserving somebody's opinion.

## Why the dependency, and not downloads or dates

Downloads measure adoption. Repository activity measures the author's week. The published
`bevy = "..."` requirement measures the only thing that cannot be argued with: what cargo will
resolve. If it does not cover the pinned minor, the crate cannot be used today, whatever its
reputation — and pre-1.0 caret requirements pin the minor, so for the engine's entire published
history the minor *is* the boundary.

That fact is free. It lives in the sparse registry index, which exists to be read by tools, is
CDN-cached and unmetered, and carries every version's full dependency list.

## Why two sources

The web API holds search, download counts, descriptions and keywords, and the index holds none of
them. It also rate-limits an anonymous caller hard enough to abort a rebuild part way through,
with no `Retry-After` to obey — which happened three times while this was being written, at one
request per 300ms and again at one per second.

So the split is not stylistic. The index answers per crate and the web API answers once per query:
one search per need instead of two lookups per crate is the difference between a refresh that
completes and one that cannot. A refresh writes after every need and resumes where it stopped, for
the same reason.

## What this does not do

It does not judge quality. A crate that resolves against the pinned engine may be abandoned in
every way that matters, undocumented, or wrong for the job; `crates.py` reports that it *can be
built with*, which is necessary and nowhere near sufficient. Licence compatibility and transitive
weight are not reported either.

The relevance filter reads the crate's own name, description and keywords rather than the full
text crates.io searches, because the readme match returns a grass renderer for `inspector`. That
is a heuristic, and a crate whose author described it badly will be filtered out of a list it
belongs in. `--all` is the escape hatch; `search` against the live registry is always available
when the index disappoints.

Nothing fails a build over a stale dependency. `show` and `audit` exit non-zero so they can be
scripted, and `audit` is the thing to run when bumping Bevy — but making it a gate would mean a
third party's release schedule could break this repository's CI, which is a bad trade for a
warning that is cheap to ask for on purpose.
