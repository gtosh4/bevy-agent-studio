//! Loading and validating a scenario file.
//!
//! Everything that can be wrong with a scenario is caught here, before the game
//! starts: a misspelled operator, a step that waits for nothing, an unknown
//! key. The alternative is a scenario that runs for its whole timeout and then
//! blames the game for a typo.

use std::path::{Path, PathBuf};

use serde::Deserialize;

use crate::predicate::Predicate;

/// Frames a step may take before it is declared failed.
///
/// Frames, not seconds, because a frame count is the same on a loaded build
/// machine as on a workstation. A wall-clock bound turns a busy CI runner into
/// a flaky suite, and a flaky suite gets disabled.
pub const DEFAULT_TIMEOUT_FRAMES: u32 = 600;

/// Keys that encode "wait a while" rather than "wait for something". Rejecting
/// them is the single most load-bearing rule in this file: a fixed delay
/// encodes an implementation detail, so it breaks when that detail changes, and
/// a delay long enough to be safe wastes the build farm. The documented
/// industry failure is a test that broke twice — once for a deferred apply,
/// once for an animation of unknown length — before the delay was removed.
const BANNED_KEYS: &[(&str, &str)] = &[
    (
        "wait_frames",
        "wait for a condition with `until`, not for a number of frames",
    ),
    (
        "wait_secs",
        "wait for a condition with `until`, not for a duration",
    ),
    (
        "wait",
        "wait for a condition with `until`, not for a number of frames",
    ),
    (
        "delay",
        "wait for a condition with `until`; a delay encodes an implementation detail",
    ),
    (
        "delay_frames",
        "wait for a condition with `until`; a delay encodes an implementation detail",
    ),
    (
        "sleep",
        "wait for a condition with `until`; a scenario never sleeps",
    ),
    (
        "frames",
        "`timeout_frames` bounds a step; it does not advance one",
    ),
];

/// A validated scenario, ready to run.
#[derive(Debug, Clone)]
pub struct Scenario {
    pub name: String,
    /// Where it was loaded from. The state dump is written beside it, so a
    /// failure leaves the evidence next to the thing that failed rather than
    /// in a temporary directory nobody looks in.
    pub path: PathBuf,
    pub seed: u64,
    /// The state hash this scenario is expected to end with. `None` means it has
    /// never been blessed, so the first run records one instead of failing.
    pub expected_hash: Option<String>,
    /// Randomise system order within the declared ordering constraints. A
    /// scenario that only passes unshuffled has ordering constraints that are
    /// correct by accident.
    pub shuffle: bool,
    pub steps: Vec<Step>,
}

#[derive(Debug, Clone)]
pub struct Step {
    pub kind: StepKind,
    pub timeout_frames: u32,
}

#[derive(Debug, Clone)]
pub enum StepKind {
    /// Poll every frame until the condition holds.
    Until(Predicate),
    /// Run a named action the game registered.
    Do(String),
    /// The condition must hold on this frame; no waiting.
    Assert(Predicate),
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawScenario {
    name: String,
    #[serde(default)]
    seed: u64,
    timeout_frames: Option<u32>,
    expected_hash: Option<String>,
    #[serde(default)]
    shuffle: bool,
    #[serde(default)]
    step: Vec<toml::Table>,
}

impl Scenario {
    pub fn load(path: &Path) -> Result<Self, String> {
        let text = std::fs::read_to_string(path)
            .map_err(|error| format!("{}: {error}", path.display()))?;
        Self::parse(&text, path)
    }

    pub fn parse(text: &str, path: &Path) -> Result<Self, String> {
        let raw: RawScenario =
            toml::from_str(text).map_err(|error| format!("{}: {error}", path.display()))?;

        // The driver addresses scenarios by file name and reports failures by
        // `name`; letting them disagree means a failure nobody can find.
        let stem = path.file_stem().unwrap_or_default().to_string_lossy();
        if !stem.is_empty() && raw.name != stem {
            return Err(format!(
                "{}: name is `{}` but the file is `{stem}.toml`; they must match",
                path.display(),
                raw.name
            ));
        }
        if raw.step.is_empty() {
            return Err(format!("{}: has no steps", path.display()));
        }

        let default_timeout = raw.timeout_frames.unwrap_or(DEFAULT_TIMEOUT_FRAMES);
        let mut steps = Vec::with_capacity(raw.step.len());
        for (index, table) in raw.step.iter().enumerate() {
            steps.push(
                parse_step(table, default_timeout)
                    .map_err(|error| format!("{}: step {index}: {error}", path.display()))?,
            );
        }

        Ok(Self {
            name: raw.name,
            path: path.to_path_buf(),
            seed: raw.seed,
            expected_hash: raw.expected_hash,
            shuffle: raw.shuffle,
            steps,
        })
    }

    /// Where the run's state dump goes: beside the scenario file, named for it.
    ///
    /// `<name>.state` is the blessed baseline a driver diffs against;
    /// `<name>.state.actual` is what this run produced.
    pub fn dump_path(&self, actual: bool) -> PathBuf {
        let suffix = if actual { "state.actual" } else { "state" };
        self.path.with_file_name(format!("{}.{suffix}", self.name))
    }

    /// Action names this scenario will call, for checking against the registry
    /// before the first frame rather than when the step is reached.
    pub fn action_names(&self) -> impl Iterator<Item = &str> {
        self.steps.iter().filter_map(|step| match &step.kind {
            StepKind::Do(name) => Some(name.as_str()),
            _ => None,
        })
    }
}

fn parse_step(table: &toml::Table, default_timeout: u32) -> Result<Step, String> {
    for (key, advice) in BANNED_KEYS {
        if table.contains_key(*key) {
            return Err(format!("`{key}` is not allowed: {advice}"));
        }
    }

    let timeout_frames = match table.get("timeout_frames") {
        None => default_timeout,
        Some(toml::Value::Integer(frames)) if *frames > 0 => *frames as u32,
        Some(_) => return Err("`timeout_frames` must be a positive whole number".to_string()),
    };

    // Checked before the verbs, so a step whose only key is `untill` is told
    // about the typo rather than told it has no verb — the second message is
    // true and useless.
    for key in table.keys() {
        if !matches!(key.as_str(), "until" | "do" | "assert" | "timeout_frames") {
            return Err(format!("`{key}` is not a step key"));
        }
    }

    let verbs: Vec<&str> = ["until", "do", "assert"]
        .into_iter()
        .filter(|verb| table.contains_key(*verb))
        .collect();
    let kind = match verbs.as_slice() {
        ["until"] => StepKind::Until(predicate(table, "until")?),
        ["assert"] => StepKind::Assert(predicate(table, "assert")?),
        ["do"] => StepKind::Do(string(table, "do")?),
        [] => {
            return Err(
                "needs one of `until` (wait for a condition), `do` (run an action) or `assert`"
                    .to_string(),
            );
        }
        many => {
            // Two verbs in one step would need an order between them, and any
            // order chosen here would be a rule nobody reading the file knows.
            return Err(format!(
                "has {} verbs ({}); a step does exactly one thing",
                many.len(),
                many.join(", ")
            ));
        }
    };

    Ok(Step {
        kind,
        timeout_frames,
    })
}

fn string(table: &toml::Table, key: &str) -> Result<String, String> {
    match table.get(key) {
        Some(toml::Value::String(text)) => Ok(text.clone()),
        _ => Err(format!("`{key}` must be a string")),
    }
}

fn predicate(table: &toml::Table, key: &str) -> Result<Predicate, String> {
    Predicate::parse(&string(table, key)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parse(body: &str) -> Result<Scenario, String> {
        Scenario::parse(body, Path::new("sample.toml"))
    }

    #[test]
    fn a_fixed_delay_is_rejected_by_name() {
        // The rule exists because the alternative passes review: a one-frame
        // delay looks harmless and is the documented way these suites rot.
        let error = parse(
            r#"
            name = "sample"
            [[step]]
            wait_frames = 3
            "#,
        )
        .expect_err("delay step");
        assert!(error.contains("wait_frames"), "{error}");
        assert!(error.contains("until"), "{error}");
    }

    #[test]
    fn a_step_must_do_exactly_one_thing() {
        let empty = parse("name = \"sample\"\n[[step]]\n").expect_err("no verb");
        assert!(empty.contains("until"), "{empty}");

        let both = parse(
            r#"
            name = "sample"
            [[step]]
            do = "jump"
            assert = "score.value == 1"
            "#,
        )
        .expect_err("two verbs");
        assert!(both.contains("exactly one"), "{both}");
    }

    #[test]
    fn a_misspelled_key_fails_instead_of_being_ignored() {
        let error = parse(
            r#"
            name = "sample"
            [[step]]
            untill = "score.value == 1"
            "#,
        )
        .expect_err("typo");
        assert!(error.contains("untill"), "{error}");
    }

    #[test]
    fn the_name_must_match_the_file() {
        let error =
            parse("name = \"other\"\n[[step]]\nuntil = \"a exists\"\n").expect_err("name mismatch");
        assert!(error.contains("sample.toml"), "{error}");
    }

    #[test]
    fn a_valid_scenario_keeps_its_defaults_and_overrides() {
        let scenario = parse(
            r#"
            name = "sample"
            seed = 7
            timeout_frames = 120
            expected_hash = "0123456789abcdef"

            [[step]]
            do = "hit"

            [[step]]
            until = "player.health < 100"
            timeout_frames = 30

            [[step]]
            assert = "score.value == 1"
            "#,
        )
        .expect("valid");

        assert_eq!(scenario.seed, 7);
        assert_eq!(scenario.expected_hash.as_deref(), Some("0123456789abcdef"));
        assert_eq!(scenario.steps[0].timeout_frames, 120);
        assert_eq!(scenario.steps[1].timeout_frames, 30);
        assert_eq!(scenario.action_names().collect::<Vec<_>>(), ["hit"]);
    }

    #[test]
    fn the_scenario_a_new_game_is_scaffolded_with_is_valid() {
        // The template's game needs a GPU to run, so nothing else in this repo
        // ever loads the file it ships. A scaffold whose one scenario does not
        // parse is a scaffold that teaches the format wrong.
        //
        // Found by walking up rather than by a fixed relative path: a game repo
        // consumes this crate through `.toolkit/`, where the templates
        // directory is genuinely absent and there is nothing to check.
        let Some(path) = Path::new(env!("CARGO_MANIFEST_DIR"))
            .ancestors()
            .map(|dir| dir.join("templates/game/scenarios/boots-and-orbits.toml"))
            .find(|candidate| candidate.is_file())
        else {
            return;
        };
        let scenario = Scenario::load(&path).expect("template scenario loads");
        assert_eq!(scenario.name, "boots-and-orbits");
        assert!(!scenario.steps.is_empty());
    }

    #[test]
    fn an_empty_scenario_is_not_a_passing_scenario() {
        // A file with no steps would otherwise print `SCENARIO ok` and prove
        // nothing, which is worse than failing.
        let error = parse("name = \"sample\"\n").expect_err("no steps");
        assert!(error.contains("no steps"), "{error}");
    }
}
