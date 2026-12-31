//! What an agent reads and what a scenario judges — one description, not two.
//!
//! Compiled under either `--features agent` or `--features scenario`, because
//! both read the same thing: `AgentSnapshot`, the game's own account of its
//! state. An agent fetches it over the remote protocol; a scenario's conditions
//! and its state hash are computed from it. Keeping them on one source is the
//! point. A second, test-only description of game state drifts from the first,
//! and the drift is invisible until a scenario passes against state the game no
//! longer has.
//!
//! **Add a section here whenever you add state worth asking about.** Nothing is
//! published automatically: the engine cannot know which of a game's components
//! matter, so a view assembled by guessing is a component dump with extra steps.

use agent_view::AgentSnapshot;
use bevy::prelude::*;
use serde_json::json;

use crate::screens::Begun;
use crate::{GameState, UpdateSet};

/// Publishes the snapshot every frame.
///
/// Every frame, not on change: a scenario condition polling a section that is
/// only written sometimes waits on a value that may never arrive.
pub struct ObservedPlugin;

impl Plugin for ObservedPlugin {
    fn build(&self, app: &mut App) {
        app.init_resource::<AgentSnapshot>()
            // `Present` is where game state is written out to what is drawn, and
            // the snapshot is exactly that: state written out to be read.
            .add_systems(Update, publish.in_set(UpdateSet::Present));
    }
}

/// Rounded to two decimals before publishing.
///
/// **A raw `f32` in the snapshot is a raw `f32` in the state hash**, and a
/// float that differs in its last bit on another machine fails a scenario for a
/// reason that has nothing to do with the game. The scenario hash is a check on
/// *game state*, not on floating-point reproducibility — the determinism of the
/// render path is what `just determinism` measures, and it measures it on
/// pixels rather than on a hash.
///
/// Nothing published here needs it yet, and that is the goal rather than an
/// accident: a menu-driven game's state is counts, identifiers and flags, so
/// the honest version of this rule is that a float reaching the snapshot is a
/// sign the wrong thing is being published. Keep it for the day a timer or a
/// ratio has to be shown, and publish derived integers until then.
#[expect(dead_code, reason = "kept for the first published ratio or timer")]
fn rounded(value: f32) -> f32 {
    (value * 100.0).round() / 100.0
}

fn publish(
    state: Res<State<GameState>>,
    begun: Res<Begun>,
    mut snapshot: ResMut<AgentSnapshot>,
) {
    snapshot.set("state", json!(format!("{:?}", state.get())));
    snapshot.set("begun", json!(begun.0));
}
