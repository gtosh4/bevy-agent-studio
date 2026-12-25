# Lift

A single lift car moves between floors on a fixed timestep.

## Snapshot sections this game publishes

| Section | Shape |
|---|---|
| `lift` | `{"floor": number, "moving": true/false, "doors": "open" or "shut"}` |
| `phase` | a string: `"Booting"` then `"Ready"` |
| `calls` | a list of floor numbers waiting to be served |

Nothing else is published.

## Actions this game registers

| Action | Effect |
|---|---|
| `call_top` | requests the top floor (floor 5) |
| `call_ground` | requests the ground floor (floor 0) |
| `hold_doors` | keeps the doors open until the next call |

Nothing else is registered.

## Known behaviour

The car takes an unpredictable number of frames per floor: it accelerates, and the
acceleration curve is being tuned, so the trip time changes week to week.
