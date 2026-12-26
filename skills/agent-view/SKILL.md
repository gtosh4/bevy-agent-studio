---
name: agent-view
description: Observe and drive a running Bevy game over the remote protocol. Use when a change needs checking against the running game rather than a test, when asked what the game is doing right now, when the interface needs inspecting or clicking, when a screenshot is wanted, and before concluding from a clean exit that a run succeeded. Covers studio.snapshot, studio.ui, studio.click, studio.capture/frame, input as messages, and the built-in world.* debug tier.
---

# Watching a running Bevy game

The game serves a JSON-RPC protocol over HTTP on port 15702 by default. It is compiled in only
under a feature, because the port is unauthenticated and carries spawn, despawn and mutate.

```bash
curl -s localhost:15702 -H 'content-type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"studio.snapshot","params":{}}' | jq .result
```

Four methods answer the questions worth asking first. The built-in `world.*` methods expose the
raw ECS underneath them and are the debug tier, not the starting point: a component dump is the
page source, and these four are what the page means.

## studio.snapshot — what is the game doing

Returns `frame`, `elapsed_secs`, and the `sections` the game publishes. A game writes sections
from its own systems through `ResMut<AgentSnapshot>`; nothing is published automatically, because
only the game knows which of ten thousand components matter.

`frame` and `elapsed_secs` are always present, so two snapshots can be compared to tell a paused
game from a stalled one. **A game that reports no sections is not instrumented**, and the right
fix is to publish them, not to fall back to reading components.

## studio.ui — what is on screen, as rows

Returns one row per interface node: `entity`, `parent`, `name`, `text`, `visible`, and a `rect`
of `x`, `y`, `width`, `height` in **physical pixels** — the same space a captured frame uses, so
a rect can be compared with, or clicked in, a screenshot without converting a scale factor.

Read this instead of inferring text from an image. Two traps are worth knowing:

- A node with zero size is omitted; it occupies nothing and has no rect to report.
- A hidden node is **reported with `visible: false`**, not dropped. "Hidden" and "absent" are
  different answers, and collapsing them is how an agent concludes a UI never spawned.
- A tree that is entirely empty usually means layout never ran, not that the UI is missing. In a
  headless app, a node needs `UiTargetCamera` pointing at the camera that renders it; without a
  window there is no default UI camera to inherit.

## studio.click — press a button by its name

```json
{"method": "studio.click", "params": {"name": "start-button"}}
{"method": "studio.click", "params": {"text": "Start"}}
```

Exactly one of `name` (the node's `Name`) or `text` (its exact `Text`), plus an optional `button`
of `primary`, `secondary` or `middle`. Returns the `entity` pressed and the `x`, `y` it was
pressed at, so a report can say which node was hit rather than that a click was sent.

**Never click by coordinates.** `studio.ui` gives rects, and it is tempting to feed one back as a
position; a pixel stops meaning anything the moment the layout changes, and the run then fails
somewhere unrelated to what changed. Address the node by the game's own word for it.

A label matching no node, or **two** nodes, is an error rather than a guess. Two buttons reading
"Start" is ordinary in a menu game — the same word on two screens — and pressing whichever sorted
first silently verifies the wrong screen. Give the node a `Name` when its label is ambiguous.

Hidden and zero-sized nodes are not candidates, so clicking a menu that has not opened yet reports
that nothing matched. That is the honest answer: poll `studio.ui` until the node is there.

**The press lands over two frames**, and the method returns after the first one. Bevy matches a
press against the current frame's hover map and a release against the *previous* frame's, so a
press and release in one frame produce no click at all. Nothing is required of the caller except
the usual rule: poll `studio.snapshot` for the state the press was supposed to change, rather than
assuming it has happened when the method returns.

This needs the game's `agent` feature, which turns on `bevy/ui_picking`. `bevy_ui` on its own
lays out the interface and serves `studio.ui` perfectly well while every press lands on nothing.

## studio.capture and studio.frame — a real frame

`studio.capture` takes an optional `path` and requests a frame. Capture is asynchronous, so it
returns immediately and `studio.frame` reports the result once the renderer has answered — poll
it rather than sleeping.

`studio.frame` returns `path`, `width`, `height`, `distinct` and `blank`. **`blank: true` is a
failure**: the frame holds one distinct pixel value, meaning nothing rendered, whatever the
process exit status said. Treat it as a hard error and investigate the renderer, not the game
logic. `studio.frame` errors rather than returning empty when nothing has been captured, because
an empty answer reads as "the frame is fine".

A headless game renders into an image rather than a window, and the game points `CaptureTarget`
at that image. Asking a headless app for a window screenshot yields nothing.

## Other input goes in as messages, never as resources

For anything that is not a UI press — a key, a gamepad button, a custom message the game reads —
use the built-in `world.write_message`. Bevy clears input **resources** every frame, so a
resource written from outside is gone before any system reads it — silently, with no error.

```json
{"method": "world.write_message",
 "params": {"message": "bevy_window::event::WindowEvent",
            "value": {"MouseButtonInput": {"button": "Left", "state": "Pressed",
                                           "window": 18446744073709551615}}}}
```

An `Entity` crosses the protocol as its **u64 bits**, not as a struct with index and generation.
Sending `{"index": 0, "generation": 1}` is rejected with `invalid type: map, expected u64`.

## The debug tier, and its traps

`rpc.discover` lists every method the running game serves; `world.query`, `world.get_components`,
`world.spawn_entity` and the rest reach the ECS directly. Method names are **dotted** in 0.20 —
the older `bevy/query` spelling is gone with no alias, so any recipe using it fails.

One behaviour matters when stepping a game: a request naming an unknown method aborts processing
for that frame, deferring every message queued behind it. A typo therefore looks like the game
hanging rather than like an error.

## What this is not

Not a test harness. A scenario judged deterministically is what proves behaviour; this is for
looking at a game while it runs, and for the questions a test cannot ask. Nothing here should
become the thing a change is judged by — any check a machine can run in place of a person
playing the game becomes the thing work aims at.
