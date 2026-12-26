---
kind: task
status: proposed
track: tooling
stage: prototype
---

# Decide whether a scenario can press a button without linking a renderer

## Goal

`studio.click` presses a UI node by name or by label, and the agent fixture proves it end to end
against a headless app. That app links `bevy_render`, because it captures frames. A scenario does
not: the template's `scenario` feature deliberately links no renderer, which is what makes the
test tier fast enough to run on every change and runnable on a build machine with no GPU.

For a menu-driven game that split stops working. Every player action is a button press, so a
scenario that cannot click can only call registered actions, which bypasses the menus — the
scenario then verifies the simulation and never the game.

## What is already known

`bevy_ui` does not require `bevy_render`: its feature list is `bevy_text` and `bevy_sprite`, and
layout is taffy, which is arithmetic. `ui_picking` needs `bevy_picking`, also renderer-free.

The obstacle is one system. A UI node's size comes from its camera's `RenderTargetInfo`, and the
only thing that writes `Camera::computed.target_info` is `camera_system`, which lives in
`bevy_render/src/camera.rs`. Without it every node lays out to zero, `ComputedNode::is_empty` is
true, and `studio.click` correctly reports that nothing matched — a menu that is there and cannot
be pressed, which is the worst of the three outcomes because it reads as a bug in the game.

`Camera::computed` is a public field, so a renderer-free app can write `target_info` itself. That
is one small system, and if it works it belongs in the toolkit rather than in each game.

## Acceptance

A scenario in the scenario fixture presses a labelled button and asserts the state it changed,
in a build that does not link `bevy_render` — or a decision note recording why that is not
possible and what a menu game's scenarios link instead. Either answer is acceptable; carrying
the question unexamined into a game is not.

The claim "it works without a renderer" is made only by a fixture that builds without the
feature and passes. A build that happens to link the renderer through some other dependency
proves nothing, so the check names the feature it is missing.
