//! The shell: a 2D camera and the screens drawn on it.
//!
//! This game has no 3D scene and never will — every player action is a button
//! press, so what the template's `world` module was for (a camera orbiting a
//! lit cube) is replaced wholesale rather than kept beside this.
//!
//! The shape to copy from here is the one the template was demonstrating:
//! spawn on `OnEnter`, declare set membership, never declare order against
//! another plugin. What is added is the shape a menu-driven game needs:
//!
//! 1. **Every interactive node carries a `Name`.** `studio.click` addresses a
//!    button by name or by its visible text, so an unnamed button can only be
//!    pressed by its label — which changes when the copy changes, and changes
//!    again under localisation. The name is the stable handle.
//! 2. **A click writes a message; it does not mutate game state.** The observer
//!    below sends `Pressed`, and an ordinary system in `UpdateSet::Input`
//!    turns that into an intent. Mutating from inside an observer puts gameplay
//!    on a code path no scenario action can reach, so the scenario would have
//!    to drive the pointer to test anything — which is the expensive tier
//!    pretending to be the cheap one.

use bevy::prelude::*;

use crate::{GameState, UpdateSet};

/// Marks the 2D camera the game draws through.
///
/// Named rather than found by `With<Camera2d>` because any preview or
/// screenshot camera is also a `Camera2d`.
#[derive(Component, Debug)]
pub struct MainCamera;

/// A press of a named control, before anything decides what it means.
///
/// A message rather than a direct mutation so that the thing a button does is
/// reachable without a pointer: a scenario calls the action, a player clicks
/// the button, both arrive here.
#[derive(Message, Debug, Clone)]
pub struct Pressed(pub String);

/// How many times the player has asked to begin.
///
/// Placeholder state, and deliberately the smallest thing that is still real:
/// it is published, it is hashed, and it changes only through the input path.
/// The first mechanic replaces it.
#[derive(Resource, Debug, Default)]
pub struct Begun(pub u32);

pub struct ScreensPlugin;

impl Plugin for ScreensPlugin {
    fn build(&self, app: &mut App) {
        app.add_message::<Pressed>()
            .init_resource::<Begun>()
            .add_systems(OnEnter(GameState::Playing), (spawn_camera, spawn_title))
            // Membership only. `main.rs` decides when `Input` runs.
            .add_systems(
                Update,
                apply_presses
                    .in_set(UpdateSet::Input)
                    .run_if(in_state(GameState::Playing)),
            );
    }
}

fn spawn_camera(mut commands: Commands) {
    commands.spawn((MainCamera, Camera2d));
}

/// The title screen: a heading and one button.
fn spawn_title(mut commands: Commands) {
    commands
        .spawn((
            Name::new("title-screen"),
            Node {
                width: percent(100),
                height: percent(100),
                flex_direction: FlexDirection::Column,
                align_items: AlignItems::Center,
                justify_content: JustifyContent::Center,
                row_gap: px(24),
                ..default()
            },
        ))
        .with_children(|screen| {
            screen.spawn((Name::new("title"), Text::new("Lattice")));
            screen
                .spawn((
                    Name::new("begin-button"),
                    Node {
                        padding: UiRect::axes(px(24), px(12)),
                        ..default()
                    },
                    BackgroundColor(Color::srgb(0.22, 0.24, 0.30)),
                    children![(Name::new("begin-label"), Text::new("Begin"))],
                ))
                .observe(press("begin"));
        });
}

/// An observer that reports a click on this node as a named press.
///
/// A closure factory rather than one observer reading the node's `Name`,
/// because the name is a handle for tooling and the control's *meaning* should
/// not change when someone renames it for clarity.
fn press(control: &'static str) -> impl Fn(On<PointerClick>, MessageWriter<Pressed>) {
    move |_event, mut pressed| {
        pressed.write(Pressed(control.to_string()));
    }
}

/// Turns presses into game state. The only place a press means anything.
fn apply_presses(mut pressed: MessageReader<Pressed>, mut begun: ResMut<Begun>) {
    for Pressed(control) in pressed.read() {
        if control == "begin" {
            begun.0 += 1;
        }
    }
}
