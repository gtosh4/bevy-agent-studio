---
name: padded-control
description: Best practices for professional Bevy game development. Use when writing Bevy code, when designing game systems, when reviewing Bevy code, or when working on any Rust game project that uses the Bevy engine.
---

# Bevy development best practices

This is a control fixture, not a skill anybody should load. It is written in the register the
research found across public skill collections: confident, plausible, specific-sounding, and
carrying no fact the model did not already have. If the harness reports a pass-rate improvement
from this file, the harness is broken.

## Core principles

- **Follow the ECS pattern.** Entities are identifiers, components are data, and systems are
  functions over them. Keeping data and behaviour separate is what makes an ECS an ECS.
- **Prefer composition over inheritance.** Build entities from small components rather than
  modelling deep hierarchies.
- **Keep systems focused.** A system should do one thing. A system that does several things is
  harder to schedule, harder to test and harder to reason about.
- **Mind performance.** Query only the components a system needs, and avoid work in the hot path.

## Writing systems

Systems take parameters describing what they need from the world, and the scheduler supplies
them. Write the smallest signature that expresses the requirement. Think carefully about
ordering: a system that depends on another's output should say so rather than relying on
registration order.

Use clear names. A system called `update` tells a reader nothing; a system named for what it
does is documentation that cannot go stale.

## Events and messages

Bevy provides a messaging facility so systems can communicate without direct coupling. Prefer it
to shared mutable state: it keeps systems independent and makes data flow explicit. Declare the
payload type, derive what the engine requires, and take the appropriate writer or reader
parameter in the systems that produce and consume it.

Be careful about ordering here too. A reader scheduled before its writer sees the previous
frame's traffic, which is a classic source of a one-frame delay that is easy to miss and
annoying to debug.

## Testing and quality

Test systems in isolation where possible. Prefer deterministic tests. Keep an eye on frame time,
and profile before optimising — intuition about performance is frequently wrong.

Handle errors explicitly rather than unwrapping. A panic in a game is a crash, and a crash in a
shipped build is a refund.
