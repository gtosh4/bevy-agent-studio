//! Pressing a button, which is a menu-driven game's entire interaction surface.
//!
//! Its own file because the two-frame press is an invariant of `bevy_picking`
//! rather than of the protocol, and the rest of [`super::remote`] is a protocol
//! surface. See [`PendingRelease`] for the invariant.

use bevy::camera::RenderTarget;
use bevy::diagnostic::FrameCount;
use bevy::ecs::system::In;
use bevy::picking::pointer::{Location, PointerAction, PointerButton, PointerId, PointerInput};
use bevy::prelude::*;
use bevy::remote::{BrpError, BrpResult, error_codes};
use bevy::ui::{ComputedNode, ComputedUiTargetCamera, UiGlobalTransform};
use bevy::window::PrimaryWindow;
use serde_json::{Value, json};

/// A press that has not been released yet, and the frame it was made on.
///
/// Clicking takes two frames, and the reason is in `bevy_picking`: a press is
/// matched against the hover map of the frame it arrives in, but a release is
/// matched against the *previous* frame's. Press and release written together
/// therefore produce a `Pointer<Press>` and a `Pointer<Release>` and **no
/// `Pointer<Click>` at all** — the button lights up and nothing happens, which
/// reads as a broken game rather than a broken test.
///
/// So the press goes out now and the release one frame later. The frame number
/// is stored rather than assumed, because where a protocol handler runs in the
/// schedule is the remote crate's business and not something to depend on.
#[derive(Resource, Default)]
pub(crate) struct PendingRelease(Option<(Location, PointerButton, u32)>);

/// Press a UI node, named by the game's own words for it.
///
/// A menu-driven game's every player action is a button press, so an agent that
/// cannot press one can only inspect. The node is addressed by `name` (its
/// `Name`) or by `text` (its exact `Text`), never by coordinates: a pixel
/// position stops meaning anything the moment the layout changes, and a
/// scenario full of coordinates is a scenario that fails for the wrong reason.
///
/// Ambiguity is an error rather than a guess. Two nodes labelled "Start" is a
/// real condition in a menu game — the same word on two screens — and picking
/// the first one silently tests whichever screen happened to sort first.
pub(crate) fn click_handler(
    In(params): In<Option<Value>>,
    nodes: Query<(
        Entity,
        &ComputedNode,
        &UiGlobalTransform,
        &InheritedVisibility,
        &ComputedUiTargetCamera,
        Option<&Name>,
        Option<&Text>,
    )>,
    cameras: Query<&RenderTarget>,
    primary_window: Query<Entity, With<PrimaryWindow>>,
    mut pointer: MessageWriter<PointerInput>,
    mut pending: ResMut<PendingRelease>,
    frames: Res<FrameCount>,
) -> BrpResult {
    let params = params.unwrap_or(Value::Null);
    let by_name = params.get("name").and_then(Value::as_str);
    let by_text = params.get("text").and_then(Value::as_str);
    let selector = match (by_name, by_text) {
        (Some(name), None) => Selector::Name(name),
        (None, Some(text)) => Selector::Text(text),
        _ => return Err(bad("pass exactly one of `name` or `text`")),
    };
    let button = match params.get("button").and_then(Value::as_str) {
        None | Some("primary") => PointerButton::Primary,
        Some("secondary") => PointerButton::Secondary,
        Some("middle") => PointerButton::Middle,
        Some(other) => {
            return Err(bad(&format!(
                "unknown button `{other}`; primary, secondary or middle"
            )));
        }
    };

    let mut found = Vec::new();
    for (entity, node, transform, visibility, camera, name, text) in &nodes {
        // Hidden and zero-sized nodes are not clickable, and reporting them as
        // candidates would turn "the button is not on screen yet" into an
        // ambiguity error about nodes nobody can press.
        if node.is_empty() || !visibility.get() {
            continue;
        }
        let matched = match selector {
            Selector::Name(wanted) => name.is_some_and(|n| n.as_str() == wanted),
            Selector::Text(wanted) => text.is_some_and(|t| t.0 == wanted),
        };
        if matched {
            found.push((entity, node, transform, camera));
        }
    }
    let [(entity, node, transform, camera)] = found[..] else {
        return Err(bad(&format!(
            "{selector} matches {} node(s); it must match exactly one",
            found.len()
        )));
    };

    let Some(target) = camera
        .get()
        .and_then(|camera| cameras.get(camera).ok())
        .and_then(|target| target.normalize(primary_window.single().ok()))
    else {
        return Err(bad(&format!("{selector} has no camera to be pressed in")));
    };

    // Picking works in logical units and `ComputedNode` is physical, so the
    // centre is converted rather than passed through: on a display with a scale
    // factor the raw value lands at twice the distance from the origin and
    // misses the node entirely.
    let position = transform.translation * node.inverse_scale_factor();
    let location = Location { target, position };

    // The move is not optional. `PointerInput::receive` only updates the
    // pointer's location for `Move`, so a press sent on its own is evaluated
    // wherever the pointer happened to be — which, for a headless game nobody
    // has moved a mouse in, is nowhere.
    pointer.write(PointerInput::new(
        PointerId::Mouse,
        location.clone(),
        PointerAction::Move {
            delta: Vec2::ZERO,
        },
    ));
    pointer.write(PointerInput::new(
        PointerId::Mouse,
        location.clone(),
        PointerAction::Press(button),
    ));
    pending.0 = Some((location, button, frames.0));

    Ok(json!({
        "entity": entity.to_bits(),
        "x": position.x,
        "y": position.y,
    }))
}

/// Release a press once its frame has passed. See [`PendingRelease`].
pub(crate) fn release_pending(
    mut pending: ResMut<PendingRelease>,
    mut pointer: MessageWriter<PointerInput>,
    frames: Res<FrameCount>,
) {
    let Some((location, button, pressed_on)) = pending.0.clone() else {
        return;
    };
    if frames.0 == pressed_on {
        return;
    }
    pointer.write(PointerInput::new(
        PointerId::Mouse,
        location,
        PointerAction::Release(button),
    ));
    pending.0 = None;
}

enum Selector<'a> {
    Name(&'a str),
    Text(&'a str),
}

impl std::fmt::Display for Selector<'_> {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Selector::Name(name) => write!(f, "name `{name}`"),
            Selector::Text(text) => write!(f, "text `{text}`"),
        }
    }
}

fn bad(message: &str) -> BrpError {
    BrpError {
        code: error_codes::INVALID_REQUEST,
        message: message.to_string(),
        data: None,
    }
}

