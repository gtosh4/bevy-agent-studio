//! A hash of the state the game published, and the dump that explains it.
//!
//! Asserting on a handful of fields catches the bug the author thought of.
//! Hashing the whole published state catches the ones nobody thought of,
//! including the class a scenario suite exists to catch: a change that makes
//! the simulation stop being deterministic.
//!
//! **A hash alone is not a diagnosis.** `expected 9ff6…, got 7a76…` says
//! something changed and nothing about what, and the next move is to read the
//! whole scenario by hand. So the hash is taken over a **dump**: the same
//! traversal, transcribed one line per field. Two dumps diffed name the field,
//! and because the hash is computed from the dump text there is no way for the
//! two to disagree about what was hashed.
//!
//! The dump covers exactly the snapshot sections the game publishes. That is a
//! real limit and it is the right one: dumping the raw world would make every
//! hash change whenever any component gained a field, which is how a hash check
//! becomes a thing people re-bless without reading.

use std::fmt::Write as _;

use serde_json::{Map, Value};

/// One line per leaf, sorted, deepest path first in document order:
///
/// ```text
/// line.running = true
/// output.count = 3
/// wave.0 = 41
/// ```
///
/// Sorted by key at every level. `serde_json::Map` is a `BTreeMap` by default,
/// but any crate in the graph can turn on `preserve_order` and make it
/// insertion-ordered, at which point two runs that published the same state in
/// a different order would differ. Sorting here makes that impossible rather
/// than unlikely.
pub fn dump_state(sections: &Map<String, Value>) -> String {
    let mut out = String::new();
    write_leaves(
        &Value::Object(sections.clone()),
        &mut String::new(),
        &mut out,
    );
    out
}

/// FNV-1a over the dump. The hash needs to be stable across runs and across
/// machines running the same binary, not cryptographic; a scenario hash is a
/// tripwire, not a signature.
pub fn hash_state(sections: &Map<String, Value>) -> String {
    hash_dump(&dump_state(sections))
}

pub fn hash_dump(dump: &str) -> String {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in dump.as_bytes() {
        hash ^= u64::from(*byte);
        hash = hash.wrapping_mul(0x1000_0000_01b3);
    }
    format!("{hash:016x}")
}

fn write_leaves(value: &Value, path: &mut String, out: &mut String) {
    match value {
        Value::Object(map) if !map.is_empty() => {
            let mut keys: Vec<&String> = map.keys().collect();
            keys.sort_unstable();
            for key in keys {
                let mark = path.len();
                if mark > 0 {
                    path.push('.');
                }
                path.push_str(key);
                if let Some(child) = map.get(key) {
                    write_leaves(child, path, out);
                }
                path.truncate(mark);
            }
        }
        Value::Array(items) if !items.is_empty() => {
            for (index, item) in items.iter().enumerate() {
                let mark = path.len();
                if mark > 0 {
                    path.push('.');
                }
                let _ = write!(path, "{index}");
                write_leaves(item, path, out);
                path.truncate(mark);
            }
        }
        // An empty container is a leaf: a list that emptied is a change, and a
        // dump that omitted it would hash the same as one that never had it.
        other => {
            let rendered = match other {
                Value::Object(_) => "{}".to_string(),
                Value::Array(_) => "[]".to_string(),
                // The JSON encoding, so a field that changed from the number 1
                // to the string "1" is a different line rather than the same one.
                scalar => scalar.to_string(),
            };
            let name = if path.is_empty() { "." } else { path.as_str() };
            let _ = writeln!(out, "{name} = {rendered}");
        }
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
    fn a_dump_names_the_field_that_changed() {
        // The whole reason the hash is taken over a dump: `expected 9ff6, got
        // 7a76` is not a diagnosis, and two of these diffed are.
        let before = dump_state(&sections(
            json!({"line": {"running": true}, "output": {"count": 3}}),
        ));
        let after = dump_state(&sections(
            json!({"line": {"running": true}, "output": {"count": 4}}),
        ));
        assert_eq!(before, "line.running = true\noutput.count = 3\n");
        assert_eq!(after, "line.running = true\noutput.count = 4\n");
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
    fn an_emptied_container_is_still_a_line() {
        // A list that emptied is a change. Omitting it would hash the same as a
        // run where the section never existed.
        let emptied = dump_state(&sections(json!({"queue": []})));
        assert_eq!(emptied, "queue = []\n");
        assert_ne!(
            hash_state(&sections(json!({"queue": []}))),
            hash_state(&Map::new())
        );
    }

    #[test]
    fn the_hash_is_the_hash_of_the_dump() {
        // There is no second traversal to drift from the first.
        let state = sections(json!({"a": {"b": [1, 2]}}));
        assert_eq!(hash_state(&state), hash_dump(&dump_state(&state)));
    }

    #[test]
    fn a_hash_is_sixteen_hex_digits() {
        let hash = hash_state(&Map::new());
        assert_eq!(hash.len(), 16);
        assert!(hash.chars().all(|c| c.is_ascii_hexdigit()), "{hash}");
    }
}
