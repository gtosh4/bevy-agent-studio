//! What a plugin test looks like in this repo: `MinimalPlugins`, no window, no
//! GPU, no asset server — so it runs in CI and in the container's CPU mode in
//! milliseconds. Copy this shape for every domain plugin.
//!
//! `MinimalPlugins` deliberately does *not* include `StatesPlugin`; without it
//! `OnEnter` never runs and a test like this passes vacuously by finding zero
//! entities, so it is added explicitly.
//!
//! Nothing here drives a pointer. A press arrives as a `Pressed` message, so
//! the meaning of a button is testable at this tier and the pointer path is
//! left to the one scenario that exercises it. A test that had to click would
//! need layout, a camera with a render target, and therefore a renderer — all
//! to assert a counter.

use bevy::prelude::*;
use bevy::state::app::StatesPlugin;
use game::GameState;
use game::screens::{Begun, MainCamera, Pressed, ScreensPlugin};

fn headless_app() -> App {
    let mut app = App::new();
    app.add_plugins((MinimalPlugins, StatesPlugin))
        .init_state::<GameState>()
        .add_plugins(ScreensPlugin);
    app
}

fn count<C: Component>(app: &mut App) -> usize {
    let mut query = app.world_mut().query_filtered::<Entity, With<C>>();
    query.iter(app.world()).count()
}

fn enter_playing(app: &mut App) {
    app.world_mut()
        .resource_mut::<NextState<GameState>>()
        .set(GameState::Playing);
    app.update();
}

fn named(app: &mut App, name: &str) -> usize {
    let mut query = app.world_mut().query::<&Name>();
    query
        .iter(app.world())
        .filter(|found| found.as_str() == name)
        .count()
}

#[test]
fn nothing_is_spawned_before_play_begins() {
    let mut app = headless_app();

    app.update();

    // Guards the `OnEnter` wiring specifically: moving the spawns to `Startup`
    // would still give a game that looks right and a loading screen with the
    // title already behind it.
    assert_eq!(count::<MainCamera>(&mut app), 0);
    assert_eq!(named(&mut app, "title-screen"), 0);
}

#[test]
fn entering_play_spawns_one_camera_and_one_title_screen() {
    let mut app = headless_app();
    app.update();

    enter_playing(&mut app);
    // A second frame in `Playing`: `OnEnter` must not fire again, or every
    // pause/resume stacks another screen on top of the first.
    app.update();

    assert_eq!(count::<MainCamera>(&mut app), 1);
    assert_eq!(named(&mut app, "title-screen"), 1);
}

#[test]
fn every_control_carries_the_name_the_tools_address_it_by() {
    // `studio.click` finds a button by `Name` or by its visible text. The name
    // is the stable handle: the label is copy, and copy changes. A control that
    // loses its name is still clickable by a human and no longer reachable from
    // a scenario, which is the failure that looks like nothing at all.
    let mut app = headless_app();
    app.update();

    enter_playing(&mut app);

    assert_eq!(named(&mut app, "begin-button"), 1);
    assert_eq!(named(&mut app, "begin-label"), 1);
}

#[test]
fn a_press_is_what_moves_the_state() {
    let mut app = headless_app();
    app.update();
    enter_playing(&mut app);

    assert_eq!(app.world().resource::<Begun>().0, 0);
    app.world_mut().write_message(Pressed("begin".into()));
    app.update();

    assert_eq!(app.world().resource::<Begun>().0, 1);
}

#[test]
fn a_press_nobody_handles_changes_nothing() {
    // The message carries a name rather than an index, so a stale or misspelled
    // control is inert instead of landing on whatever is in that slot today.
    let mut app = headless_app();
    app.update();
    enter_playing(&mut app);

    app.world_mut().write_message(Pressed("retire".into()));
    app.update();

    assert_eq!(app.world().resource::<Begun>().0, 0);
}
