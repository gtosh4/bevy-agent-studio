---
kind: task
status: proposed
track: gameplay
---

# Lift doors hold open while a call is pending

## Goal

The doors shut on a fixed timer, so a player who calls the lift while standing in it
watches the doors close and reopen. The timer should yield to a pending call.

## Acceptance

With a call pending, the doors stay open. With no call pending, they shut on the
existing timer and nothing about that path changes.
