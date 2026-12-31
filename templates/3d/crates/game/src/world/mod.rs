//! Example domain plugin: the camera and the key light.
//!
//! It exists so a fresh checkout renders *something* and so the shape of a
//! plugin is on disk to copy: spawn on `OnEnter`, declare set membership, never
//! declare order against another plugin.

use bevy::prelude::*;

use crate::{GameState, UpdateSet};

/// Marks the camera the game looks through, so a system can find it without
/// matching every `Camera3d` in the world (editor and preview cameras are also
/// `Camera3d`).
#[derive(Component, Debug)]
pub struct MainCamera;

/// Marks the scene's key light.
#[derive(Component, Debug)]
pub struct KeyLight;

/// Where the camera sits and what it looks at. Public because tests assert
/// against it rather than re-stating the numbers, which would make the test
/// pass while the game looks wrong.
pub const CAMERA_EYE: Vec3 = Vec3::new(8.0, 6.0, 8.0);
pub const CAMERA_TARGET: Vec3 = Vec3::ZERO;

pub struct WorldPlugin;

impl Plugin for WorldPlugin {
    fn build(&self, app: &mut App) {
        app.add_systems(OnEnter(GameState::Playing), (spawn_camera, spawn_light))
            // Membership only. `main.rs` decides when `Present` runs.
            .add_systems(
                Update,
                orbit_camera
                    .in_set(UpdateSet::Present)
                    .run_if(in_state(GameState::Playing)),
            );
    }
}

fn spawn_camera(mut commands: Commands) {
    commands.spawn((
        MainCamera,
        Camera3d::default(),
        Transform::from_translation(CAMERA_EYE).looking_at(CAMERA_TARGET, Vec3::Y),
    ));
}

fn spawn_light(mut commands: Commands) {
    commands.spawn((
        KeyLight,
        DirectionalLight {
            // Shadows on from the start: a scene lit without them looks right
            // until the first prop is placed, and then every value is re-tuned.
            shadow_maps_enabled: true,
            ..default()
        },
        Transform::from_xyz(4.0, 8.0, 4.0).looking_at(Vec3::ZERO, Vec3::Y),
    ));
}

/// Slowly orbits the camera around the target so a headless capture shows
/// motion. Delete it with the first real camera controller.
fn orbit_camera(time: Res<Time>, mut camera: Query<&mut Transform, With<MainCamera>>) {
    let angle = time.elapsed_secs() * 0.2;
    for mut transform in &mut camera {
        let radius = Vec2::new(CAMERA_EYE.x, CAMERA_EYE.z).length();
        transform.translation =
            Vec3::new(angle.cos() * radius, CAMERA_EYE.y, angle.sin() * radius);
        transform.look_at(CAMERA_TARGET, Vec3::Y);
    }
}
