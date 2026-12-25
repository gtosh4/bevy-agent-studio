---
kind: decision
status: decided
date: 2026-12-26
title: "Gameplay is checked by scripted scenarios judged on a state hash"
tags: [testing, agents, bevy, tooling]
---

# Gameplay is checked by scripted scenarios judged on a state hash

**Decision:** `crates/scenario` runs one scenario per process from a TOML file of steps, and
prints a single verdict marker carrying a hash of the state the game published.
`scripts/test/scenarios.py` runs a directory of them, retries once, and enforces a flake policy
written before the first flake. Conditions read `AgentSnapshot` — the same view an agent reads
over the remote protocol. The feature is off by default in the game template.

**Rationale:**

- Unit tests cannot say whether a game works, and a person cannot review every change an agent
  makes. The technique that closes that gap predates machine learning by a decade: run a scripted
  session deterministically and compare a hash of the resulting state. A determinism break then
  surfaces as a hash difference in an unrelated scenario rather than as a bug report nobody can
  reproduce.
- Asserts catch the bug the author thought of; the hash catches the rest. That is the whole
  argument for paying for determinism.
- **The hash is taken over a dump**, not over the state directly: the published state written one
  line per field, sorted. `expected 9ff6…, got 7a76…` says something changed and nothing about
  what, and the next move is reading the whole scenario by hand. Two dumps diffed name the field,
  and computing the hash from the dump text means the two cannot disagree about what was hashed.
  Borrowed from a real project whose drift instrument pairs every hash with the transcript that
  produced it, for exactly this reason: a per-tick hash says *tick 412*, and *tick 412* is not a
  diagnosis.
- The hash covers only the published snapshot, not the raw world. Hashing the world would change
  every hash whenever any component gained a field, and a hash that is re-blessed routinely is a
  hash nobody reads.
- One description of game state, not two. A test-only description of what the game is doing
  drifts from the agent-facing one, and the drift is invisible until a scenario passes against
  state the game no longer has.

## Three rules the format enforces rather than documents

- **No fixed delays.** `wait_frames`, `delay`, `sleep` and four more are rejected by name at
  load. The documented failure is a test that broke twice — once for a deferred apply, once for
  an animation of unknown length — before the delay was replaced by polling. A delay also has to
  be long to be safe, and then every run pays for it.
- **Timeouts in frames, and time pinned to frames.** The runner sets
  `TimeUpdateStrategy::FixedTimesteps(1)`, so the fixed loop runs exactly once per frame. Left on
  `Automatic`, `Time` advances by however long the frame took, the number of fixed updates per
  frame depends on machine load, and the state hash differs every run. This one line is what
  makes the hash meaningful, and it makes a frame count a unit of simulation rather than of wall
  clock.
- **One step per frame.** A step observes the state the previous frame's `Update` published, so
  an action and the assertion about it are never evaluated against the same stale snapshot.

## The tier ratio and the flake policy

**The tier ratio is written into the skill, not left to judgement:** ten cheap tests per
scenario, and scenarios cover the golden path only. An agent choosing for itself picks the
expensive tier, because a full app looks like better evidence. The studio this comes from runs
about twelve cheap tests per integration test, at 0.1 s against 20 s each, and sends every
failure path one tier down.

**The flake policy has teeth, because the usual death of such a suite is disablement, not
failure.** `scenarios/flakes.toml` carries an owner, an open date and an expiry per entry. Past
the expiry the entry itself fails the run, whether or not the scenario passed: fix it or delete
it. A stale entry naming a missing scenario fails too. A quarantined scenario that passes is a
warning only — an improvement over expectations must never break a build. A scenario with no
`expected_hash` also fails until blessed, since an unpinned hash is a check that never checks.

## Verified

`just scenarios` runs two scenarios against `fixtures/scenario`, a fixed-timestep
game small enough to read. The same hash came back on three consecutive runs
(`a147d7d0bd82d5f4`), and each fault changes exactly what it should:

| Run | Result |
|---|---|
| no faults, ×3 | `ok … frames=11 hash=a147d7d0bd82d5f4` |
| `--fault duplicate_input` | `fail step=2 reason=assert` — one crafted unit became two |
| `--fault late_action` | `ok … frames=11` — unchanged, as a correct game should be |
| `--fault double_fixed_update` | `fail reason=hash-mismatch hash=8f25189e22a7bd57` — the tripwire firing |
| `--fault brownout` | `ok … frames=15` — the game's own fault, slower but not wrong |
| `--fault brownuot` | `fail reason=unknown-action` — an unregistered fault is a typo, not a no-op |

38 unit tests cover the parts a fixture run cannot force: 17 in the crate (predicate kinds,
every refused key, hash canonicalisation) and 21 in the driver (marker beats exit status, no
marker is a failure, retry turns a flake into `FLAKY`, an expired entry fails an all-green run,
`--bless` rewrites one line and leaves comments intact).

## Bevy facts corrected against the sources

`ExecutorKind` does not exist in Bevy 0.20 — the executor is set with
`Schedule::set_executor(SingleThreadedExecutor::default())`. `ScheduleBuildSettings::shuffle_seed`
is behind `bevy_ecs`'s `debug` feature, reached through `bevy/debug`, so the crate enables it
unconditionally. `App::configure_schedules` is documented as applying only to schedules that
already exist, which is why the runner applies it in `Plugin::finish` rather than `build`.

`ambiguity_detection` is raised from its silent default to `Warn`. Engine-internal ambiguities
are reported alongside the game's own; the ones that matter name the game's systems.

Known-latent: the runner judges only what the game publishes, so an unobserved subsystem is
invisible to it. That is a property of any semantic snapshot and the alternative — hashing the
world — is worse. The honest mitigation is to publish a section whenever state becomes worth
asking about, which the template's `observed.rs` says in the one place an author will read it.

The runner supplies no vocabulary of its own: it knows steps, frames, seeds and a hash, and
nothing about health, score, inventories or players. The fixture happens to be a production line
because a fixture needs some domain; a condition names a section the game published and an action
names a system the game registered, so a scenario for any other kind of game is a different
vocabulary in the same three verbs. The skill says this before it shows the file format, because
an example is the thing that gets copied.
