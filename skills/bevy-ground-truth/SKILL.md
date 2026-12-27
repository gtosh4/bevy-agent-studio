---
name: bevy-ground-truth
description: Establish a current Bevy fact instead of recalling one — API names and ecosystem crates alike. Use before writing or reviewing any Bevy code, when a name does not compile, when choosing between two APIs that both seem plausible, when a migration or version bump is involved, whenever about to state what a Bevy type or method is called, and before naming or adding any third-party crate. Covers facts.py (find, examples, check, renames) and crates.py (need, search, show, audit).
---

# Bevy ground truth

Recalled Bevy is usually wrong. The engine makes breaking changes roughly every three months,
and `bevy_cheatbook` — which dominated Bevy's presence in training data — is frozen around 0.14
and carries an upstream notice that it is no longer maintained. The result is stale API knowledge
held in a confident, idiomatic register, which is the hardest kind to notice.

`scripts/bevy/facts.py` answers API questions from the sources on disk. Every command below runs
in well under a second, so there is no budget argument for guessing instead.

## Never state a Bevy name without checking it

A name that is wrong costs a compile cycle at best and a wrong design at worst. Before writing a
type or method name that has not been read in this session, confirm it:

```bash
scripts/bevy/facts.py find MessageWriter      # → bevy_ecs-0.20.1/src/message/message_writer.rs:62
scripts/bevy/facts.py find EventWriter        # → absent, and names the replacement
```

`find` searches definitions first, because that is the question being asked. When a symbol has no
definition it reports whether the name appears at all, and consults the rename map — so "does not
exist" arrives together with what to use instead. Exit status is 1 when the symbol is absent,
which makes it usable in a script.

## Prefer the language server where it applies

`lsp` and this instrument overlap on one question — where is a symbol defined — and `lsp` wins it
whenever it can answer. It follows re-exports, resolves generics, gives the resolved type at a
position, and renames across files without missing a callsite. Use it for any symbol that appears
in the project's own code.

It cannot answer the other three, and the difference is not a matter of preference:

| Question | Why `lsp` cannot | Instrument |
|---|---|---|
| Does `EventWriter` exist in Bevy at all? | A missing symbol yields an empty result, and an empty result is indistinguishable from a server that is still indexing | `facts.py find` reports absence explicitly, with exit status 1 |
| What replaced it? | A language server knows the present version only; a rename across releases is not in its index | `facts.py renames` |
| Stop a stale name before it is committed | No hook surface, and a rejection must name the replacement | `facts.py check` |
| How is this done idiomatically here? | Definitions are not usage | `facts.py examples` |

There is also a cost difference that decides the common case. `facts.py` answers in well under a
second against files already on disk, with no server, no build and no index. A language server
facing a Bevy workspace must index the engine and its dependency tree first.

That was measured here rather than assumed. On a warm checkout, `lsp hover` on a Bevy type
returned **"No hover information"** for the first minute while rust-analyzer ran `cargo check`
across the dependency tree, then answered in 0.19 s with the full doc comment. The failure during
that minute is the one that matters: an empty result is what a missing symbol also looks like, so
the question "does this exist" cannot be asked of a server until it is ready, and nothing in the
answer says which case you are in.

## The three sources, in order of cost

| Source | Command | Answers |
|---|---|---|
| Vendored crate sources for the pinned version | `facts.py find <symbol>` | does this exist, what is its signature, where does it live |
| The example index generated into the `bevy` crate | `facts.py examples <query>` | how is this done idiomatically, in code that compiles against this version |
| The compiler | `cargo check` | everything else, and the final word |

The vendored sources are the pinned version's own code, so they cannot be stale. They live under
the cargo registry and are resolved automatically: the instrument reads the `bevy` dependency from
the nearest manifest and resolves it the way cargo did, so `bevy = "0.20"` finds the 0.20.1 tree
that is actually built against.

Examples are worth more than their reputation here. They are maintained in-tree, so every one
compiles against the pinned version, and the index is a generated table of one-line descriptions —
`facts.py examples animation` is a faster route to correct code than reconstructing an API from
memory.

## Renames are rejected before they reach the compiler

A rename is the failure mode a compiler handles worst: it reports an unknown name and says nothing
about the new one. `check` closes that gap from a map built out of Bevy's own migration guides.

```bash
scripts/bevy/facts.py check src          # → `EventWriter` was renamed to `MessageWriter` in Bevy 0.17
scripts/bevy/facts.py install-hook       # run it on every commit, on staged files only
```

Two rules keep the hook from rejecting correct code, and both matter because a false positive
blocks a commit and teaches the author to bypass the hook.

- **A name is only banned once the pinned sources are checked.** The map is built by reading
  prose, so some pairs are misread; any name that still has a definition in the pinned version is
  marked `still_defined` and demoted to advisory, whatever the guide sentence looked like.
- **Bare lowercase names are advisory.** `paused` renamed to `is_paused` is real, but `paused` also
  appears in code that has nothing to do with Bevy. Qualified paths and CamelCase type names are
  distinctive enough to block on; a bare method name is reported by `renames` and left alone.

Comments are stripped before scanning, so a migration note or changelog line quoting an old name
does not fail a commit.

## Reading the map

```bash
scripts/bevy/facts.py renames Justify     # one entry, with the version it landed in
scripts/bevy/facts.py renames --refresh   # rebuild from the guides; needs network
```

Each entry carries the replacement, the release it landed in, whether it was a rename or a move,
and the guide sentence it came from, so a surprising entry can be judged rather than trusted. A
`[advisory]` marker means the entry is reported but never blocks.

Rebuilding is a deliberate act, not a routine one: it reaches the network, and the committed map
is what makes the hook work offline and identically for everyone. Refresh it when the pinned Bevy
version changes.

## Never name a third-party crate without checking it either

The same failure, one level up. A Bevy crate has to be republished for every
engine release, so the question that decides whether a crate is usable is not
whether it is good — it is whether anyone has touched it since the engine moved.
Recall cannot answer that, and gets it wrong in a specific direction: training
data holds whatever was standard two years and eight releases ago, and names it
in the same confident register as something current.

```bash
scripts/bevy/crates.py need audio       # the committed index, by need
scripts/bevy/crates.py search inspector # ask crates.io now
scripts/bevy/crates.py show avian2d     # one crate; exit 1 if it cannot resolve
scripts/bevy/crates.py audit .          # what this tree already depends on
```

Measured against the pinned engine, right now:

| Crate | Latest | Wants |
|---|---|---|
| `bevy_editor_pls` — the editor everyone used | 0.10.0, Oct 2024 | Bevy **0.14** |
| `big-brain` — the AI crate everyone used | 0.22.0, Nov 2024 | Bevy **0.15** |

Both are still a confident first answer, and both are eight and seven engine
releases behind. Neither fact is visible from the crate's name or reputation.

**Every verdict comes from the crate's own published dependency on `bevy`**,
read out of the sparse registry index. That is the one statement about
compatibility that cannot be out of date, because it is what cargo resolves.
`show` and `audit` exit non-zero when a crate cannot resolve against the pinned
engine, so either is usable in a script or a review.

### The index is a starting point, not a blessing

`need` prints what crates.io returned for each need on the day it was
refreshed, filtered to crates that resolve against the pinned Bevy and ranked
by recent downloads. There is no approved list, and there will not be one: a
blessed list is a claim that goes stale silently, which is the failure this
whole skill exists to prevent.

So the ranking is adoption, not fitness. Nothing in it has been reviewed, by
anyone, for anything. Read the crate before depending on it — and note that the
default floor of a thousand downloads a quarter is there because below it you
are a meaningful fraction of the crate's users, which is sometimes the right
trade and is never a thing to walk into by accident.

A need that is missing is a query that has not been added; `search` takes any
query and answers from the live registry, so the index never limits what can be
asked. Queries are one word on purpose: crates.io requires *every* word of a
query to match, so `random rng noise` returns almost nothing while `random`
returns plenty to filter.

### Adding a dependency is a budgeted act

`budgets.toml` caps `dependencies`, and raising it needs `--why`. That gate asks
whether the dependency is worth it; this instrument answers the different
question of whether it will still be there next release. Both get asked:

1. `crates.py search <need>` — what exists, and what still resolves.
2. Read the crate. Downloads are not a review.
3. `just budget --raise dependencies=<n> --why "<the argument>"` if it is over.

`audit` is the one to run when bumping Bevy. A dependency that fell behind does
not fail the day it happens; it fails at the bump, as a solver error about a
crate nobody remembers adding.

## What this does not cover

Not a Bevy tutorial, and deliberately so: engine prose written into a skill is stale within one
release cycle, which is the exact failure this instrument exists to prevent. Behaviour, semantics
and idiom come from the sources and the examples; this skill only says how to reach them.

Not a replacement for the language server either. Anything symbol-aware inside the project —
references, call sites, type at a position, a cross-file rename — is `lsp` work, and doing it by
text search drops callsites.

The map covers renames announced in migration guides from 0.15 onward. It does
not cover semantic changes — a function that kept its name and changed meaning
passes `check` silently, and only the examples or the sources will show it.

On the crate side, nothing here judges quality. A crate that resolves against
the pinned engine may still be abandoned in every way that matters, badly
documented, or wrong for the job; `crates.py` reports that it *can be built
with*, which is necessary and nowhere near sufficient. It also says nothing
about licence compatibility or transitive weight, both of which are read from
the crate itself.
