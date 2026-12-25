//! The game's own account of its state.
//!
//! Its own file, and the only thing in this crate that compiles without a
//! renderer. The remote protocol needs `bevy_render`, `bevy_ui` and
//! `bevy_remote`; a headless simulation that wants to publish state and be
//! judged on it needs none of the three, and a workspace that forbids the
//! renderer below a certain line could not use this crate at all until the two
//! halves were separated.

// `bevy_ecs` through the facade, not as a direct dependency: a crate that
// depends on both `bevy` and `bevy_ecs` can end up with two versions of the
// same type and a `Resource` that is not the `Resource` the app wants.
use bevy::ecs::resource::Resource;
use serde_json::{Map, Value};

/// The game's own account of its state, as named sections.
///
/// A game writes into this from its systems; nothing here populates it. That is
/// the point: the engine cannot know which of ten thousand components matter,
/// and a view assembled by guessing is the component dump again with extra
/// steps.
#[derive(Resource, Default, Debug)]
pub struct AgentSnapshot {
    sections: Map<String, Value>,
}

impl AgentSnapshot {
    /// Replace one section. Sections are independent, so two systems writing
    /// different sections never race over the whole snapshot.
    pub fn set(&mut self, name: impl Into<String>, value: Value) {
        self.sections.insert(name.into(), value);
    }

    /// Remove a section, for state that stops being meaningful.
    pub fn clear(&mut self, name: &str) {
        self.sections.remove(name);
    }

    pub fn get(&self, name: &str) -> Option<&Value> {
        self.sections.get(name)
    }

    pub fn is_empty(&self) -> bool {
        self.sections.is_empty()
    }

    /// Every section at once, for a caller that hashes or serialises the whole
    /// published view rather than reading one field.
    pub fn sections(&self) -> &Map<String, Value> {
        &self.sections
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn snapshot_sections_are_independent() {
        let mut snapshot = AgentSnapshot::default();
        snapshot.set("player", json!({ "hp": 3 }));
        snapshot.set("wave", json!(2));
        snapshot.set("player", json!({ "hp": 2 }));

        assert_eq!(snapshot.get("player"), Some(&json!({ "hp": 2 })));
        assert_eq!(snapshot.get("wave"), Some(&json!(2)));
    }

    #[test]
    fn clearing_a_section_leaves_the_others() {
        let mut snapshot = AgentSnapshot::default();
        snapshot.set("a", json!(1));
        snapshot.set("b", json!(2));
        snapshot.clear("a");

        assert!(snapshot.get("a").is_none());
        assert_eq!(snapshot.get("b"), Some(&json!(2)));
        assert!(!snapshot.is_empty());
    }
}
