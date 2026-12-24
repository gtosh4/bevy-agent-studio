---
kind: task
status: proposed
track: tooling
needs: [install-model]
---

# Prove the game template by instantiating it

## Goal

A scaffold nobody instantiates is a scaffold that is already broken. Today nothing checks that
`templates/game/` produces a repo that builds, and the toolkit references inside it are
unresolved until the install model lands.

## Acceptance

`just new-game <dir>` writes a game repo from the template with its toolkit wiring resolved,
and a toolkit test runs that end to end: instantiate into a scratch directory, then
`cargo check`, `cargo test`, `docs_check.py` and one headless run all pass there. It fails when
a template file references a path the instantiated repo does not have.
