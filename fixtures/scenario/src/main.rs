//! A game small enough to read, real enough to prove the scenario runner.
//!
//! It has the three things a scenario needs from a game and nothing else:
//!
//! - a **fixed-timestep simulation**, so there is something whose determinism
//!   can break;
//! - a **published snapshot**, which is both what an agent reads over the
//!   remote protocol and what a scenario's conditions and hash are computed
//!   from;
//! - **named actions**, so a scenario says `do = "hit"` rather than naming a
//!   key binding that will be changed next week.
//!
//! Run it directly and it does nothing observable. It exists to be driven:
//!
//! ```text
//! cargo run -- --scenario scenarios/takes-damage.toml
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
    .init_resource::<Game>()
    .insert_resource(Time::<Fixed>::from_hz(60.0))
    .add_systems(FixedUpdate, tick)
    .add_systems(Update, publish)
    // Actions are registered whether or not a scenario is running: the game
    // declares what it can be told to do, and the runner is the only thing
    // that happens to call it.
    .add_scenario_action("hit", hit)
    .add_scenario_action("heal", heal)
    .add_scenario_action("spawn_wave", spawn_wave)
    // A fault only the game can inject. The runner knows nothing about this
    // game's assets, so it would reject the name as a typo unless told.
    .register_fault("slow_regen");

    if let Some(plugin) = ScenarioPlugin::from_args() {
        app.add_plugins(plugin);
    }

    app.run();
}

/// The whole of the game state. A real game publishes a view of its state; here
/// the two happen to be the same size.
#[derive(Resource)]
struct Game {
    health: i32,
    score: u32,
    phase: &'static str,
    ticks: u32,
    /// Spawned in `spawn_wave` from the scenario's seeded generator, so the
    /// same seed produces the same wave and the state hash is reproducible.
    wave: Vec<u32>,
}

impl Default for Game {
    fn default() -> Self {
        Self {
            health: 100,
            score: 0,
            phase: "Loading",
            ticks: 0,
            wave: Vec::new(),
        }
    }
}

/// The simulation. Fixed timestep, so a doubled fixed step is a thing that can
/// be injected and a thing that can be wrong.
fn tick(mut game: ResMut<Game>, faults: Option<Res<Faults>>) {
    game.ticks += 1;
    if game.ticks >= 2 {
        game.phase = "Playing";
    }
    // Regeneration is the part a doubled fixed update changes, and the part the
    // `slow_regen` fault slows down: both are visible in the state hash.
    let regen_every = if faults.is_some_and(|faults| faults.enabled("slow_regen")) {
        30
    } else {
        10
    };
    if game.health < 100 && game.ticks % regen_every == 0 {
        game.health += 1;
    }
}

/// The snapshot an agent reads and a scenario judges. Written every frame
/// rather than on change, because a condition polling a section that is only
/// written sometimes waits on nothing.
fn publish(game: Res<Game>, mut snapshot: ResMut<AgentSnapshot>) {
    snapshot.set(
        "player",
        json!({"health": game.health, "alive": game.health > 0}),
    );
    snapshot.set("score", json!({"value": game.score}));
    snapshot.set("phase", json!(game.phase));
    snapshot.set("wave", json!(game.wave));
}

fn hit(mut game: ResMut<Game>) {
    game.health -= 10;
    game.score += 1;
}

fn heal(mut game: ResMut<Game>) {
    game.health = (game.health + 25).min(100);
}

/// Uses the scenario's generator rather than an ambient one. A game that reaches
/// for `rand::random` here still runs, but its failures carry a seed that
/// reproduces nothing.
fn spawn_wave(mut game: ResMut<Game>, mut rng: ResMut<Rng>) {
    game.wave = (0..3).map(|_| rng.below(100) as u32).collect();
}
