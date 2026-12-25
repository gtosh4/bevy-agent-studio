---
kind: task
status: proposed
track: tooling
docs:
  - "*Why instruments before skills* in `decisions/2026-12-25-agent-and-skill-roster.md`"
---

# Make a skill's value measurable before writing any skills

## Goal

Every surveyed public skill collection mixes real content with padding, and nothing in them
distinguishes the two. Without a measurement, this toolkit will accumulate the same padding and
pay its token cost on every session. The harness has to exist first, because a skill written
before it can be measured is a skill nobody will later delete.

## Acceptance

`evals/` holds cases, each a task statement plus a programmatic grader — no model judging a
model. A runner executes each case twice from a fresh context, with and without the skill under
test, and reports the delta in **both** pass rate and tokens consumed. An assertion that passes
in both arms is deleted rather than kept as reassurance, and the runner reports how many it
removed. Running it against a deliberately padded skill shows no pass-rate delta and a token
cost, which is the result that proves the harness discriminates.
