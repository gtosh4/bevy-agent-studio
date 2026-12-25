//! A game small enough to read, real enough to prove the scenario runner.
//!
//! It is a production line, because a line is the shortest thing that has all
//! three properties a scenario needs and no genre baggage: it accumulates on a
//! fixed timestep, it can be told to do discrete things, and it has state worth
//! asking about. Nothing here is specific to factory games any more than it is
//! specific to combat games — swap `output.count` for score, distance, souls
//! rescued or dialogue nodes visited and every rule in the runner is unchanged.
//!
//! The three things a scenario needs from any game:
//!
//! - a **fixed-timestep simulation**, so there is something whose determinism
//!   can break;
//! - a **published snapshot**, which is both what an agent reads over the
//!   remote protocol and what a scenario's conditions and hash are computed
//!   from;
//! - **named actions**, so a scenario says `do = "craft_one"` rather than
//!   naming a key binding that will be changed next week.
//!
//! Run it directly and it does nothing observable. It exists to be driven:
//!
//! ```text
//! cargo run -- --scenario scenarios/line-produces.toml
//! ```

use std::time::Duration;

use agent_view::AgentSnapshot;
use bevy::app::ScheduleRunnerPlugin;
use bevy::prelude::*;
use scenario::{Faults, Rng, ScenarioApp, ScenarioPlugin};
use serde_json::json;

fn main() {
    let mut app = App::new();
    app.add_plugins(MinimalPlugins.set(ScheduleRunnerPlugin::run_loop(
        // Fast enough that a scenario costs a second, slow enough that a
        // runaway run does not peg a core.
        Duration::from_secs_f64(1.0 / 240.0),
    )))
    .init_resource::<AgentSnapshot>()
    .init_resource::<Line>()
    .insert_resource(Time::<Fixed>::from_hz(60.0))
    .add_systems(FixedUpdate, tick)
    .add_systems(Update, publish)
    // Actions are registered whether or not a scenario is running: the game
    // declares what it can be told to do, and the runner is the only thing
    // that happens to call it.
    .add_scenario_action("craft_one", craft_one)
    .add_scenario_action("start", start)
    .add_scenario_action("stop", stop)
    .add_scenario_action("queue_batch", queue_batch)
    // A fault only the game can inject. The runner knows nothing about this
    // game's power supply, so it would reject the name as a typo unless told.
    .register_fault("brownout");

    if let Some(plugin) = ScenarioPlugin::from_args() {
        app.add_plugins(plugin);
    }

    app.run();
}

/// The whole of the game state. A real game publishes a view of its state; here
/// the two happen to be the same size.
#[derive(Resource)]
struct Line {
    running: bool,
    produced: u32,
    phase: &'static str,
    ticks: u32,
    /// Filled by `queue_batch` from the scenario's seeded generator, so the
    /// same seed produces the same batch and the state hash is reproducible.
    batch: Vec<u32>,
}

impl Default for Line {
    fn default() -> Self {
        Self {
            running: false,
            produced: 0,
            phase: "Starting",
            ticks: 0,
            batch: Vec::new(),
        }
    }
}

/// The simulation. Fixed timestep, so a doubled fixed step is a thing that can
/// be injected and a thing that can be wrong.
fn tick(mut line: ResMut<Line>, faults: Option<Res<Faults>>) {
    line.ticks += 1;
    if line.ticks >= 2 {
        line.phase = "Running";
    }
    // How often the line emits a unit. `brownout` slows it, and the effect is
    // visible in the state hash without any assertion naming it.
    let every = if faults.is_some_and(|faults| faults.enabled("brownout")) {
        12
    } else {
        4
    };
    if line.running && line.ticks % every == 0 {
        line.produced += 1;
    }
}

/// The snapshot an agent reads and a scenario judges. Written every frame
/// rather than on change, because a condition polling a section that is only
/// written sometimes waits on nothing.
fn publish(line: Res<Line>, mut snapshot: ResMut<AgentSnapshot>) {
    snapshot.set("line", json!({"running": line.running}));
    snapshot.set("output", json!({"count": line.produced}));
    snapshot.set("phase", json!(line.phase));
    snapshot.set("batch", json!(line.batch));
}

/// One discrete unit, by hand. A scenario asserting the count after this is how
/// `--fault duplicate_input` becomes visible.
fn craft_one(mut line: ResMut<Line>) {
    line.produced += 1;
}

fn start(mut line: ResMut<Line>) {
    line.running = true;
}

fn stop(mut line: ResMut<Line>) {
    line.running = false;
}

/// Uses the scenario's generator rather than an ambient one. A game that reaches
/// for `rand::random` here still runs, but its failures carry a seed that
/// reproduces nothing.
fn queue_batch(mut line: ResMut<Line>, mut rng: ResMut<Rng>) {
    line.batch = (0..3).map(|_| rng.below(100) as u32).collect();
}
