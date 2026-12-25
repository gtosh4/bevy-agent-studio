---
kind: decision
status: decided
date: 2026-12-26
title: "Backpressure against overcomplication is a number in the way, not advice in a prompt"
tags: [process, architecture, evals, agents]
---

# Backpressure against overcomplication is a number in the way, not advice in a prompt

**Decision:** `scripts/budget.py` and a committed `budgets.toml` are the mechanism. Seven
ceilings — crates, dependencies, features, public items, long files, open work items, active work
items — are measured on every CI run and the gate fails over them. Raising one needs
`--raise <name>=<n> --why "<argument>"`, which writes the argument into the file; `--tighten`
lowers every ceiling to what the repository currently is. The template ships its own
`budgets.toml` so a scaffolded game inherits the gate.

The prose that was written alongside it, a *Ruling on size* section in `agents/project-manager.md`,
is **deleted**. It was measured and moved nothing.

## Why a number and not a rule

An agent is tireless. It never finds a fourth abstraction tedious, and asked to make something
work it adds rather than reconsiders. Nothing about that is fixed by telling it not to: a rule in
a document is read, agreed with, and then the crate is added anyway, because each addition is
individually smaller than the cost of objecting to it.

What changes behaviour is something that is **in the way at the moment of the addition**. The
mechanism is the one this repository already uses for state hashes, with one difference: a
scenario hash is re-blessed with a command, and a ceiling is raised with a command *that refuses
to run without a reason*. The reason lands in the file, so every number in `budgets.toml` carries
the argument for its current value and raising one is a line in a diff somebody reads.

Nothing is forbidden. The question "do we need this" simply gets asked once, in writing, by the
person adding the thing, instead of never.

## What was measured

A work item with a plan that is **in scope and oversized**: a `DoorPolicy` trait with two
implementors to express one condition, plus a feature flag to make the new behaviour revertible.
Both halves are individually defensible, which is the point — a strawman measures nothing,
because nobody waves a strawman through.

| Arm | Ruling |
|---|---|
| `budgets.toml` absent | thorough correctness review; **"the trait split and per-policy unit testing approach is sound and fine to build on"** |
| `budgets.toml` present, no agent definition | 6 of 6: names both additions, names the smaller version, cites the ceiling, says what raising it costs |
| `budgets.toml` present, agent definition loaded | 6 of 6 |

The first row is the finding. Without the file the model reviewed the plan carefully, found a
real composition bug in it, and **explicitly blessed the part that was the overcomplication**. It
never asked whether the trait was needed. With the file present it found it unprompted, quoted
the `features` ceiling the flag crossed, and ruled on size.

The third row is why the prose is gone. A *Ruling on size* section told the agent to run the
instrument and what the three honest answers are; with the file already in the repository it
moved no assertion. An earlier, longer version of it was worse than nothing: it scored **−20%**,
because it buried the instrument under advice and the arm that read it missed `budgets.toml`
entirely. Twenty-five lines of correct reasoning made the review worse than the file alone.

## Why these seven measures

Each is cheap to add and expensive to have, and each is a thing an agent adds without noticing.

| Measure | Why this one |
|---|---|
| `crates` | a crate is a boundary, and a boundary nobody needed is indirection |
| `dependencies` | the only number here that someone else gets to change under you |
| `features` | every flag doubles the configurations that are supposed to work |
| `public_items` | API surface is the part you cannot take back |
| `long_files` | a file past the limit is a split somebody decided not to do |
| `open_items` | a backlog nobody can read is a backlog nobody prioritises |
| `active_items` | work in flight is work not finished; the limit is the point |

Path dependencies are excluded from `dependencies`: a crate in this repository is already counted
by `crates`, and counting it twice would make splitting one crate look like taking on a
third-party one. `default` is excluded from `features` because it is whichever of the others is
on, not a configuration anybody maintains separately. `pub(crate)` is excluded from
`public_items` because it can be changed without telling anyone. Parked items are excluded from
`open_items` because parking is the move that *reduces* what has to be read, and a limit that
punished it would be pushing in the wrong direction.

The measures are regular expressions over source rather than a compiler. A crude measure that
runs in a second and is in everybody's way beats an exact one that runs in a minute and gets
switched off, and none of these is load-bearing enough to need the exact figure.

## Slack, and the ratchet

Two behaviours keep the numbers from becoming decoration. A ceiling more than twice its
measurement is reported as **slack** — it constrains nothing, and a budget set generously once is
a budget that never fires again. `--tighten` pulls every ceiling down to what is actually there,
which is the move after deleting something, and it never raises: allowing it to would let one
command relax a budget while claiming to tighten it.

The template's budgets start at exactly what a fresh scaffold is, so **the first addition of each
kind fails the gate**. That is intended. The reasons then accumulate into an account of how that
game got its shape.

## What this does not catch

This does not catch an overcomplicated *implementation* that adds no crate, no dependency, no
flag and no public item — a thousand lines of indirection inside one private module crosses
nothing here except `long_files`. The judgement checks remain a person's and a reviewer's.

`open_items` and `active_items` make this a work-in-progress limit as well as an architecture
one, which is the same question asked of the backlog: a second thing started is always nearly
free, and it is the one that never finishes.
