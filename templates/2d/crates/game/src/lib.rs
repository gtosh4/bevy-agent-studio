//! Everything the game is made of. The binary is only a composition root.
//!
//! Two rules hold this crate together, both of them load-bearing once there is
//! more than one plugin:
//!
//! 1. **One `SystemSet` enum per schedule, declared here.** A plugin says which
//!    set its systems belong to and nothing else; the ordering between sets is
//!    chained exactly once, in `main.rs`. Scattered `.before()`/`.after()` pairs
//!    between plugins produce an order nobody can read off the source, and the
//!    first ambiguity shows up as a one-frame-late bug.
//! 2. **State and set enums live in the crate root**, so a plugin module never
//!    has to depend on a sibling module to name a schedule position.

use bevy::prelude::*;

pub mod screens;

/// The game's own plugin, under the name `main.rs` adds.
///
/// `main.rs` is shared between this toolkit's 2D and 3D scaffolds, so it names
/// one plugin and one function and lets the variant decide what they are.
/// Rename this alias, not the composition root, when the game is made of more
/// than screens.
pub use screens::ScreensPlugin as GamePlugin;

/// What a scenario can tell this game to do.
///
/// One action per control, writing the same message the pointer writes. A
/// scenario says `do = "press_begin"` and exercises everything behind the
/// button without a renderer, a layout pass or a pointer — which is what keeps
/// this tier runnable on a machine with no GPU.
///
/// This is **not** a substitute for proving the button is reachable. That is
/// one scenario's job, under `--features agent`, and it is the expensive tier
/// on purpose.
#[cfg(feature = "scenario")]
pub fn scenario_actions(app: &mut App) {
    use scenario::ScenarioApp;

    app.add_scenario_action("press_begin", |mut pressed: MessageWriter<screens::Pressed>| {
        pressed.write(screens::Pressed("begin".into()));
    });
}

// One module, two readers: `agent` serves the snapshot over the protocol,
// `scenario` judges it. Either feature needs it, neither build pays for it.
#[cfg(any(feature = "agent", feature = "scenario"))]
pub mod observed;

/// Top-level app state.
///
/// `Loading` is the default because a game always has something to wait for;
/// starting in `Playing` works until the first asset arrives and then has to be
/// retrofitted through every system's run condition.
#[derive(States, Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum GameState {
    #[default]
    Loading,
    Playing,
}

/// Phases of one `Update` frame, in the order they run.
///
/// The names are about *when*, not about who: a plugin can put a system in
/// `Simulate` without knowing which other plugins exist.
///
/// `Input` is where a click becomes an intent. It is still the only set
/// allowed to read raw input even though this game has no keys or axes: a
/// pointer observer writes a message, and the system that reads that message
/// belongs here, so the rule holds unchanged.
#[derive(SystemSet, Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum UpdateSet {
    /// Turn device input into intent. The only set allowed to read raw input.
    Input,
    /// Advance game state from intent. No rendering, no input.
    Simulate,
    /// Reconcile what `Simulate` produced: despawns, scoring, state changes.
    Resolve,
    /// Write game state out to what is drawn: transforms, UI, audio cues.
    Present,
}

/// Phases of one `FixedUpdate` step.
///
/// Separate from [`UpdateSet`] because a schedule's sets must be configured in
/// that schedule; one shared enum would silently create empty sets in both.
///
/// A menu-driven game has no motion to integrate and nothing to collide, and
/// these names say so. They are kept because the fixed loop is where a
/// simulation that must be reproducible belongs — a battle resolving over
/// ticks, an idle accrual — and renaming two variants is a smaller change than
/// discovering later that the frame rate is in the simulation.
#[derive(SystemSet, Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum FixedSet {
    /// Advance the simulation one tick.
    Advance,
    /// Settle what the tick produced before the next one starts.
    Settle,
}
