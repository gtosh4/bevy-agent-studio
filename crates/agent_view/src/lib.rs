//! A semantic view of a running Bevy game, served over the Bevy Remote Protocol.
//!
//! The protocol already exposes the ECS: entities, components, reflection. That
//! is the DOM, not the accessibility tree. An agent handed a raw component dump
//! has to infer what the game is doing from thousands of rows, and it infers
//! badly. What it can use is a small structured view the game itself defines,
//! plus the interface as labelled rectangles in the same pixel space as a
//! screenshot — rows to read instead of an image to interpret.
//!
//! This crate adds four methods on top of the built-in ones:
//!
//! | Method | Answers |
//! |---|---|
//! | `studio.snapshot` | what is the game's own state right now |
//! | `studio.ui` | what is on screen, as labelled rects in physical pixels |
//! | `studio.click` | press the node called this, and say which one that was |
//! | `studio.capture` / `studio.frame` | take a frame, and is it degenerate |
//!
//! Raw ECS access stays reachable through the built-in `world.*` methods; it is
//! the debug tier, not the thing an agent reads first.
//!
//! General input is **not** part of this crate. The protocol ships
//! `world.write_message`, which deserialises a reflected message and writes it,
//! and that is the correct way in: Bevy clears input resources every frame, so
//! writing one as a resource is silently dropped a frame later.
//!
//! `studio.click` is the exception, and it earns it. A press is two messages a
//! frame apart aimed at a position that only the layout knows, so sending it as
//! raw input means reading `studio.ui`, picking a rect, computing its centre in
//! the right coordinate space, and knowing the frame rule — four chances to be
//! wrong about a thing every menu-driven game does constantly.

mod snapshot;
pub use snapshot::AgentSnapshot;

// The protocol half needs `bevy_remote`, `bevy_ui` and `bevy_render`; the
// snapshot above needs none of them. Keeping them in one crate but two
// features is what lets a headless simulation publish state and be scenario-
// judged without linking a renderer it forbids — the split exists because a
// real workspace rejected the undivided crate.
#[cfg(feature = "remote")]
mod click;
#[cfg(feature = "remote")]
mod remote;
#[cfg(feature = "remote")]
pub use remote::{AgentViewPlugin, CaptureTarget, LastCapture};
