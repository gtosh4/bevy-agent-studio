---
kind: decision
status: decided
date: 2026-12-31
title: "Two scaffolds share one composition root rather than being two templates"
tags: [templates, architecture, scaffolding]
---

# Two scaffolds share one composition root rather than being two templates

**Context:** The template was a camera orbiting a lit cube. That is the right demonstration for a
3D project and dead weight for a menu-driven one, where there is no camera to control and no
scene to light. The first real game built on this toolkit is the second kind, and cutting it over
by hand took an afternoon — which is an afternoon every such project would repeat, and an
afternoon in which the conventions that make the test tier cheap are easy to miss.

The obvious answer is `templates/game_2d` and `templates/game_3d`. It is also the one that rots.

## What the two actually disagree about

Very little, and the little is specific: what the game *is*. The domain module and its test, the
snapshot it publishes, its scenario, and the prose in `README.md` and `AGENTS.md`. Everything
else — the manifests, the toolchain pin, the clippy and cargo config, the budgets, the docs
gate's configuration, the flake policy, and `crates/game/src/main.rs` — is identical and has no
reason not to be.

Two full copies would drift in the identical part silently, and the drift would be found by
whoever scaffolded the less-used one, months later, as a bug that only reproduces there.

## Decision

`templates/common/` holds the agreement. `templates/2d/` and `templates/3d/` hold only what they
contradict, overlaid on top of it by `scripts/new_game.py --kind`. The default is `2d`: a
menu-driven game needs no 3D scene, and the 3D scaffold is the heavier thing to delete when it is
the wrong one.

**`main.rs` stays in common.** That is the part worth defending. It is the file that decides
schedule order, which is the architecture claim this template makes at all — one place where the
frame is readable. Duplicating it into two variants would make that claim twice and keep it in
neither. Instead it names two things the variant defines:

```rust
use game::{FixedSet, GamePlugin, GameState, UpdateSet};
…
game::scenario_actions(app);
```

Each variant's `lib.rs` supplies them, as a `pub use` alias and a function. The seam cost one
compromise: `FixedSet`'s second variant is `Settle` rather than `Collide`, because a menu game
has nothing to collide and a set name is part of the shared file's source. `Settle` covers
resolving overlaps in one and settling a simulation tick in the other.

## The guards

An overlay rots in two ways, and both are mechanical:

- **A dead override.** A variant file that is byte-identical to the one it shadows in common
  overrides nothing, and from then on silently pins a file nobody meant it to own.
  `tests/test_template.sh` fails on one.
- **An untested variant.** The whole test now runs per kind: scaffold, install, idempotence,
  budgets, scenario bless-and-pass, MCP, docs gate, `cargo test`, the dev features together and
  apart, and toolkit path resolution — twice. A check that only ever instantiated one variant
  would prove the agreement for one and nothing for the other, which is exactly where the
  agreement rots.

## What this turned up

Two defects that had nothing to do with the split and would not have been found without it.

**711 MB of build debris in the template.** A template directory is a working Cargo project, so
running `cargo` in it leaves a `target/` behind, and `shutil.copytree` had been copying it into
every scaffolded repo. An untracked `Cargo.lock` was there too, which is smaller and worse: a new
repo would start pinned to whatever that one run happened to resolve. `new_game.py` now ignores
both, and the test fails if either reappears.

**The public-item ceiling was counting scaffolded game code.** Splitting one template into two
added twelve public items and removed nothing from anybody's import list. The ceiling is for the
surface a dependent has to learn and this repository has to keep working, and a scaffold's
`pub struct MainCamera` is neither — the game it is copied into owns it from the first commit.
Templates are now excluded and the limit tightened to the real number, which is the same
treatment the long-file ceiling got when it was counting test files: narrow the measure rather
than raise the limit.

## What this does not do

It does not make a third variant free. A `2d` overlay and a `3d` overlay are a shape, not a
framework; a fourth scaffold would want the same question asked again about what it actually
disagrees with, and the honest answer may well be that it is a different project.

Nothing checks that a variant stays *consistent* — that its `README.md` still describes the game
its `lib.rs` builds. That is prose, and prose is checked by reading it.
