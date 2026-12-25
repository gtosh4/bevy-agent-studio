//! A hash of the state the game published, as the scenario's verdict.
//!
//! Asserting on a handful of fields catches the bug the author thought of.
//! Hashing the whole published state catches the ones nobody thought of,
//! including the class a scenario suite exists to catch: a change that makes
//! the simulation stop being deterministic. The technique is old and the
//! reported result is that a determinism break shows up as a hash difference in
//! an unrelated test, rather than as a bug report nobody can reproduce.
//!
//! The hash covers exactly the snapshot sections the game publishes. That is a
//! real limit and it is the right one: hashing the raw world would make every
//! hash change whenever any component gained a field, which is how a hash check
//! becomes a thing people re-bless without reading.

use serde_json::{Map, Value};

/// FNV-1a over the canonical form. The hash needs to be stable across runs and
/// across machines running the same binary, not cryptographic; a scenario hash
/// is a tripwire, not a signature.
pub fn hash_state(sections: &Map<String, Value>) -> String {
    let mut text = String::new();
    write_canonical(&Value::Object(sections.clone()), &mut text);

    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in text.as_bytes() {
        hash ^= u64::from(*byte);
        hash = hash.wrapping_mul(0x1000_0000_01b3);
    }
    format!("{hash:016x}")
}

/// Writes a value with object keys in sorted order.
///
/// `serde_json::Map` is a `BTreeMap` by default, but any crate in the graph can
/// turn on `preserve_order` and make it insertion-ordered, at which point two
/// runs that published the same state in a different order would hash
/// differently. Sorting here makes that impossible rather than unlikely.
fn write_canonical(value: &Value, out: &mut String) {
    match value {
        Value::Object(map) => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort_unstable();
            out.push('{');
            for key in keys {
                out.push_str(key);
                out.push(':');
                if let Some(child) = map.get(key) {
                    write_canonical(child, out);
                }
                out.push(',');
            }
            out.push('}');
        }
        Value::Array(items) => {
            out.push('[');
            for item in items {
                write_canonical(item, out);
                out.push(',');
            }
            out.push(']');
        }
        other => out.push_str(&other.to_string()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sections(value: Value) -> Map<String, Value> {
        match value {
            Value::Object(map) => map,
            _ => Map::new(),
        }
    }

    #[test]
    fn key_order_does_not_change_the_hash() {
        // If it did, a refactor that reordered two `set` calls would re-bless
        // every scenario, and re-blessing is how a hash check stops being read.
        let first = hash_state(&sections(json!({"a": 1, "b": {"x": 1, "y": 2}})));
        let second = hash_state(&sections(json!({"b": {"y": 2, "x": 1}, "a": 1})));
        assert_eq!(first, second);
    }

    #[test]
    fn a_changed_value_changes_the_hash() {
        let before = hash_state(&sections(json!({"player": {"health": 100}})));
        let after = hash_state(&sections(json!({"player": {"health": 99}})));
        assert_ne!(before, after);
    }

    #[test]
    fn list_order_does_change_the_hash() {
        // Order in a list is state: spawn order, turn order, queue order. A hash
        // that ignored it would miss the determinism break it exists to catch.
        let before = hash_state(&sections(json!({"queue": [1, 2]})));
        let after = hash_state(&sections(json!({"queue": [2, 1]})));
        assert_ne!(before, after);
    }

    #[test]
    fn structure_is_not_confusable_with_text() {
        // A flat writer would hash `{"a": "1"}` and `{"a": 1}` alike, so a field
        // that changed from a number to a string would pass unnoticed.
        let number = hash_state(&sections(json!({"a": 1})));
        let text = hash_state(&sections(json!({"a": "1"})));
        assert_ne!(number, text);
    }

    #[test]
    fn a_hash_is_sixteen_hex_digits() {
        let hash = hash_state(&Map::new());
        assert_eq!(hash.len(), 16);
        assert!(hash.chars().all(|c| c.is_ascii_hexdigit()), "{hash}");
    }
}
