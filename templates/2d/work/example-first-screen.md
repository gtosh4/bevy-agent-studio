---
kind: task
status: proposed
track: gameplay
docs:
  - "*Premise* in `design.md`"
---

# Replace the title screen with the first real one

Delete this file once real work exists; it is a shape example, and closing an item means
deleting it.

## Goal

The scaffold ships a title screen with one button so that the input path, the snapshot and the
scenario tier are all exercised on the first run. It is not a screen anyone wants. The first real
screen replaces it and keeps the three conventions that make the rest cheap.

## Acceptance

- Every interactive node carries a `Name`, so `studio.click` can address it by something more
  stable than its visible text.
- A click writes a message and mutates nothing; what a press *means* lives in `UpdateSet::Input`.
- One scenario drives the screen through its registered actions and asserts the state it changed,
  with no renderer in the loop.
