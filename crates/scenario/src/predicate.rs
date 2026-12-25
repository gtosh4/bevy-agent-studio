//! A deliberately tiny predicate language over the game's published snapshot.
//!
//! `output.count < 50`, `phase == "Running"`, `boss exists`. The paths belong to
//! whatever the game chose to publish; this module knows only how to walk them.
//! That is the whole grammar, and the smallness is the design: a scenario file
//! is written and read by agents, so every construct that could be misread will
//! be. There are no boolean operators — a step that needs two conditions is two
//! steps, which also reports *which* one timed out.
//!
//! The one subtle rule is the difference between absent and wrong:
//!
//! - A path that does not resolve is **false**, not an error. A section the game
//!   has not published yet is the normal state of a condition being waited on.
//! - A path that resolves to the wrong *kind* of value is an **error**. Asking
//!   whether a string is less than 50 is a mistake in the scenario, and
//!   answering "false" would hide it until the step times out with a message
//!   blaming the game.

use serde_json::Value;

/// One parsed condition, with the text it was parsed from so a failure can
/// quote the scenario rather than a reconstruction of it.
#[derive(Debug, Clone)]
pub struct Predicate {
    src: String,
    path: Vec<String>,
    test: Test,
}

#[derive(Debug, Clone)]
enum Test {
    Exists,
    Cmp(Op, Lit),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Op {
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
}

#[derive(Debug, Clone, PartialEq)]
enum Lit {
    Num(f64),
    Str(String),
    Bool(bool),
    Null,
}

impl Predicate {
    /// Parse, or explain the problem in terms a scenario author can act on.
    pub fn parse(src: &str) -> Result<Self, String> {
        let trimmed = src.trim();
        let (head, rest) = match trimmed.split_once(char::is_whitespace) {
            Some(split) => split,
            None => {
                return Err(format!(
                    "`{trimmed}` is not a condition: expected `<path> <op> <value>` or `<path> exists`"
                ));
            }
        };
        let path = parse_path(head)?;
        let rest = rest.trim();

        if rest == "exists" {
            return Ok(Self {
                src: trimmed.to_string(),
                path,
                test: Test::Exists,
            });
        }

        let (op_src, value_src) = match rest.split_once(char::is_whitespace) {
            Some(split) => split,
            None => {
                return Err(format!(
                    "`{trimmed}` is missing a value after `{rest}`; write `{head} {rest} <value>`"
                ));
            }
        };
        let op = match op_src {
            "==" => Op::Eq,
            "!=" => Op::Ne,
            "<" => Op::Lt,
            "<=" => Op::Le,
            ">" => Op::Gt,
            ">=" => Op::Ge,
            "=" => {
                return Err("`=` is not an operator here; use `==` for equality".to_string());
            }
            other => {
                return Err(format!(
                    "`{other}` is not an operator; expected one of == != < <= > >= or `exists`"
                ));
            }
        };

        Ok(Self {
            src: trimmed.to_string(),
            path,
            test: Test::Cmp(op, parse_lit(value_src.trim())?),
        })
    }

    /// The text this was parsed from.
    pub fn source(&self) -> &str {
        &self.src
    }

    /// `Ok(false)` means "not yet"; `Err` means the condition can never be
    /// answered and the scenario, not the game, is wrong.
    pub fn eval(&self, root: &Value) -> Result<bool, String> {
        let Some(found) = resolve(root, &self.path) else {
            return Ok(false);
        };
        match &self.test {
            Test::Exists => Ok(true),
            Test::Cmp(op, lit) => compare(&self.src, found, *op, lit),
        }
    }
}

fn parse_path(src: &str) -> Result<Vec<String>, String> {
    if src.is_empty() {
        return Err("a condition starts with a snapshot path, such as `player.health`".to_string());
    }
    let parts: Vec<String> = src.split('.').map(str::to_string).collect();
    if parts.iter().any(String::is_empty) {
        return Err(format!("`{src}` has an empty path segment"));
    }
    Ok(parts)
}

fn parse_lit(src: &str) -> Result<Lit, String> {
    if let Some(inner) = src.strip_prefix('"').and_then(|s| s.strip_suffix('"')) {
        return Ok(Lit::Str(inner.to_string()));
    }
    match src {
        "true" => Ok(Lit::Bool(true)),
        "false" => Ok(Lit::Bool(false)),
        "null" => Ok(Lit::Null),
        _ => src.parse::<f64>().map(Lit::Num).map_err(|_| {
            format!("`{src}` is not a value; write a number, true, false, null, or \"text\"")
        }),
    }
}

/// Walks object keys and array indices. A segment that is a number indexes an
/// array, so `enemies.0.hp` works without a second syntax.
fn resolve<'v>(root: &'v Value, path: &[String]) -> Option<&'v Value> {
    let mut here = root;
    for segment in path {
        here = match here {
            Value::Object(map) => map.get(segment)?,
            Value::Array(items) => items.get(segment.parse::<usize>().ok()?)?,
            _ => return None,
        };
    }
    Some(here)
}

fn compare(src: &str, found: &Value, op: Op, lit: &Lit) -> Result<bool, String> {
    match lit {
        Lit::Num(want) => {
            let Some(got) = found.as_f64() else {
                return Err(mismatch(src, found, "a number"));
            };
            Ok(match op {
                Op::Eq => got == *want,
                Op::Ne => got != *want,
                Op::Lt => got < *want,
                Op::Le => got <= *want,
                Op::Gt => got > *want,
                Op::Ge => got >= *want,
            })
        }
        Lit::Str(want) => {
            let Some(got) = found.as_str() else {
                return Err(mismatch(src, found, "a string"));
            };
            equality(src, op, got == want.as_str())
        }
        Lit::Bool(want) => {
            let Some(got) = found.as_bool() else {
                return Err(mismatch(src, found, "true or false"));
            };
            equality(src, op, got == *want)
        }
        Lit::Null => equality(src, op, found.is_null()),
    }
}

fn equality(src: &str, op: Op, equal: bool) -> Result<bool, String> {
    match op {
        Op::Eq => Ok(equal),
        Op::Ne => Ok(!equal),
        // Ordering two strings would silently answer a question nobody meant to
        // ask: `phase > "Playing"` is alphabetical, never what the author wanted.
        _ => Err(format!(
            "`{src}` orders a value that has no order; use == or != here"
        )),
    }
}

fn mismatch(src: &str, found: &Value, wanted: &str) -> String {
    format!(
        "`{src}` compares against {wanted}, but the snapshot holds {}",
        kind_of(found)
    )
}

fn kind_of(value: &Value) -> &'static str {
    match value {
        Value::Null => "null",
        Value::Bool(_) => "true or false",
        Value::Number(_) => "a number",
        Value::String(_) => "a string",
        Value::Array(_) => "a list",
        Value::Object(_) => "a section",
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn snapshot() -> Value {
        json!({
            "player": {"health": 70.0, "name": "Ava", "alive": true},
            "enemies": [{"hp": 3}, {"hp": 0}],
            "phase": "Playing",
        })
    }

    #[test]
    fn a_missing_path_is_not_yet_rather_than_an_error() {
        // Every `until` step evaluates against a snapshot that does not hold the
        // thing it waits for; if that were an error no scenario could wait.
        let predicate = Predicate::parse("boss.health < 10").expect("parses");
        assert_eq!(predicate.eval(&snapshot()), Ok(false));
        assert_eq!(
            Predicate::parse("boss exists")
                .expect("parses")
                .eval(&snapshot()),
            Ok(false)
        );
    }

    #[test]
    fn a_wrong_kind_of_value_is_an_error_not_a_false() {
        // Answering `false` here would blame the game for a mistake in the
        // scenario, and only after the step burned its whole timeout.
        let predicate = Predicate::parse("player.name < 50").expect("parses");
        let error = predicate.eval(&snapshot()).expect_err("mismatched kinds");
        assert!(error.contains("a number"), "{error}");
        assert!(error.contains("a string"), "{error}");
    }

    #[test]
    fn strings_and_booleans_refuse_to_be_ordered() {
        let error = Predicate::parse("phase > \"Playing\"")
            .expect("parses")
            .eval(&snapshot())
            .expect_err("ordering a string");
        assert!(error.contains("no order"), "{error}");
    }

    #[test]
    fn comparisons_and_paths_work_as_written() {
        let cases = [
            ("player.health < 100", true),
            ("player.health <= 70", true),
            ("player.health > 70", false),
            ("player.alive == true", true),
            ("phase == \"Playing\"", true),
            ("phase != \"Menu\"", true),
            ("enemies.1.hp == 0", true),
            ("player exists", true),
        ];
        for (src, want) in cases {
            let got = Predicate::parse(src)
                .unwrap_or_else(|error| panic!("{src}: {error}"))
                .eval(&snapshot());
            assert_eq!(got, Ok(want), "{src}");
        }
    }

    #[test]
    fn a_misspelled_condition_explains_itself() {
        for src in [
            "player.health = 5",
            "player.health",
            "player..health < 1",
            "player.health ~ 5",
        ] {
            let error = Predicate::parse(src).expect_err(src);
            assert!(!error.is_empty(), "{src}");
        }
        let error = Predicate::parse("player.health = 5").expect_err("single equals");
        assert!(error.contains("=="), "{error}");
    }
}
