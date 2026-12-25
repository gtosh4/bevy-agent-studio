---
kind: decision
status: decided
date: 2026-12-25
title: "A skill ships only if a with/without eval shows it moves an assertion"
tags: [agents, skills, evaluation, tooling]
---

# A skill ships only if a with/without eval shows it moves an assertion

**Decision:** `scripts/evals/run.py` runs each case twice from a fresh headless session — once
with the skill under test loaded, once without — and reports the delta in pass rate and in
tokens. Both arms start from `--no-skills`, so the only difference between them is the one skill
loaded by path. Graders are programmatic and live outside the workspace the session writes to. An
assertion that passes in both arms every time is retired, in the case's own data. A skill that
costs tokens and moves no assertion is deleted rather than kept.

`evals/cases/padded-control` is a permanent part of the suite: a deliberately padded skill,
written in the register found across public skill collections, graded by the **same** grader as
the real case. Without it, a delta of zero cannot be told from a harness that measures nothing.

**Rationale:**

- Every public skill collection surveyed mixes real content with padding, and nothing in them
  distinguishes the two. The corpus is re-read every session, so padding is a recurring token
  tax rather than a one-off mistake.
- Graders are code, never a model judging a model, and they read what the session left on disk
  rather than its own account of what it did. Frontier models edit tests to pass them, so the
  only trustworthy signal is the artefact, judged by code the session had no path to. Here the
  rename map and `facts.py` sit in the toolkit while the session runs in a scratch directory.
- Retiring an assertion is a data edit in `case.json`, not a rewrite of the grader, so it is
  reviewable in a diff and reversible by deleting a line.
- The expected answers are read from the rename map rather than written into the grader by hand,
  so the grader cannot drift from the instrument or from the engine.

**Verified:** the harness was run three times, and the first two runs are as much of the finding
as the third.

The first case asked a capable model to write a Bevy system using the renamed message API.
Both arms scored **5/5**: the model already knew `MessageWriter`, so the case discriminated
nothing. The case was replaced rather than kept.

The second case asked for a migration table over four obscure 0.17 renames plus two names that
did not change. On the capable model both arms again scored **100%**, and the control's token
delta swung **−278,000** between arms. A single session per arm is noise, which is why the runner
takes `--repeat` and reports the median rather than the mean for tokens.

The third run, on a weaker model with three repeats per arm, discriminates:

| Case | Pass rate without | Pass rate with | Verdict |
|---|---|---|---|
| `bevy-rename-recall` (real skill) | 67% | **100%** | earns its cost |
| `padded-control` (padding) | 83% | 83% | no effect |

The two assertions that moved were `renamed_are_marked_renamed` and `replacements_are_exact`,
each going 1/3 to 3/3 with the skill and not moving at all with the padding. `wrote_the_table`
and `unchanged_are_not_invented` passed in both arms in both cases and are retired. 14 unit tests
cover the arithmetic that turns runs into a verdict, including that a merely flaky assertion is
not mistaken for an uninformative one.

**Notes:** the headline result is narrower than it looks, and worth stating plainly. The skill
did not add knowledge; it changed procedure, and a strong model with shell access already chooses
that procedure. The measured benefit therefore appears on weaker models and, by extension, on
longer tasks where attention is elsewhere. A skill that only helps a model that was going to
succeed anyway is padding with better prose.

The runner spends real money, so CI only runs `--dry-run`, which validates every case and starts
no session. `--budget` refuses to start when the worst-case spend exceeds it, and the ceiling is
computed from each case's own `maxCost` rather than guessed.

Token comparisons stay advisory. Across repeats of a single arm the count varied by a factor of
seven, so the median is reported and no decision is taken on tokens alone.
