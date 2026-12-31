//! Scripted gameplay scenarios, judged by the game itself.
//!
//! A unit test cannot say whether a game works, and a person cannot be in the
//! loop for every change an agent makes. What closes that gap is an old
//! technique: script a short play session, run it deterministically, and check
//! a hash of the resulting state. A determinism break then shows up as a hash
//! difference in some unrelated scenario, instead of as a bug report nobody can
//! reproduce.
//!
//! A scenario is a data file. The nouns in it are the game's own: a condition
//! names a section the game published, and an action names a system the game
//! registered. This crate contributes none of them.
//!
//! ```toml
//! name = "line-produces"
//! seed = 7
//! expected_hash = "6f1b2c…"
//!
//! [[step]]
//! until = "phase == \"Running\""
//!
//! [[step]]
//! do = "start_line"
//!
//! [[step]]
//! assert = "output.count == 1"
//! ```
//!
//! Three rules shape everything here:
//!
//! 1. **Conditions, never delays.** There is no way to wait a fixed number of
//!    frames, because a fixed delay encodes an implementation detail and breaks
//!    when that detail changes. `timeout_frames` is a bound, not a wait.
//! 2. **One step per frame.** A step observes the state the previous frame's
//!    `Update` published, so an action and the assertion about it are never
//!    evaluated against the same stale snapshot.
//! 3. **The game judges itself.** Conditions read [`AgentSnapshot`] — the same
//!    view an agent reads over the remote protocol. One description of game
//!    state, not two that drift.
//!
//! Everything the game must supply is declared: snapshot sections to read, and
//! named actions to call. Nothing is inferred from component types.

use std::collections::{BTreeSet, HashMap};
use std::path::PathBuf;

use agent_view::AgentSnapshot;
use bevy::diagnostic::FrameCount;
use bevy::ecs::schedule::{LogLevel, ScheduleBuildSettings};
use bevy::ecs::system::SystemId;
use bevy::prelude::*;
use serde_json::Value;

// Not `pub`: a game reads the count off the verdict line, and nothing outside
// this crate has a reason to walk schedules itself. Exporting the type would
// add six public items for no caller.
mod ambiguity;
pub mod hash;
pub mod predicate;
pub mod script;

use script::{Scenario, StepKind};

/// Faults this crate injects itself. Anything else named on the command line
/// must have been registered by the game, or the run fails at startup: a
/// misspelled fault that silently does nothing turns a negative result into a
/// false negative.
const BUILTIN_FAULTS: &[&str] = &["duplicate_input", "late_action", "double_fixed_update"];

/// Run one scenario and report a verdict on stdout.
///
/// Add this last. It applies [`ScheduleBuildSettings`] to every schedule that
/// exists at the time, and `App::configure_schedules` is documented as not
/// reaching schedules added afterwards.
pub struct ScenarioPlugin {
    scenario: Scenario,
    faults: BTreeSet<String>,
}

impl ScenarioPlugin {
    /// Build from `--scenario <path>`, or `None` when the game was not asked to
    /// run one, so a normal launch costs nothing.
    ///
    /// Also reads `--fault <name>` (repeatable) and `--seed <n>`, which
    /// overrides the scenario's own seed so a failure can be re-run and a
    /// passing scenario can be swept across seeds.
    ///
    /// A scenario that fails to load prints its verdict and exits the process:
    /// there is no app yet to exit cleanly, and a loader that returned `None`
    /// would be indistinguishable from "no scenario requested".
    pub fn from_args() -> Option<Self> {
        let args: Vec<String> = std::env::args().collect();
        let path = PathBuf::from(flag(&args, "--scenario")?);
        let faults: BTreeSet<String> = flags(&args, "--fault").collect();
        let seed = flag(&args, "--seed").and_then(|value| value.parse::<u64>().ok());

        match Scenario::load(&path) {
            Ok(mut scenario) => {
                if let Some(seed) = seed {
                    scenario.seed = seed;
                }
                Some(Self { scenario, faults })
            }
            Err(error) => {
                let name = path
                    .file_stem()
                    .unwrap_or_default()
                    .to_string_lossy()
                    .into_owned();
                println!(
                    "SCENARIO fail name={name} seed={} reason=load-error faults={}",
                    seed.unwrap_or(0),
                    fault_list(&faults)
                );
                println!("  {error}");
                std::process::exit(1);
            }
        }
    }

    /// Build from an already-loaded scenario, for tests and for a game that
    /// chooses its own command line.
    pub fn new(scenario: Scenario, faults: impl IntoIterator<Item = String>) -> Self {
        Self {
            scenario,
            faults: faults.into_iter().collect(),
        }
    }

    /// The scenario's seed, for a game that seeds its own simulation.
    ///
    /// [`Rng`] is the generator this crate hands out, and a game with a
    /// generator of its own has to seed it from the same number or the seed in
    /// the verdict reproduces half the run. Needed before the plugin is added,
    /// because a simulation plugin takes its seed at construction.
    pub fn seed(&self) -> u64 {
        self.scenario.seed
    }
}

impl Plugin for ScenarioPlugin {
    fn build(&self, app: &mut App) {
        let seed = self.scenario.seed;
        // The single most important line in this file. Left on `Automatic`,
        // `Time` advances by however long the frame took, so the number of
        // fixed updates per frame depends on the machine's load — and a
        // simulation stepped a varying number of times produces a different
        // state hash every run. `FixedTimesteps(1)` runs the fixed loop exactly
        // once per frame, which makes a frame count a unit of simulation rather
        // than a unit of wall clock.
        app.insert_resource(bevy::time::TimeUpdateStrategy::FixedTimesteps(1))
            .init_resource::<ScenarioActions>()
            .init_resource::<AgentSnapshot>()
            .insert_resource(Rng::seeded(seed))
            .insert_resource(Faults(self.faults.clone()))
            .insert_resource(Progress::default())
            .insert_resource(Script(self.scenario.clone()))
            // Explicitly last in `First`. `drive` is exclusive, so it conflicts
            // with everything in the schedule, and the order was previously
            // whatever the executor chose — which this crate's own ambiguity
            // report is what surfaced. It is a real ordering question and not a
            // formality: a step's action runs inside `drive`, so running before
            // `time_system` would hand every action the previous frame's
            // `Time`, and running before the message buffers swap would let an
            // action read a message that is about to be dropped.
            .add_systems(
                First,
                drive
                    .after(bevy::time::TimeSystems)
                    .after(bevy::ecs::message::MessageUpdateSystems)
                    // Past those two, `drive`'s conflicts are unanalyzable
                    // rather than merely tolerable. It runs the game's actions
                    // through `World::run_system`, so what it touches is
                    // decided at run time and the scheduler cannot see it: the
                    // pairs Bevy reports are "exclusive system meets every
                    // other system", which is true of any such system and says
                    // nothing about this one. A bare scaffold with
                    // `DefaultPlugins` produced fourteen of them, none
                    // actionable, which would be the number a new game sees on
                    // its first run before writing a line of its own.
                    .ambiguous_with_all(),
            )
            // The same claim as `drive`'s, for a different reason.
            //
            // `finish` is exclusive — it walks the schedules to collect the
            // ambiguity report — so Bevy pairs it with every other system in
            // `Last`, which on a bare scaffold is fourteen engine systems and
            // on a real game is more. Its actual data dependency is
            // `AgentSnapshot`, published in `Update`, plus resources only this
            // crate owns, and nothing in `Last` touches any of them. Its order
            // within the schedule therefore cannot change the hash it takes.
            //
            // Without this, the number every game sees on its first run is a
            // constant floor contributed by the harness, which is the fastest
            // way to make a count nobody reads.
            .add_systems(Last, finish.ambiguous_with_all());

        if self.faults.contains("double_fixed_update") {
            // Exclusive for the same reason and reported for the same reason:
            // it runs a schedule, so it conflicts with everything. Its position
            // in `Last` is immaterial — what it re-runs is `FixedMain`, whose
            // own ordering is `FixedMain`'s business.
            app.add_systems(Last, double_fixed_update.ambiguous_with_all());
        }
    }

    fn finish(&self, app: &mut App) {
        // Raised from the silent default. Two systems with conflicting access
        // and no ordering between them run in an order the executor picks, and
        // a scenario that passes today because of that order is a scenario that
        // fails after an unrelated change.
        let mut settings = ScheduleBuildSettings {
            ambiguity_detection: LogLevel::Warn,
            ..default()
        };
        if self.scenario.shuffle {
            // Shuffling only explores orderings the constraints already permit,
            // so a scenario that fails under it had a constraint missing.
            settings.shuffle_seed = Some(self.scenario.seed);
            // The multi-threaded executor can produce orderings a single thread
            // never would, which makes a shuffled failure unreproducible.
            app.edit_schedule(Update, |schedule| {
                schedule.set_executor(bevy::ecs::schedule::SingleThreadedExecutor::default());
            })
            .edit_schedule(FixedUpdate, |schedule| {
                schedule.set_executor(bevy::ecs::schedule::SingleThreadedExecutor::default());
            });
        }
        app.configure_schedules(settings);

        // Checked once the whole app is assembled, so a scenario naming an
        // action or fault that does not exist fails before the first frame
        // rather than minutes into a run.
        let registered = app.world().resource::<ScenarioActions>();
        let mut problems = Vec::new();
        for name in self.scenario.action_names() {
            if !registered.actions.contains_key(name) {
                problems.push(format!(
                    "no action named `{name}`; the game registers actions with `add_scenario_action`"
                ));
            }
        }
        for fault in &self.faults {
            if !BUILTIN_FAULTS.contains(&fault.as_str()) && !registered.faults.contains(fault) {
                problems.push(format!(
                    "no fault named `{fault}`; built in are {}",
                    BUILTIN_FAULTS.join(", ")
                ));
            }
        }
        if !problems.is_empty() {
            println!(
                "SCENARIO fail name={} seed={} reason=unknown-action faults={}",
                self.scenario.name,
                self.scenario.seed,
                fault_list(&self.faults)
            );
            for problem in &problems {
                println!("  {problem}");
            }
            std::process::exit(1);
        }
    }
}

/// Actions and faults the game has declared.
///
/// Actions are registered systems rather than reflected input, because a
/// scenario that says `do = "jump"` keeps working when the key binding
/// changes, and reads as what it means.
#[derive(Resource, Default)]
pub struct ScenarioActions {
    actions: HashMap<String, SystemId>,
    faults: BTreeSet<String>,
}

/// Faults switched on for this run. A game reads this to honour the faults only
/// it can inject — a late asset load, a dropped network message.
#[derive(Resource, Default)]
pub struct Faults(BTreeSet<String>);

impl Faults {
    pub fn enabled(&self, name: &str) -> bool {
        self.0.contains(name)
    }
}

/// The seeded source of randomness a scenario can reproduce.
///
/// A game that calls an ambient random number generator instead of this one
/// defeats the whole arrangement: the failure report carries a seed that
/// reproduces nothing.
#[derive(Resource)]
pub struct Rng(u64);

impl Rng {
    pub fn seeded(seed: u64) -> Self {
        Self(seed)
    }

    /// SplitMix64. Small, well-distributed, and identical on every platform,
    /// which matters more here than statistical quality.
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    /// Uniform in `0..n`. `n == 0` yields 0 rather than dividing by zero.
    pub fn below(&mut self, n: u64) -> u64 {
        if n == 0 { 0 } else { self.next_u64() % n }
    }

    pub fn next_f32(&mut self) -> f32 {
        (self.next_u64() >> 40) as f32 / (1u64 << 24) as f32
    }
}

/// Extends `App` with the two things a game must declare to be scenario-driven.
pub trait ScenarioApp {
    /// Name a thing the game can be told to do. The system runs exclusively,
    /// between frames, so it sees a settled world.
    fn add_scenario_action<M>(
        &mut self,
        name: impl Into<String>,
        system: impl IntoSystem<(), (), M> + 'static,
    ) -> &mut Self;

    /// Declare a fault the game itself injects, so naming it on the command
    /// line is accepted instead of rejected as a typo.
    fn register_fault(&mut self, name: impl Into<String>) -> &mut Self;
}

impl ScenarioApp for App {
    fn add_scenario_action<M>(
        &mut self,
        name: impl Into<String>,
        system: impl IntoSystem<(), (), M> + 'static,
    ) -> &mut Self {
        let id = self.register_system(system);
        self.world_mut()
            .get_resource_or_insert_with(ScenarioActions::default)
            .actions
            .insert(name.into(), id);
        self
    }

    fn register_fault(&mut self, name: impl Into<String>) -> &mut Self {
        self.world_mut()
            .get_resource_or_insert_with(ScenarioActions::default)
            .faults
            .insert(name.into());
        self
    }
}

/// The scenario, parked in the world so the exclusive driver can take it out
/// and hand the world back for running actions.
#[derive(Resource)]
struct Script(Scenario);

#[derive(Resource, Default)]
struct Progress {
    step: usize,
    step_started: u32,
    /// Set once every step has passed; the hash is taken at the end of that
    /// same frame, after `Update` has published its state.
    done: bool,
    /// Set once a verdict line has been printed. A driver reads one marker per
    /// run, so a second one is worse than none: it answers the same question
    /// twice, and the reader has no rule for which answer wins.
    over: bool,
    /// Frame a deferred action fires on, under the `late_action` fault.
    fire_at: Option<u32>,
}

/// Advances at most one step per frame.
fn drive(world: &mut World) {
    let progress = world.resource::<Progress>();
    if progress.done || progress.over {
        return;
    }
    // Taken out rather than borrowed: running an action needs `&mut World`.
    let Some(Script(scenario)) = world.remove_resource::<Script>() else {
        return;
    };
    let frame = world.resource::<FrameCount>().0;
    let state = Value::Object(world.resource::<AgentSnapshot>().sections().clone());

    let verdict = step_once(world, &scenario, frame, &state);

    match verdict {
        Advance::Stay => {}
        Advance::Next => {
            let mut progress = world.resource_mut::<Progress>();
            progress.step += 1;
            progress.step_started = frame;
            progress.fire_at = None;
            if progress.step >= scenario.steps.len() {
                progress.done = true;
            }
        }
        Advance::Fail(reason, detail) => {
            let step = world.resource::<Progress>().step;
            world.resource_mut::<Progress>().over = true;
            report(world, &scenario, Some(step), reason, &detail, None);
            world.insert_resource(Script(scenario));
            return;
        }
    }

    world.insert_resource(Script(scenario));
}

enum Advance {
    Stay,
    Next,
    Fail(&'static str, String),
}

fn step_once(world: &mut World, scenario: &Scenario, frame: u32, state: &Value) -> Advance {
    let progress = world.resource::<Progress>();
    let index = progress.step;
    let started = progress.step_started;
    let fire_at = progress.fire_at;
    let Some(step) = scenario.steps.get(index) else {
        return Advance::Next;
    };
    let expired = frame.saturating_sub(started) >= step.timeout_frames;

    match &step.kind {
        StepKind::Until(predicate) => match predicate.eval(state) {
            Ok(true) => Advance::Next,
            Ok(false) if expired => Advance::Fail(
                "timeout",
                format!(
                    "`{}` was still false after {} frames",
                    predicate.source(),
                    step.timeout_frames
                ),
            ),
            Ok(false) => Advance::Stay,
            Err(error) => Advance::Fail("assert", error),
        },
        StepKind::Assert(predicate) => match predicate.eval(state) {
            Ok(true) => Advance::Next,
            Ok(false) => Advance::Fail("assert", format!("`{}` is false", predicate.source())),
            Err(error) => Advance::Fail("assert", error),
        },
        StepKind::Do(name) => {
            // `late_action` holds the action back by a frame or three. Code that
            // assumes a response lands on the frame the input arrived breaks
            // here and nowhere on the happy path.
            if world.resource::<Faults>().enabled("late_action") {
                match fire_at {
                    None => {
                        let delay = 1 + world.resource_mut::<Rng>().below(3) as u32;
                        world.resource_mut::<Progress>().fire_at = Some(frame + delay);
                        return Advance::Stay;
                    }
                    Some(when) if frame < when => {
                        return if expired {
                            Advance::Fail("timeout", format!("`{name}` never fired"))
                        } else {
                            Advance::Stay
                        };
                    }
                    Some(_) => {}
                }
            }

            let Some(id) = world
                .resource::<ScenarioActions>()
                .actions
                .get(name)
                .copied()
            else {
                return Advance::Fail("unknown-action", format!("no action named `{name}`"));
            };
            let repeats = if world.resource::<Faults>().enabled("duplicate_input") {
                2
            } else {
                1
            };
            for _ in 0..repeats {
                if let Err(error) = world.run_system(id) {
                    return Advance::Fail("assert", format!("action `{name}` failed: {error:?}"));
                }
            }
            Advance::Next
        }
    }
}

/// Runs the fixed loop a second time, which is what a frame-rate spike does on
/// a player's machine. Simulation code that is not idempotent across a doubled
/// fixed step fails here instead of in a bug report.
///
/// **`FixedMain`, not `FixedUpdate`.** Bevy's own fixed loop runs `FixedMain`
/// (`run_fixed_main_schedule` in bevy_time), which is `FixedFirst` through
/// `FixedLast`; running the middle schedule alone is a half step that skips
/// exactly the places a game puts its tick counter and its per-tick buffer
/// swaps. A real game found this the expensive way: its tick advances in
/// `FixedFirst`, so the injected fault re-ran an already-drained command queue,
/// changed nothing, and the scenario reported that the game survived a doubled
/// step it had never been given.
///
/// `Time` is pointed at the fixed clock for the duration, as the real loop
/// does, so a system reading `Time::delta` during the extra step sees the
/// timestep rather than the frame's wall clock.
fn double_fixed_update(world: &mut World) {
    use bevy::app::FixedMain;
    let fixed = world.resource::<Time<Fixed>>().as_generic();
    let outer = std::mem::replace(&mut *world.resource_mut::<Time>(), fixed);
    world.run_schedule(FixedMain);
    *world.resource_mut::<Time>() = outer;
}

/// Takes the hash at the end of the frame the last step passed on, so the
/// state hashed includes everything that frame's `Update` produced.
fn finish(world: &mut World) {
    let progress = world.resource::<Progress>();
    if !progress.done || progress.over {
        return;
    }
    world.resource_mut::<Progress>().over = true;
    let Some(Script(scenario)) = world.remove_resource::<Script>() else {
        return;
    };
    let dump = hash::dump_state(world.resource::<AgentSnapshot>().sections());
    let hash = hash::hash_dump(&dump);
    // Collected before the verdict is printed, on both paths: a failing run is
    // exactly when "two of your systems have no order between them" is the most
    // useful sentence available, and a hash mismatch nobody can reproduce is
    // the shape an ambiguity usually arrives in.
    let races = ambiguity::report(world);

    match &scenario.expected_hash {
        Some(expected) if *expected != hash => {
            // The hash says something changed; the dump says what. Written
            // beside the scenario so the evidence sits next to the thing that
            // failed, and a driver can diff it against the blessed baseline.
            let detail = match write_dump(&scenario, &dump) {
                Ok(path) => format!(
                    "state hash is {hash}, expected {expected}; dump written to {}",
                    path.display()
                ),
                Err(error) => format!("state hash is {hash}, expected {expected}; {error}"),
            };
            report(
                world,
                &scenario,
                None,
                "hash-mismatch",
                &detail,
                Some(&hash),
            );
            for race in &races {
                println!("{}", race.line());
            }
        }
        _ => {
            let frame = world.resource::<FrameCount>().0;
            println!(
                "SCENARIO ok name={} seed={} steps={} frames={frame} faults={} ambiguities={} hash={hash}",
                scenario.name,
                scenario.seed,
                scenario.steps.len(),
                fault_list(&world.resource::<Faults>().0),
                races.len(),
            );
            // Printed, not failed. An ambiguity is a real defect, but a game
            // that adopts this crate mid-project will have a handful on day
            // one, and a check that turns every existing scenario red is a
            // check that gets switched off in the same hour. The number is in
            // the line every run is read for; `scenarios.py --max-ambiguities`
            // is where it becomes a gate, once a project has earned the zero.
            for race in &races {
                println!("{}", race.line());
            }
            if scenario.expected_hash.is_none() {
                // Not a failure: a scenario being written for the first time has
                // nothing to compare against, and refusing to run it would mean
                // every new scenario starts red for a reason unrelated to the game.
                match write_dump(&scenario, &dump) {
                    Ok(path) => println!(
                        "  no expected_hash recorded yet; bless this run to pin it and {}",
                        path.display()
                    ),
                    Err(error) => println!("  no expected_hash recorded yet; {error}"),
                }
            }
            world.write_message(AppExit::Success);
        }
    }
    world.insert_resource(Script(scenario));
}

/// Writes `<name>.state.actual` beside the scenario.
///
/// A failure to write is reported in the verdict rather than raised: the run
/// already has an answer, and losing it to a read-only directory would be a
/// worse outcome than losing the dump.
fn write_dump(scenario: &Scenario, dump: &str) -> Result<PathBuf, String> {
    let path = scenario.dump_path(true);
    std::fs::write(&path, dump)
        .map(|()| path.clone())
        .map_err(|error| format!("could not write {}: {error}", path.display()))
}

fn report(
    world: &mut World,
    scenario: &Scenario,
    step: Option<usize>,
    reason: &str,
    detail: &str,
    hash: Option<&str>,
) {
    let step = step
        .map(|index| format!(" step={index}"))
        .unwrap_or_default();
    let hash = hash.map(|hash| format!(" hash={hash}")).unwrap_or_default();
    println!(
        "SCENARIO fail name={} seed={}{step} reason={reason} faults={}{hash}",
        scenario.name,
        scenario.seed,
        fault_list(&world.resource::<Faults>().0),
    );
    println!("  {detail}");
    world.write_message(AppExit::error());
}

fn fault_list(faults: &BTreeSet<String>) -> String {
    if faults.is_empty() {
        "none".to_string()
    } else {
        faults.iter().cloned().collect::<Vec<_>>().join(",")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Resource, Default)]
    struct Ticks(u32);

    /// The fault has to re-run what Bevy's fixed loop re-runs.
    ///
    /// Pinned on `FixedFirst` specifically, because that is where a hand-
    /// stepped simulation puts its tick counter and its per-tick buffer swaps,
    /// and running `FixedUpdate` alone skips it — which made the fault a no-op
    /// against a real game while still reporting that the game had passed
    /// under it.
    #[test]
    fn the_doubled_step_runs_the_whole_fixed_loop() {
        let mut app = App::new();
        app.add_plugins(bevy::time::TimePlugin)
            .init_resource::<Ticks>()
            .add_systems(FixedFirst, |mut ticks: ResMut<Ticks>| ticks.0 += 1);

        double_fixed_update(app.world_mut());

        assert_eq!(app.world().resource::<Ticks>().0, 1);
    }

    /// And it leaves the clock as it found it: the extra step borrows the
    /// fixed clock, as the real loop does, and a system running afterwards in
    /// `Last` must still see the frame's.
    #[test]
    fn the_doubled_step_restores_the_outer_clock() {
        let mut app = App::new();
        app.add_plugins(bevy::time::TimePlugin);
        let before = app.world().resource::<Time>().elapsed();

        double_fixed_update(app.world_mut());

        assert_eq!(app.world().resource::<Time>().elapsed(), before);
    }
}

fn flag(args: &[String], name: &str) -> Option<String> {
    flags(args, name).next()
}

fn flags<'a>(args: &'a [String], name: &'a str) -> impl Iterator<Item = String> + 'a {
    args.windows(2)
        .filter(move |pair| pair[0] == name)
        .map(|pair| pair[1].clone())
}
