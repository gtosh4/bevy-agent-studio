---
owns: [lifts, call-queue]
area: systems
status: living
---

# Lifts

A car serves one shaft. It is idle, rising, falling, or holding at a floor with its
doors open, and nothing else.

## The call queue

A call names a floor and a direction. Calls are served in the order the car meets
them on its current sweep, not in the order they arrived: a car already rising past
the third floor answers a fourth-floor call before a second-floor one placed earlier.

## Doors

The doors open when the car arrives at a floor it was called to and shut on a timer.
The timer is a fixed duration and does not consider anything else happening in the
building.
