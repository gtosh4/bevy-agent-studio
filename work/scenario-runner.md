---
kind: task
status: proposed
track: testing
needs: [brp-feedback-plane]
docs:
  - "*Why exit codes are not evidence* in `decisions/2026-12-25-agent-and-skill-roster.md`"
---

# Make gameplay mechanically checkable, and keep the checks from rotting

## Goal

Unit tests cannot say whether a game works, and a human cannot be in the loop for every agent
change. The gap is filled by scripted scenarios judged deterministically — the technique that
predates machine learning by a decade and still outperforms it.

## Acceptance

A scenario is a data file of steps with wait-for-condition predicates and an explicit timeout;
fixed frame delays are rejected by the runner, because a delay is the documented way these
suites break twice. A run prints a marker carrying a state hash, checked against a stored value
that is regenerated deliberately when logic changes, so determinism regressions are caught by
the existing marker contract at no new infrastructure cost.

A failure reports the scenario and seed and nothing else is needed to reproduce it. Named fault
hooks — late asset load, duplicated input, a doubled fixed update — can be switched on to find
timing bugs a happy path never reaches, and `shuffle_seed` exercises schedule order, with
`ambiguity_detection` raised from its silent default.

Three tiers exist with a **stated ratio** written into the agent instructions, because an agent
left to choose defaults to the expensive tier: it reads as more real. A flake policy is written
before the first flake — retry once, an in-tree list with an owner per entry, quarantine, and
deletion of anything unfixed — since the usual death of such a suite is disablement, not failure.
