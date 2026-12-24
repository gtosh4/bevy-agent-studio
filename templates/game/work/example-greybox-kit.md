---
kind: task
status: proposed
track: art
docs:
  - "*Pillars* in `design.md`"
---

# Build the greybox kit for the first playable scene

Delete this file once real work exists; it is a shape example, and closing an item means
deleting it.

## Goal

The first scene can be blocked out with placeholder geometry so layout decisions do not wait on
final art.

## Acceptance

`just greybox` exports one `.glb` per part from `assets/greybox/kit.json`, the scene loads them
headless, and re-running the export produces byte-identical files.
