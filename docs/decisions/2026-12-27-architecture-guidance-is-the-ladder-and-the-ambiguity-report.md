---
kind: decision
status: decided
date: 2026-12-27
title: "Architecture guidance is a scaffolded ladder and one mechanical check"
tags: [architecture, ecs, scenarios, bevy]
---

# Architecture guidance is a scaffolded ladder and one mechanical check

**Context:** A toolkit for building games with agents is asked, reasonably, for guidance on
how to lay a Bevy project out: plugins, modules, where state lives, how a client and a server
share a simulation. The obvious artefact is an architecture guide, and this repository has
already measured what happens to one.

The `budgets.toml` work found it twice. Prose telling an agent to question the size of a design
moved no assertion in an eval, and an earlier wording of the same advice made reviews **worse**
by twenty points — the model argued the overcomplicated plan was fine *more* confidently with
guidance present. What changed the behaviour was a committed file with a number in it. An
architecture essay is the same genre of artefact as that prose, aimed at a vaguer target.

So the shape here is not "write the guide". It is: say the little that is tool-checkable with a
tool, put the rest where it is read at the moment it applies, and write down what is missing.

## What ships

**A ladder, in the scaffold.** each variant's `templates/<kind>/crates/game/src/lib.rs` declares one `SystemSet`
enum per schedule — `Input`, `Simulate`, `Resolve`, `Present` for `Update`, and `Advance`,
`Collide` for `FixedUpdate` — and `main.rs` chains them in the only two `configure_sets` calls
in the game. A plugin says which set its systems belong to and nothing else. Two consequences
are the point: the whole frame order is readable in one file, and a plugin never has to name a
sibling plugin to position itself.

This is guidance that arrives as working code at the moment a project starts, rather than as a
document somebody is supposed to have read. Its weakness is the same thing: a scaffolded game
can drift from it on day two and nothing says so.

**A number, in the verdict.** `scenario::ambiguity` reports every pair of systems with
conflicting data access and no ordering between them, on the `SCENARIO ok` line as
`ambiguities=N`, with the pairs listed underneath. `scripts/test/scenarios.py
--max-ambiguities N` turns that into a gate for a project that has earned a zero.

An ambiguity is the one structural defect in a Bevy app that can be found mechanically and
means something definite: *the schedule under-specifies the game*. Every other layout question —
plugin granularity, module boundaries, which crate a resource belongs in — is a judgement a tool
can only pretend to have an opinion about. This one has a right answer and the engine computes
it.

It is also the defect that makes the rest of the scenario crate lie. A state hash is a claim
that a run is reproducible; an ambiguity is a documented reason to doubt it. Reporting the hash
while discarding the reason would be the worst arrangement available.

## Why it was not already a gate, given Bevy finds these itself

`ScenarioPlugin` has set `ambiguity_detection: LogLevel::Warn` since it was written. The engine
was already finding them — and logging a paragraph per schedule into the startup noise, above
the output the run is read for. The finding was being produced and thrown away.

That is the whole change: not detection, but putting the count where it is read.

It paid immediately. The first run against this repository's own fixture reported two pairs,
both the scenario crate's own exclusive `drive` system racing engine systems in `First`. The
order was whatever the executor picked, and it mattered: a step's action runs inside `drive`, so
running before `time_system` hands every action the previous frame's `Time`, and running before
the message buffers swap lets an action read a message about to be dropped. Ordering `drive`
after `TimeSystems` and `MessageUpdateSystems` fixed it, and **both scenario hashes were
unchanged** — the behaviour was already the one the fix pins, which is exactly the shape of bug
this catches: correct by luck, until an unrelated system is added or the core count changes.

## Reported, not failed, by default

A game that adopts this mid-project has a handful of ambiguities on day one. A check that turns
every existing scenario red is a check that gets switched off within the hour, and then the
project has neither the gate nor the number. The count is printed always; the ceiling is opt-in
and is a ceiling rather than a zero, so a project can pin today's count and walk it down.

A binary that reports no count at all is read as zero rather than as a failure, so a game that
has not rebuilt against the newer crate is not broken by the flag.

## What is deliberately not reported

A pair where **both** systems belong to the engine is dropped. It cannot be fixed from the game,
it is identical on every Bevy project, and reporting it would bury the pairs that can be acted
on. A pair with one engine system and one game system is kept, because a game system racing the
UI's or the time system's is a bug the game owns.

The filter is a string prefix on the rendered system name, so a game crate named `bevy_*` would
be misread as the engine. The cost is a missed report rather than a wrong one, and guarding
against it would mean asking every project to declare its own crate name for no other purpose.

## What is missing, named rather than implied

Nothing here addresses **multiplayer or any other shared-code split**: no convention for a
simulation crate shared by a client and a server, nothing about replication, rollback,
prediction, or authority. The parts of that problem this toolkit does already hold are the
verification parts — a seeded `Rng` a scenario reproduces, a state hash over published state, a
doubled fixed step, shuffled-but-legal system orders, and now the ambiguity report, which are
between them most of what "is this simulation deterministic" means. What is absent is the
*layout* question: which code is shared, what may touch rendering, and how a scenario drives two
apps instead of one. That is an open item on the backlog, and it is honest to leave it open
rather than to guess a convention into the template.

Also absent: anything on save and serialisation layout, and any check that a scaffolded game
still follows the ladder it was given.
