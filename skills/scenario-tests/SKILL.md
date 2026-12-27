---
name: scenario-tests
description: Write and run scripted gameplay scenarios judged by a state hash. Use when a gameplay change needs proving, when asked whether the game still works, when a scenario fails or is flaky, when a state hash needs re-blessing, when two systems have no order between them, and before adding a test at the expensive tier. Covers the step grammar, why fixed delays are refused, the three tiers and their ratio, fault injection, seeds, schedule ambiguities, and the flake policy.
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

## Your game supplies the vocabulary; the runner supplies none

**There are no built-in nouns.** The runner knows about steps, frames, seeds and a hash. It knows
nothing about health, score, inventories, levels or players, and it never will — a condition
names a section *this game* published, and an action names a system *this game* registered.
Before writing a scenario, write those two things:

```rust
// 1. Publish what is worth asking about. Nothing is published automatically:
//    the engine cannot know which of ten thousand components matter.
fn publish(line: Res<Line>, mut snapshot: ResMut<AgentSnapshot>) {
    snapshot.set("output", json!({"count": line.produced}));
    snapshot.set("phase", json!(line.phase));
}

// 2. Name what the game can be told to do.
app.add_scenario_action("start_line", start_line);
```

Taking the dependency costs no renderer:

```toml
scenario = { path = ".toolkit/crates/scenario" }
# Only if the game also serves the snapshot to an agent over the protocol.
agent_view = { path = ".toolkit/crates/agent_view" }
```

`scenario` pulls `agent_view` with its `remote` feature **off**, so a headless simulation crate
links no `bevy_render`, `bevy_ui` or `bevy_remote`. A project whose dependency rules forbid the
renderer below its client line can therefore be scenario-judged; one that wants the protocol too
turns the feature on where it belongs, and cargo unifies them.

A scenario then reads in the game's own terms, whatever those are:

| A game about | A condition | An action |
|---|---|---|
| production and logistics | `output.count > 0`, `power.satisfied == true` | `start_line`, `queue_batch` |
| exploration | `region.discovered == 3` | `travel_to_beacon` |
| a puzzle | `board.solved == true` | `apply_move` |
| narrative | `scene.id == "ch2-arrival"` | `advance_dialogue` |
| a simulation of anything | `economy.inflation < 0.1` | `advance_quarter` |

The examples in this repository use a production line because the fixture needed *some* domain.
Nothing in the runner is specialised to it, and a scenario written for a different kind of game
is a different vocabulary in the same three verbs.

## The file

```toml
name = "line-produces"       # must equal the file name
seed = 7                     # reproduces the run; a failure reports it
expected_hash = "a147d7d0bd82d5f4"

[[step]]
until = "phase == \"Running\""

[[step]]
do = "craft_one"

[[step]]
assert = "output.count == 1"
```

Three verbs, one per step. `until` polls every frame until the condition holds; `do` runs a named
action the game registered; `assert` requires the condition now and fails otherwise.

Conditions read the published snapshot — the same view an agent reads over the remote protocol.
The grammar is `<path> <op> <value>` or `<path> exists`, with `== != < <= > >=`; a path indexes
objects and arrays alike (`batch.2`, `output.count`). There are no boolean operators: two
conditions are two steps, which also reports *which one* timed out.

A path that does not resolve is **false, not an error** — waiting for a section the game has not
published yet is the normal state of an `until`. A path that resolves to the wrong *kind* of
value is an error: `phase < 50` is a mistake in the scenario, and answering "false" would hide it
until the step timed out blaming the game.

### There is no way to wait a fixed number of frames

`wait_frames`, `delay`, `sleep` and friends are rejected by name, at load. A fixed delay encodes
an implementation detail, so it breaks when that detail changes, and a delay long enough to be
safe wastes the build farm on every run. `timeout_frames` is a **bound**, not a wait: the step
ends on the frame its condition holds.

Frames, not seconds, because a frame count is the same on a loaded build machine as on a
workstation. The runner pins `TimeUpdateStrategy::FixedTimesteps(1)`, so one frame is exactly one
fixed update and a timeout means a fixed quantity of simulation.

## Two failure modes that come from the declarations

A scenario that waits forever on a section nobody publishes is the first one, and it looks like a
game that hung. Publish every frame rather than on change: a condition polling a section written
only sometimes waits on a value that may never arrive.

The second is an action named but not registered. That one fails **before the first frame**, not
minutes into the run, and the message names the action.

A scenario says `do = "start_line"`, not a key binding, so it keeps working when the binding
changes and reads as what it means.

Use `ResMut<scenario::Rng>` wherever the game needs randomness. A game that reaches for an
ambient generator still runs, but then its failure report carries a seed that reproduces nothing.

## The hash is the part that catches what nobody predicted

Asserts catch the bug the author thought of. The hash of the published state catches the rest,
including the class this whole arrangement exists for: a change that quietly makes the simulation
non-deterministic shows up as a hash difference in some unrelated scenario.

- A hash mismatch is a **question**, not a verdict: either the logic changed on purpose, or
  determinism broke. Read the diff before deciding — and there is a diff to read.
- Re-bless deliberately, with `just scenarios --bless`, and only once you know which it was.
- A scenario with no `expected_hash` **fails** the run until it is blessed. An unpinned hash is a
  check that never checks anything.

The hash is taken over a **dump**: the published state, one line per field, sorted.

```
batch = []
line.running = true
output.count = 2
phase = "Running"
```

`<name>.state` beside the scenario is the blessed baseline; a failing run writes
`<name>.state.actual` and the driver prints the difference, so the report names the field:

```
-output.count = 2
+output.count = 3
```

Because the hash is computed from that text, the two cannot disagree about what was hashed.
`--bless` moves the dump and rewrites the hash together; a baseline that disagreed with its
pinned hash would show a diff with no difference in it.

## Faults find what the happy path cannot

```bash
just scenarios --only line-produces -- --fault duplicate_input
```

| Fault | What it simulates |
|---|---|
| `duplicate_input` | every action fires twice — a held key, a doubled network message |
| `late_action` | each action is deferred one to three frames, seeded |
| `double_fixed_update` | the fixed loop runs twice in a frame, as a frame-rate spike does |

A game registers its own with `app.register_fault("late_asset_load")` and reads
`Res<Faults>::enabled`. A fault name nobody registered is rejected as a typo rather than silently
doing nothing, because a fault that does nothing turns a negative result into a false negative.

`double_fixed_update` runs **`FixedMain`**, which is what Bevy's own fixed loop runs — not the
`FixedUpdate` schedule alone. That matters if the game keeps its tick counter or its per-tick
buffer swaps in `FixedFirst` or `FixedLast`, as a hand-stepped simulation often does: a fault that
ran only the middle schedule would re-run an already-drained queue, change nothing, and report
that the game survived a doubled step it was never given.

`shuffle = true` in a scenario randomises system order within the declared constraints, and
switches `Update` and `FixedUpdate` to the single-threaded executor so a failure is reproducible.
A scenario that only passes unshuffled has ordering constraints that are correct by accident.

## `ambiguities=N` is the schedule telling you it is under-specified

Every verdict carries it:

```
ok name=line-produces seed=7 frames=11 faults=none ambiguities=2 hash=46eae3c0026385c4
  ambiguity First :: game::combat::apply_damage and game::ui::show_hp both touch game::Hp
```

A pair of systems with conflicting access and no ordering between them runs in whatever order the
executor picks. The game is then **correct by luck**, and the luck changes when an unrelated
system is added, when a machine has a different core count, or when CI runs it instead of a
workstation. It is the documented reason a state hash might not be reproducible, which is why it
is printed next to the hash rather than left in the startup log where Bevy puts it.

Fix it by saying what you meant — `.chain()`, `.before()`, `.after()`, or an `in_set` that the
composition root already orders. Reach for `.ambiguous_with()` only when the order genuinely does
not matter, and say why in a comment; it is a claim, not a silencer.

A pair where both systems belong to the engine is not reported: it cannot be fixed from the game
and is the same on every Bevy project. One engine system and one of yours **is** reported, and is
real — a system racing the UI's or the time system's is a bug the game owns.

```bash
just scenarios -- --max-ambiguities 0    # a gate, once the count is zero
```

Nothing fails on the count by default. A project adopting this mid-flight has a handful on day
one, and a check that turns the whole suite red is a check that gets switched off in the same
hour. Pin today's number with `--max-ambiguities`, then walk it down.

## When a scenario fails

The failure line carries everything needed to reproduce it:

```
SCENARIO fail name=line-produces seed=7 step=2 reason=assert faults=duplicate_input
  `output.count == 1` is false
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
