//! What a plugin test looks like in this repo: `MinimalPlugins`, no window, no
//! GPU, no asset server — so it runs in CI and in the container's CPU mode in
//! milliseconds. Copy this shape for every domain plugin.
//!
//! `MinimalPlugins` deliberately does *not* include `StatesPlugin`; without it
//! `OnEnter` never runs and a test like this passes vacuously by finding zero
//! entities, so it is added explicitly.

use bevy::prelude::*;
use bevy::state::app::StatesPlugin;
use game::GameState;
use game::world::{CAMERA_TARGET, KeyLight, MainCamera, WorldPlugin};

fn headless_app() -> App {
    let mut app = App::new();
    app.add_plugins((MinimalPlugins, StatesPlugin))
        .init_state::<GameState>()
        .add_plugins(WorldPlugin);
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

#[test]
fn nothing_is_spawned_before_play_begins() {
    let mut app = headless_app();

    app.update();

    // Guards the `OnEnter` wiring specifically: moving the spawns to `Startup`
    // would still give a game that looks right and a loading screen with a
    // camera already in it.
    assert_eq!(count::<MainCamera>(&mut app), 0);
    assert_eq!(count::<KeyLight>(&mut app), 0);
}

#[test]
fn entering_play_spawns_one_camera_aimed_at_the_target() {
    let mut app = headless_app();
    app.update();

    enter_playing(&mut app);

    assert_eq!(count::<MainCamera>(&mut app), 1);

    let mut query = app
        .world_mut()
        .query_filtered::<&Transform, With<MainCamera>>();
    let camera = query.single(app.world()).unwrap();
    let to_target = (CAMERA_TARGET - camera.translation).normalize();
    // The camera is positioned and aimed separately, so "it exists" is not the
    // interesting claim: a transform that does not face the scene renders an
    // empty frame that no headless check would notice.
    assert!(
        camera.forward().dot(to_target) > 0.999,
        "camera at {} is not aimed at {CAMERA_TARGET}",
        camera.translation
    );
}

#[test]
fn entering_play_spawns_exactly_one_shadow_casting_light() {
    let mut app = headless_app();
    app.update();

    enter_playing(&mut app);
    // A second frame in `Playing`: `OnEnter` must not fire again, or every
    // pause/resume doubles the scene's lighting.
    app.update();

    assert_eq!(count::<KeyLight>(&mut app), 1);

    let mut query = app
        .world_mut()
        .query_filtered::<&DirectionalLight, With<KeyLight>>();
    let light = query.single(app.world()).unwrap();
    assert!(light.shadow_maps_enabled);
}
