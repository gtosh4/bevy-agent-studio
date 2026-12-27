---
kind: task
status: proposed
track: tooling
stage: prototype
---

# Decide what a simulation shared by two apps looks like, before a game needs it

## Goal

The toolkit scaffolds one app. A multiplayer game is at least two — a client and a server, or a
host and a joiner — that must agree about the same simulation, and the moment that is true the
layout questions stop being matters of taste:

- Which crate holds the simulation, and what is it forbidden to depend on? A shared crate that
  pulls in `bevy_render` cannot be built headless on a server, and the day that is discovered is
  the day the split has to be redone.
- What drives it? The scenario driver runs one binary. Two apps stepping in lockstep, or one
  app with a server `SubApp`, is a different arrangement and the scenario format does not
  currently say which one it is addressing.
- Where does the boundary sit relative to the existing `UpdateSet` ladder? `Simulate` and
  `Resolve` are plausibly the shared part and `Input`/`Present` plausibly the local part, but
  the template asserts nothing about it and a game that assumes it would be guessing.

## What is already here

More than it looks. The hard half of multiplayer is agreeing that a simulation is deterministic,
and that is what the `scenario` crate does: a seeded `Rng` a scenario reproduces, a hash over
published state, `double_fixed_update` for a frame-rate spike, `shuffle` for orderings the
constraints permit, and `ambiguities=N` for the orderings nothing constrains. A game that holds
its hash across all of those is a game whose simulation is a plausible candidate for lockstep.

What is missing is the layout and the driver, not the verification.

## What this is not

Not a netcode library, and not a recommendation between lockstep, rollback and
server-authoritative replication — that is a game design decision, and picking one here would
put a bet in the template that every project has to undo.

## Acceptance

Either a convention proven by a fixture — two apps, one shared simulation crate that does not
link a renderer, one scenario that drives both and hashes both — or a decision note recording
what was tried and why the toolkit should stay out of it. A convention asserted in a document
with nothing running behind it does not close this.

Whichever it is, the claim "the shared crate is headless" is made by a build that does not link
`bevy_render` and fails if it does, not by intent.
