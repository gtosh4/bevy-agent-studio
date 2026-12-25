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

pub mod world;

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
#[derive(SystemSet, Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum FixedSet {
    /// Integrate motion.
    Advance,
    /// Detect and resolve overlaps against the integrated positions.
    Collide,
}
