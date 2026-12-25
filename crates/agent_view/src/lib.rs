//! A semantic view of a running Bevy game, served over the Bevy Remote Protocol.
//!
//! The protocol already exposes the ECS: entities, components, reflection. That
//! is the DOM, not the accessibility tree. An agent handed a raw component dump
//! has to infer what the game is doing from thousands of rows, and it infers
//! badly. What it can use is a small structured view the game itself defines,
//! plus the interface as labelled rectangles in the same pixel space as a
//! screenshot — rows to read instead of an image to interpret.
//!
//! This crate adds three methods on top of the built-in ones:
//!
//! | Method | Answers |
//! |---|---|
//! | `studio.snapshot` | what is the game's own state right now |
//! | `studio.ui` | what is on screen, as labelled rects in physical pixels |
//! | `studio.capture` / `studio.frame` | take a frame, and is it degenerate |
//!
//! Raw ECS access stays reachable through the built-in `world.*` methods; it is
//! the debug tier, not the thing an agent reads first.
//!
//! Input is **not** part of this crate. The protocol ships `world.write_message`,
//! which deserialises a reflected message and writes it, and that is the correct
//! way in: Bevy clears input resources every frame, so writing one as a resource
//! is silently dropped a frame later.

mod snapshot;
pub use snapshot::AgentSnapshot;

// The protocol half needs `bevy_remote`, `bevy_ui` and `bevy_render`; the
// snapshot above needs none of them. Keeping them in one crate but two
// features is what lets a headless simulation publish state and be scenario-
// judged without linking a renderer it forbids — the split exists because a
// real workspace rejected the undivided crate.
#[cfg(feature = "remote")]
mod remote;
#[cfg(feature = "remote")]
pub use remote::{AgentViewPlugin, CaptureTarget, LastCapture};
