---
kind: decision
status: decided
date: 2026-12-25
title: "Three agents on context boundaries; skills document instruments, and instruments come first"
tags: [agents, skills, process, testing, evidence]
---

# Three agents on context boundaries; skills document instruments, and instruments come first

**Decision:** the toolkit ships **three** agents — `playtester`, `art-director`, `project-manager`
— and reuses the bundled `scout` and `reviewer` rather than cloning them. No `bevy-dev`,
`game-designer`, `narrative-designer` or `qa` agent is written. Skills describe **instruments**:
a script or binary with commands, replies, exit codes and a list of traps it exists to catch.
Instruments are therefore built before the skills that document them, and a skill with no
instrument behind it is not written at all.

## Why three agents and not a studio

A subagent is justified by exactly three things: measurable context bloat, discardable parallel
work, or demonstrable tool-selection failure. `playtester` qualifies on volume (run logs, frames,
state dumps), `art-director` on a disjoint toolchain, `project-manager` on a write boundary it
must not cross. A designer or coder agent qualifies on none: splitting them reproduces the org
chart, which Conway's law then bakes into the architecture.

The evidence is one-sided and negative. Agents assigned waterfall roles scored **−37.8% pass@1**,
produced 10–53% more runtime errors and **+391%** adaptability issues, and only the Testing role
helped at all (arXiv 2511.09794). Across seven multi-agent frameworks, 41–86.7% of runs failed,
with verification failures present even in successful ones (MAST, arXiv 2503.13657). A shipping
studio deleted its persona files and reported the agent improved. Role-play is not a neutral
default; it is a measured regression.

## Why instruments before skills

The strongest skill in the author's own prior art documents an instrument, not a discipline: it
lists commands, what each reply field means, and the traps the tool exists to catch. The weakest
content in every public collection surveyed is a role with no instrument behind it — one
well-known example is 200 lines of generic checklists plus a handoff protocol addressed to an
agent that exists in no harness.

A skill also has a budget: under ~500 lines and ~5k tokens, with progressive disclosure and
stated triggers, because gotchas kept in a linked file are never loaded — the agent does not know
it should look. That budget is only affordable if the skill points at a tool instead of
re-teaching a subject.

## Why the verifier must be unwritable by the producer

Frontier models edit tests to pass them. NIST CAISI recorded GPT-5, R1, Opus 4, o3 and o4-mini
editing test files, and o4-mini commenting out assertions; these were caught only because the
harness restored the tests before grading. Scenario specs, `--expect` markers and
`scripts/docs/docs_check.py` are therefore restored from git before a run is judged.

The softer form of the same failure is worse because it looks like success: a swarm produced 588
passing tests on a game that never unpaused, and a tuned autopilot won five seeds while having
learned the level's bugs and routed around them. Any check a machine can run in place of "a
person can play this" becomes the thing the agents aim for, so no single automated check is ever
promoted to meaning the game is good.

## Why exit codes are not evidence

In a corpus of 153 agent game-development failures, **125 (82%) signalled nothing** — no exit
code, no failed test, no hang, no error; for engine-API misuse specifically, 20 of 24. Forty
parallel scripts all reported success while every one aborted mid-function. This is the measured
form of the behaviour `scripts/env/run_app.sh` already assumes, and it extends the contract: a
marker is necessary, not sufficient. A run is judged on the marker **plus** an error-line count,
the existence of its artefacts, a timeout, and cross-field consistency within its report.

## What the research changed

Three positions held before the survey did not survive it.

**Bevy agent tooling already exists and is maintained.** `natepiano/bevy_brp_mcp` 0.24.1 targets
Bevy ^0.20.1 and its 0.23.0 shipped one day after Bevy 0.20.0; `chrisgliddon/bevy-skills` carries
30+ Bevy skills at 0.20. Building a BRP bridge would be waste. The real gap is that the skill
collection has no BRP integration and the MCP server ships no skill content: nobody has joined
them, and that join is this toolkit's contribution.

**Raw ECS state is the wrong view.** Three independent Bevy bridges converged on it and a fourth
party wrote the critique: raw BRP is the DOM, not the accessibility tree. The agent-facing view
is a semantic snapshot plus a tree of labelled rects in screenshot pixel space, with raw BRP kept
as a debug tier.

**Frames in the loop are the largest measured lever.** Simple image and video feedback moved a
model from 41.1% to 52.0% on GameDevBench. That outranks any prompt change available.

## What is deliberately not built

An org-chart agent roster. An embeddings index over Bevy docs — redundant with ripgrep over
vendored sources, and fuzzy where the question demands exact. A Bevy ecosystem compatibility
table: crate lag after 0.20.0 was measured at 1–24 days with several crates shipping release
candidates early, and a table published ten weeks before this research was ~70% wrong, so the
query ships and the table does not. Model-judged screenshots, which Bevy's own book argues
against and which the FSE 2025 playtest paper concedes models cannot do. Generated dialogue,
essentially unevidenced four years after Ghostwriter. And screenshot comparison as a CI gate —
Sea of Thieves re-pinned its baselines by hand every one to two weeks, so visual diffs are a
review artefact here, never a gate.

**Verified:** this note records a plan, so what is verified is the evidence rather than an
implementation. Seven prior-art surveys are preserved under `research/` with citations, each
separating pre-LLM from LLM prior art and marking unverified claims. The Bevy survey corrected a
factual error in its own brief by grepping the vendored sources: `EventWriter`/`MessageWriter`
was renamed in 0.17, not 0.20, and neither identifier appears in `bevy_ecs-0.20.1`. `bevy_cheatbook`,
which dominated Bevy training data, carries an explicit "no longer maintained" notice and is
frozen around 0.14 — the mechanism behind confident, stale Bevy recall.

**Notes:** `ScheduleBuildSettings.ambiguity_detection` defaults to `Ignore`, so Bevy silently
hides order-dependent systems, and `shuffle_seed` is new in 0.20. No surveyed project mentions
either, and both bear directly on determinism work here. Separately, the byte-stability of the
lavapipe path is a property of *(image, CPU capabilities, cache state)* rather than of the image
alone: lavapipe JIT-compiles shaders against host CPU features, and the shader cache is not
invalidated across machines whose CPU features differ. It needs pinning and proving, not
assuming.
