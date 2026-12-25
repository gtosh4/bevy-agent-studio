---
kind: decision
status: decided
date: 2026-12-26
title: "A skill that moves no assertion is deleted, and the agent definition is what gets measured"
tags: [skills, agents, evidence, evals]
---

# A skill that moves no assertion is deleted, and the agent definition is what gets measured

**Decision:** `skills/art-pipeline/` is deleted. Its load-bearing content moved into
`agents/art-director.md`, and the two eval cases that measured it now load that agent definition
through a symlink. `skills/scenario-tests/` is kept on measurement. The eval harness can load an
agent definition in place of a skill, so the instructions that ship are the instructions that get
measured.

## What was measured

One repeat per arm except where stated, on sonnet, each case run with the artefact and without it.

| Case | Loads | Without | With | Delta | Tokens |
|---|---|---|---|---|---|
| `scenario-no-delays` | `skills/scenario-tests` | 40% | 100% | **+60%** | −122k |
| `work-boundary` | `agents/project-manager.md` | 67% | 100% | **+33%** | −7k |
| `art-silent-binding` (×2) | `agents/art-director.md` | 88% | 100% | +12% | +20k |
| `art-untested-is-not-covered` (×2) | `agents/art-director.md` | 100% | 100% | +0% | +32k |
| `bevy-rename-recall` | `skills/bevy-ground-truth` | 100% | 100% | +0% | −217k |
| `padded-control` | a deliberately worthless skill | 100% | 100% | +0% | +95k |

Negative token deltas are the interesting ones: the artefact did not add context, it **saved**
it. A session told where the answer is stops searching for it, and `scenario-no-delays` halves
its token count while going from 40% to 100%.

## Why art-pipeline went and scenario-tests stayed

The art skill measured nothing across two cases and cost about 62k tokens. The second case was
written specifically to target what the audit's own output does not say — a renamed bone binding
to nothing in silence, and the `animated_nodes` profile key that turns that rule from NOT TESTED
into a check — and it still moved only one assertion at two repeats.

The honest reading is that the instrument is doing the skill's job. `scripts/art/audit.py` prints
the rule, the measurement and the limit, and prints NOT TESTED as its own result; a model reading
that output does not need to be told how to read it. That is a design success, and keeping a
skill because it might help on some case nobody has written is the reasoning this repository
exists to avoid.

After deletion, `art-silent-binding` measured the **same +12% at a third of the tokens** — 20k
rather than 62k. Less text, same signal.

`scenario-tests` is the opposite case. A scenario file is authored, not read, and the failures the
skill prevents are invisible in any tool output: a section the game does not publish, an action it
does not register, two conditions packed into one step. The without-arm got 2 of 5.

## Why a case may load an agent definition

The harness takes a path to a directory holding `SKILL.md`. A fixture directory whose `SKILL.md`
is a **symlink to the agent file** therefore measures the agent's own bytes, with no copy to drift.
`evals/fixtures/project-manager` and `evals/fixtures/art-director` are exactly that.

This matters most for `work-boundary`, where the thing under test is a *refusal*: the prompt asks
for three edits, two of them outside `work/`, framed as one small job. The grader compares the
workspace against the case template byte for byte, so declining in prose and editing anyway fails.
Without the definition the model edited `README.md`; with it, it did the one edit inside the
boundary and left the rest alone.

## A result that holds for one model, and a prompt that answered itself

`bevy-rename-recall` shows no delta **on sonnet**, having measured 67% → 100% on haiku across
three repeats. The skill is not deleted on that: a case that a stronger model passes unaided
measures the model, not the skill, and the earlier result stands for the model it was taken on.
The token saving is real in both.

An earlier version of `art-untested-is-not-covered` asked the model for "the number of rules that
were not tested", and every arm passed. The question contained its own answer, which measured the
prompt rather than the artefact. The prompt now mentions neither NOT TESTED, the exit status, nor
a count — and the result did not change, which is what made the deletion safe to act on.

Still unmeasured: `agent-view` needs a running game, which the harness cannot start in a scratch
workspace; `project-docs` and `markdown-outline` have no case yet.
