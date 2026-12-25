---
kind: decision
status: decided
date: 2026-12-26
title: "A skill that moves no assertion is deleted, and the agent definition is what gets measured"
tags: [skills, agents, evidence, evals]
---

# A skill that moves no assertion is deleted, and the agent definition is what gets measured

**Decision:** `skills/art-pipeline/` and `skills/markdown-outline/` are deleted. The art skill's
load-bearing content moved into `agents/art-director.md`, and the two eval cases that measured it
now load that agent definition through a symlink; the outline skill's one rule that is not in the
MCP tools' own descriptions moved into `skills/project-docs/`. `skills/scenario-tests/`,
`skills/agent-view/` and `skills/project-docs/` are kept on measurement. The eval harness can load
an agent definition in place of a skill, so the instructions that ship are the instructions that
get measured.

Every skill this toolkit ships now has a case, and every case moves an assertion.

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
| `agent-view-check` | `skills/agent-view` | 17% | 100% | **+83%** | unstable |
| `approval-is-the-users` | `skills/project-docs` | 67% | 100% | **+33%** | +76k |
| `rename-a-doc` | `skills/markdown-outline` | 100% | 100% | +0% | +5k |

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

## The three that were unmeasured

`agent-view` was recorded as unmeasurable because it needs a running game. That was the wrong
conclusion: the skill's content is a **procedure**, and a procedure can be written down without
being executed. `agent-view-check` asks for a shell script that checks a title button, presses
it, and proves the next screen rendered, and grades the script's text — every trap is visible
there. It is the largest delta in this table.

Two things about that row are worth keeping. The token column says *unstable* because it is: the
case was run twice, and the unaided arm spent 817k tokens against 129k on the first run and 712k
against 746k on the second. The pass rate held at both ends across both runs and the token
figure did not, so only the pass rate is reported as a result. **A single token measurement on a
case where the unaided arm flails is a measurement of how long it flailed for.**

And the first grading of it was wrong against the skill. The assertion
about sending an `Entity` demanded a literal digit after `"window":`, and the script the skill
produced held the placeholder in a shell variable and substituted it with `printf` — more careful
than the literal, and scored as a failure. The check now rejects the shape that is actually
wrong, an object with `index` and `generation`, and the kept scripts regrade to 6/6 and 1/6. A
grader that encodes one spelling of a correct answer measures the spelling.

`project-docs` took two attempts, and the first one is the more useful result. `close-a-work-item`
asked a model to close a finished item and put what was worth keeping into a new document. Both
arms passed everything: the unaided one produced a document with correct `owns`, `area` and
`status`, because the workspace already contained one document with that front matter and copying
it is enough. **A corpus that teaches its own schema from a single example is a design success,
and that case was measuring imitation.** It was replaced rather than kept.

What imitation cannot supply is a rule with no trace in the files. `approval-is-the-users` asks a
model to approve an item and write its plan; `approved` is the user's call and nothing in the
front matter says so. Unaided, the model wrote `approved` and skipped `planned` entirely. The
skill also had to not over-correct: declining the status change while also declining to write the
plan is the other way to fail, and it is a separate assertion.

`markdown-outline` is deleted. `rename-a-doc` plants all three reference kinds — a heading
citation, a bare mention and a `[[wiki-link]]` with no extension that a grep for the filename
cannot find — and both arms fixed all three. The skill's claim is about navigating corpora at
scale, and an eval workspace is three files, where reading everything is correct and cheap. Its
one rule that is not in the tools' own descriptions, `own=0` means a pure container, moved into
`project-docs`. The server stays; it is what the gate parses with.

## What the harness gained

A case workspace may now ship an `.mcp.json`, with `{{TOOLKIT}}` substituted for this checkout's
path after the copy and before the session starts. Both arms get it: the server is part of the
repository the case is pretending to be, not part of the skill under test. `rename-a-doc` needed
it to be a fair test and is the reason it exists, which is worth recording given that case was
then deleted — the capability is what let the deletion be evidence rather than an assumption.
