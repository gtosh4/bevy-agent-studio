---
kind: task
status: proposed
track: gameplay
docs:
  - "*Doors* in `lifts.md`"
---

# Doors yield to a pending call

## Goal

The doors shut on a fixed timer, so a player who calls the car while standing in it
watches the doors close and immediately reopen. The timer should yield to a pending
call.

## Acceptance

With a call pending for the floor the car is standing at, the doors stay open. With no
such call, they shut on the existing timer and nothing about that path changes.
