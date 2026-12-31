//! Composition root: plugins, schedule order, and the choice of runner.
//!
//! This is the only file that decides *when* things run. Every ordering edge in
//! the game is one of the two `configure_sets` calls below, so reading them
//! tells you the whole frame.

use std::time::Duration;

use bevy::app::ScheduleRunnerPlugin;
use bevy::prelude::*;
use bevy::window::ExitCondition;

// `GamePlugin` and `scenario_actions` are the seam between this file and the
// variant the repo was scaffolded from. This file is identical for a 2D and a
// 3D game — plugin list, schedule order, headless handling, the agent and
// scenario wiring — and the two things that are *not* identical are named here
// rather than duplicated, so a fix to the composition root lands in both.
use game::{FixedSet, GamePlugin, GameState, UpdateSet};

/// Printed once the app has produced frames. `$TOOLKIT/scripts/env/run_app.sh
/// --expect "GAME ready"` judges a headless run by this line rather than by the
/// exit status, because a Bevy process on this stack can still take a signal in
/// graphics-driver teardown *after* a clean `AppExit`.
const READY_MARKER: &str = "GAME ready";

/// Frames to render before declaring success. More than one, so the marker
/// proves the render graph ran repeatedly rather than that the app started.
const READY_FRAMES: u32 = 3;

fn main() {
    // Headless is an argument, not a build, so the binary a playtest runs is
    // byte-identical to the one the harness runs.
    let headless = std::env::args().any(|arg| arg == "--headless");
    // A scenario decides for itself when the run is over, so the headless
    // ready-marker must not exit three frames in and take the scenario with it.
    let scripted = std::env::args().any(|arg| arg == "--scenario");

    let mut app = App::new();

    if headless {
        app.add_plugins(
            DefaultPlugins
                .set(WindowPlugin {
                    // No window at all, and no exit when there is none: the
                    // renderer still comes up and still draws.
                    primary_window: None,
                    exit_condition: ExitCondition::DontExit,
                    ..default()
                })
                .build()
                .disable::<bevy::winit::WinitPlugin>(),
        )
        // Without winit nothing drives the loop; cap it so a headless run does
        // not spin a core flat out.
        .add_plugins(ScheduleRunnerPlugin::run_loop(Duration::from_secs_f64(
            1.0 / 60.0,
        )));

        if !scripted {
            app.add_systems(Update, report_ready.in_set(UpdateSet::Present));
        }
    } else {
        app.add_plugins(DefaultPlugins);
    }

    app.init_state::<GameState>()
        .configure_sets(
            Update,
            (
                UpdateSet::Input,
                UpdateSet::Simulate,
                UpdateSet::Resolve,
                UpdateSet::Present,
            )
                .chain(),
        )
        .configure_sets(FixedUpdate, (FixedSet::Advance, FixedSet::Settle).chain())
        .add_systems(
            Update,
            enter_playing
                .in_set(UpdateSet::Resolve)
                .run_if(in_state(GameState::Loading)),
        )
        .add_plugins(GamePlugin);

    #[cfg(feature = "agent")]
    add_agent_view(&mut app);

    #[cfg(feature = "scenario")]
    add_scenario(&mut app);

    app.run();
}

/// Run one scripted scenario and print a verdict:
///
/// ```text
/// cargo run --features scenario -- --headless --scenario scenarios/<name>.toml
/// ```
///
/// `$TOOLKIT/scripts/test/scenarios.py` runs the whole directory, retries once,
/// and applies the flake policy in `scenarios/flakes.toml`. Register the things
/// a scenario can tell this game to do with `App::add_scenario_action`, so a
/// scenario names an intent rather than a key binding.
#[cfg(feature = "scenario")]
fn add_scenario(app: &mut App) {
    ensure_observed(app);
    // The game's own actions, declared next to the game's own code. An action
    // is what makes a scenario say what it means — `do = "press_begin"` rather
    // than a key code — and it is also what keeps the scenario tier cheap: the
    // action reaches the same path a player's input does without a pointer, a
    // layout pass or a renderer.
    game::scenario_actions(app);
    if let Some(plugin) = scenario::ScenarioPlugin::from_args() {
        app.add_plugins(plugin);
    }
}

/// Both features need the snapshot and either may be enabled alone, so the one
/// that gets there first adds it. Adding a plugin twice panics.
#[cfg(any(feature = "agent", feature = "scenario"))]
fn ensure_observed(app: &mut App) {
    if !app.is_plugin_added::<game::observed::ObservedPlugin>() {
        app.add_plugins(game::observed::ObservedPlugin);
    }
}

/// Let an agent watch this game run: a semantic snapshot, the interface as
/// labelled rectangles, and frame capture with a blank-frame verdict.
///
/// Compiled only under `--features agent`. The protocol opens an
/// unauthenticated port with spawn, despawn and mutate on it, so a shipped
/// build must never carry it. Populate the snapshot from game systems with
/// `ResMut<AgentSnapshot>`; nothing fills it automatically, because only the
/// game knows which of its state is worth reading.
#[cfg(feature = "agent")]
fn add_agent_view(app: &mut App) {
    app.add_plugins((
        agent_view::AgentViewPlugin,
        bevy::remote::http::RemoteHttpPlugin::default(),
    ));
    ensure_observed(app);
}

/// Leaves `Loading` on the first frame. A real game waits here for its asset
/// handles to finish loading; the transition point is already wired so that
/// change is one run condition, not a restructure.
fn enter_playing(mut next: ResMut<NextState<GameState>>) {
    next.set(GameState::Playing);
}

/// Announces a successful headless run and exits, so the harness never has to
/// time the process out.
fn report_ready(mut frames: Local<u32>, mut exit: MessageWriter<AppExit>) {
    *frames += 1;
    if *frames >= READY_FRAMES {
        println!("{READY_MARKER} frames={}", *frames);
        exit.write(AppExit::Success);
    }
}
