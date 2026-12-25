---
kind: decision
status: decided
date: 2026-12-26
title: "The lifecycle ships as one field the gate checks, not as a milestone plan"
tags: [process, lifecycle, docs]
---

# The lifecycle ships as one field the gate checks, not as a milestone plan

**Decision:** a project declares `stage` in `.docs-check.json`, work items may declare `stage:`,
and `just docs-check` fails on any item whose stage is not the project's unless it is `parked`
with `hardens`. Five stages, ordered by how reversible a decision is: `foundation`, `prototype`,
`slice`, `production`, `live`. The field is optional and a repo that declares none is unaffected.

The milestone **plan** — what goes in a slice, which claims it has to falsify, what the win
condition is — stays a game's own document. The toolkit ships nothing for it.

## Why the ladder is about reversibility and not about time

The cost of a change is not a property of the change. Making a save format deterministic is free
before anything writes one and a migration afterwards. Tuning a number is wasted before the
mechanic is proven and routine once it is. A stage is therefore not *how far along* a project is;
it is **which questions are still cheap**, and nearly every expensive mistake in a game is a
decision taken at the wrong end of that.

| Stage | Cheap now | Expensive after |
|---|---|---|
| `foundation` | determinism, the write path, save and wire formats, the engine version | everything, because everything is built on it |
| `prototype` | cutting a mechanic, changing what a system is | tuning, because the numbers belong to mechanics that may be cut |
| `slice` | how a system feels, what the loop is | nothing much; the last stage where systems are free |
| `production` | numbers, content, polish | moving a system the content was authored against |
| `live` | content | anything a save file or a player's habit depends on |

## Why the rule is symmetric

An item for a **later** stage, left at `proposed`, is indistinguishable from work anybody may
pick up now, and building the later stage's thing while the earlier stage's question is open is
the one reliably expensive order to do things in. Parking it keeps the record and removes it from
the backlog.

An item for an **earlier** stage, still open after the project has moved on, is the worse case
and the one a reader would not think to look for. It is something the project is already building
on, unfinished — and the gate reports it while it is still changeable rather than when it is not.
One rule catches both, with one escape hatch: park it with `hardens`, or move the project's
stage, which is a decision somebody takes deliberately.

## What was taken from the prior art, and what was left

instar keeps a vertical-slice document: scoped contents, phases, a win condition, and a table of
**falsifiable claims each naming the doc that changes if the claim fails**. It opens by saying
the document expires — *"everything here is a scoping decision with a shelf life — obsolete the
moment the slice exists"* — which is the best idea in it and is a writing convention rather than
a tool.

None of that generalises into a toolkit. A slice's contents are the game's; the claims are the
game's; the phases are the game's. What generalises is the single fact a tool can check: where
the project is, and whether the backlog agrees with it. So the toolkit ships the field and the
rule, and `skills/project-docs/` carries the table of what each stage makes cheap, which is the
part an agent needs when it writes an item and cannot infer from one example.

## Notes on what this does not do

It does not stop a decision being taken at the wrong stage. It makes a *work item* at the wrong
stage visible, which is a weaker claim: a change can be made without an item, and the gate sees
nothing. The budget gate covers a different slice of the same problem, and both are floors rather
than guarantees.

It also has no opinion on when a stage advances. That is a judgement — the slice is over when the
claims have been answered, and nothing mechanical knows whether they have been.
