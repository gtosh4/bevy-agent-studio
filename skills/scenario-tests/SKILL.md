---
name: scenario-tests
description: Write and run scripted gameplay scenarios judged by a state hash. Use when a gameplay change needs proving, when asked whether the game still works, when a scenario fails or is flaky, when a state hash needs re-blessing, and before adding a test at the expensive tier. Covers the step grammar, why fixed delays are refused, the three tiers and their ratio, fault injection, seeds, and the flake policy.
---

# Scenario tests

A scenario is a short scripted play session, run deterministically, judged by a hash of the state
the game published. Unit tests cannot say whether a game works; a person cannot review every
change an agent makes. This is what closes that gap.

```bash
just scenarios                  # run them all, with the flake policy applied
just scenarios --only takes-damage
just scenarios --bless          # pin the hash of a scenario whose logic changed on purpose
just scenario-test              # unit tests for the runner itself
```

## Pick the tier before writing anything

**Write ten cheap tests for every scenario.** The ratio is stated here because an agent left to
choose defaults to the expensive tier: a full app looks more real, and feels like better evidence.
It is not — it is a slower, flakier way to learn the same thing. The studio this ratio comes from
runs about twelve cheap tests per integration test, at 0.1 s against 20 s each.

| Tier | What it is | Use it for |
|---|---|---|
| Plain | functions on components; no ECS | arithmetic, state machines, anything pure |
| System | `World` + `run_system_once`, or a `Schedule` you run yourself | one system's effect on a world; ordering, `Local`s, change detection |
| Scenario | the whole app, this runner | the golden path of a feature, end to end |

**A scenario covers the success path only.** Every failure case, edge case and error path belongs
one tier down, where it costs a hundredth as much and cannot flake.

## The file

```toml
name = "takes-damage"        # must equal the file name
seed = 7                     # reproduces the run; a failure reports it
expected_hash = "9ff6b30f790c60f0"

[[step]]
until = "phase == \"Playing\""

[[step]]
do = "hit"

[[step]]
assert = "score.value == 1"
```

Three verbs, one per step. `until` polls every frame until the condition holds; `do` runs a named
action the game registered; `assert` requires the condition now and fails otherwise.

Conditions read the published snapshot — the same view an agent reads over the remote protocol.
The grammar is `<path> <op> <value>` or `<path> exists`, with `== != < <= > >=`; a path indexes
objects and arrays alike (`wave.2`, `player.health`). There are no boolean operators: two
conditions are two steps, which also reports *which one* timed out.

A path that does not resolve is **false, not an error** — waiting for a section the game has not
published yet is the normal state of an `until`. A path that resolves to the wrong *kind* of
value is an error: `player.name < 50` is a mistake in the scenario, and answering "false" would
hide it until the step timed out blaming the game.

### There is no way to wait a fixed number of frames

`wait_frames`, `delay`, `sleep` and friends are rejected by name, at load. A fixed delay encodes
an implementation detail, so it breaks when that detail changes, and a delay long enough to be
safe wastes the build farm on every run. `timeout_frames` is a **bound**, not a wait: the step
ends on the frame its condition holds.

Frames, not seconds, because a frame count is the same on a loaded build machine as on a
workstation. The runner pins `TimeUpdateStrategy::FixedTimesteps(1)`, so one frame is exactly one
fixed update and a timeout means a fixed quantity of simulation.

## The game must declare two things

Conditions read what the game publishes into `AgentSnapshot`; nothing is published automatically.
A scenario that waits forever on a section nobody writes is almost always this.

Actions are registered systems:

```rust
app.add_scenario_action("hit", hit);   // fn hit(mut game: ResMut<Game>)
```

A scenario says `do = "hit"`, not a key binding, so it keeps working when the binding changes and
reads as what it means. An unknown action name fails **before the first frame**, not when the
step is reached.

Use `ResMut<scenario::Rng>` wherever the game needs randomness. A game that reaches for an
ambient generator still runs, but then its failure report carries a seed that reproduces nothing.

## The hash is the part that catches what nobody predicted

Asserts catch the bug the author thought of. The hash of the published state catches the rest,
including the class this whole arrangement exists for: a change that quietly makes the simulation
non-deterministic shows up as a hash difference in some unrelated scenario.

- A hash mismatch is a **question**, not a verdict: either the logic changed on purpose, or
  determinism broke. Read the diff before deciding.
- Re-bless deliberately, with `just scenarios --bless`, and only once you know which it was.
- A scenario with no `expected_hash` **fails** the run until it is blessed. An unpinned hash is a
  check that never checks anything.

## Faults find what the happy path cannot

```bash
just scenarios --only takes-damage -- --fault duplicate_input
```

| Fault | What it simulates |
|---|---|
| `duplicate_input` | every action fires twice — a held key, a doubled network message |
| `late_action` | each action is deferred one to three frames, seeded |
| `double_fixed_update` | `FixedUpdate` runs twice in a frame, as a frame-rate spike does |

A game registers its own with `app.register_fault("late_asset_load")` and reads
`Res<Faults>::enabled`. A fault name nobody registered is rejected as a typo rather than silently
doing nothing, because a fault that does nothing turns a negative result into a false negative.

`shuffle = true` in a scenario randomises system order within the declared constraints, and
switches `Update` and `FixedUpdate` to the single-threaded executor so a failure is reproducible.
A scenario that only passes unshuffled has ordering constraints that are correct by accident.

## When a scenario fails

The failure line carries everything needed to reproduce it:

```
SCENARIO fail name=takes-damage seed=7 step=2 reason=assert faults=duplicate_input
  `score.value == 1` is false
```

Re-run that one scenario with that seed and those faults. `reason` is one of `timeout`, `assert`,
`hash-mismatch`, `unknown-action`, `load-error`, `no-marker`.

**The exit status is not the verdict.** A Bevy process on this stack can take a signal in driver
teardown after a clean exit, so the marker line is the answer and the absence of one is a failure.

## Flakes have a policy, and it has teeth

A scenario suite does not die of failures; it dies of disablement. The policy is in
`scenarios/flakes.toml` and the driver enforces it: retry once, report `FLAKY` rather than `ok`,
quarantine by entry, and **fail the run once an entry expires**. The choice at that point is to
fix the scenario or delete it — if nobody will prioritise fixing it, what it tested was not
important enough to keep. A stale entry naming a scenario that no longer exists fails the run
too; a quarantined scenario that passes is only a warning, because an improvement over
expectations must never break a build.

Never silence a scenario by deleting its assertions or widening its conditions. Quarantine it
with an owner and a date, which is visible, or delete it, which is honest.
