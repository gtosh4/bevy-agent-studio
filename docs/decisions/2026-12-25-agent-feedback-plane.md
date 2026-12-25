---
kind: decision
status: decided
date: 2026-12-25
title: "The agent sees a semantic snapshot and a UI rect tree, not an ECS dump"
tags: [agents, bevy, testing, tooling]
---

# The agent sees a semantic snapshot and a UI rect tree, not an ECS dump

**Decision:** `crates/agent_view` adds four methods to Bevy's remote protocol — `studio.snapshot`,
`studio.ui`, `studio.capture` and `studio.frame` — and the built-in `world.*` methods remain
reachable as an explicit debug tier. A game publishes its own snapshot sections through
`ResMut<AgentSnapshot>`; nothing is inferred. Input goes in through the built-in
`world.write_message`. The crate is a path dependency from the toolkit checkout, behind an
`agent` feature that is off by default.

**Rationale:**

- Three independent Bevy protocol bridges converged on the same lesson and a fourth party wrote
  the critique: raw ECS state is the page source, not what the page means. An agent handed
  thousands of component rows infers what the game is doing, and infers badly.
- The engine cannot know which components matter, so a snapshot assembled by guessing is the
  component dump again with extra steps. The game declares its own view, and a game that reports
  nothing is uninstrumented rather than idle — a distinction the `frame` and `elapsed_secs`
  fields make visible.
- The interface is reported as labelled rects in **physical pixels**, the same space a capture
  uses, so a rect can be compared with or clicked in a frame with no scale-factor conversion for
  a caller to get wrong.
- A hidden node is reported with `visible: false` rather than dropped. "Hidden" and "absent" are
  different answers, and collapsing them is how an agent concludes its interface never spawned.
- Capture is asynchronous and the API says so: `capture` requests, `frame` reports. Returning a
  path to a file that does not exist yet would be a lie that polls cannot detect.
- `blank` is a verdict, not a statistic. A frame with one distinct pixel value means nothing
  rendered, and the measured case for this is strong: in a corpus of agent game-development
  failures, 82% signalled nothing at all — no exit code, no failed test.
- The protocol ships `world.write_message`, so input needed no code here. It is also the only
  correct route: Bevy clears input resources every frame, so a resource written from outside is
  silently gone before a system reads it.

**Verified:** `fixtures/agent` runs the whole path headless under software rendering and prints
`AGENT ok ui_nodes=2 clicks=1 frame=320x180 distinct=65`. That one line covers the protocol
answering over real HTTP, the interface tree reporting both a named container and its text child
with a non-zero rect, a click injected as a message reaching a system that counts it, and a
captured frame that is not blank. `just smoke-agent` is the recipe.

Seven unit tests cover what the smoke run cannot force: a uniform frame is `blank` with
`distinct: 1`, a frame with one different pixel is not, an image with no CPU-side data is not
reported as fine, and `studio.frame` errors rather than returning empty when nothing has been
captured.

**Notes:** four facts were wrong in the brief this work started from, and each was corrected
against the vendored 0.20.1 sources rather than argued about.

`RemotePlugin::with_method` is private; the public entry points are `with_method_main` and
`with_method_render`. The crate's own doc example shows the private one, and because the doc
block is `ignore` it is never compile-checked.

Method names are dotted in 0.20 — `world.query`, not `bevy/query` — with no alias, so published
recipes using the older spelling fail outright.

Bevy 0.20 gives UI nodes a `UiGlobalTransform`, their own 2D affine. The first implementation
queried `GlobalTransform` and matched no UI entity at all, producing an **empty tree rather than
a compile error** — which reads exactly like a UI that never spawned. A headless node also needs
`UiTargetCamera`, because without a window there is no default UI camera to inherit.

An `Entity` crosses the protocol as its u64 bits, not as a struct of index and generation.

Known-latent: a request naming an unknown method aborts processing for that frame and defers
every message queued behind it, so a typo looks like a hang. The protocol opens an
unauthenticated port carrying spawn, despawn and mutate, force-enables serialisation and pulls in
a web stack; the crate's own sources contain no security guard and no `debug_assertions` gate,
which is why the feature is off by default and documented as development-only.
