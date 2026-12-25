---
kind: task
status: proposed
track: tooling
docs:
  - "*What the research changed* in `decisions/2026-12-25-agent-and-skill-roster.md`"
---

# Turn stale Bevy recall into an instant, self-explaining rejection

## Goal

Bevy breaks APIs roughly every three months, and the resource that dominated its training data
is frozen around 0.14 and marked unmaintained — so a model recalls Bevy confidently and wrongly.
A compile error eventually catches it, but a compile error is slow, and on a rename it says
nothing about the replacement.

## Acceptance

A script scrapes Bevy's own migration guides into a rename map, using the phrasing the project
mandates in them, and records the version each rename landed in. A pre-commit hook rejects a
banned identifier and names its replacement in the failure message, so the fix needs no search.
The map regenerates from a Bevy checkout for any version pair, and regenerating it for 0.17
recovers the `EventWriter` to `MessageWriter` rename without that rename being hard-coded.

A companion procedure establishes a current fact from three local sources — the vendored crate
sources for the pinned version, the generated `examples/README.md` index, and `cargo check` —
and each is verified to answer in milliseconds, since a procedure that costs a minute is advice
rather than a rule.
