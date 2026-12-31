//! Which of the game's systems have no order between them.
//!
//! Two systems that touch the same data with no ordering edge run in whichever
//! order the executor picks. The game is then correct by luck, and the luck
//! changes when an unrelated system is added, when a machine has a different
//! core count, or when the scenario runs on CI instead of a workstation.
//!
//! Bevy already finds these. [`ScenarioPlugin`](crate::ScenarioPlugin) sets
//! `ambiguity_detection` to `LogLevel::Warn`, and the engine logs a paragraph
//! per schedule on startup — which is to say it writes them somewhere nobody
//! looks, interleaved with asset and renderer chatter, before the output the
//! run is actually read for. That is the whole reason this module exists: the
//! finding was already being produced and thrown away, so what is added here
//! is not detection but a number in the verdict line.
//!
//! ## Why this is the architecture check and not a lint
//!
//! An ambiguity is the one structural defect in a Bevy app that can be found
//! mechanically and means something specific: the schedule under-specifies the
//! game. Every other layout question — plugin granularity, module boundaries,
//! where a resource lives — is a judgement call that a tool can only pretend to
//! have an opinion about. This one has a right answer, and the engine computes
//! it.
//!
//! It is also exactly the defect that makes the rest of this crate lie. A
//! scenario's state hash is a claim that the run is reproducible; an ambiguity
//! is a documented reason it might not be. Reporting the hash while silently
//! discarding the reason to doubt it would be the worst arrangement available.

use bevy::ecs::schedule::Schedules;
use bevy::platform::collections::HashMap;
use bevy::prelude::*;

/// Names from these crates are the engine's own.
///
/// A pair where **both** systems are the engine's is not this game's business:
/// it cannot be fixed from here, it is the same on every Bevy project, and
/// reporting it would bury the pairs that can be acted on. A pair with one
/// engine system and one game system is reported, because that one is real —
/// a game system racing `bevy_time`'s or the UI's is a bug the game owns.
const ENGINE: &[&str] = &["bevy_", "bevy::"];

/// Whether every system in a rendered name belongs to the engine.
///
/// The name is not always a path. Two shapes broke a first version that just
/// tested the prefix, and both appeared on a scaffold that had no systems of
/// its own yet:
///
/// - `Pipe(bevy_state::…::last_transition, bevy_state::…::run_exit)` — a piped
///   system is named by its parts, so the string starts with `Pipe(`.
/// - `bevy_state::state_scoped::despawn_entities_on_exit_state<game::GameState>`
///   — an engine system generic over a *game* type. The game's name is in
///   there, and means nothing about who owns the system.
///
/// So: drop the generic arguments, then take every remaining path and ask
/// which crate it is rooted in. Nine pairs of engine state-transition systems
/// were being reported as the game's before this, on a game with one button.
fn engine(name: &str) -> bool {
    let bare = without_generics(name);
    let mut paths = bare
        .split(|c: char| !(c.is_alphanumeric() || c == '_' || c == ':'))
        .filter(|part| part.contains("::"))
        .peekable();
    // No path at all means an opaque name — a closure, or a system named by
    // something other than its type. Unattributable, so not the engine's.
    paths.peek().is_some()
        && paths.all(|path| ENGINE.iter().any(|prefix| path.starts_with(prefix)))
}

/// The name with every `<…>` removed, brackets balanced.
fn without_generics(name: &str) -> String {
    let mut out = String::with_capacity(name.len());
    let mut depth = 0usize;
    for c in name.chars() {
        match c {
            '<' => depth += 1,
            '>' => depth = depth.saturating_sub(1),
            _ if depth == 0 => out.push(c),
            _ => {}
        }
    }
    out
}

/// One pair of systems with conflicting access and no order between them.
pub(crate) struct Ambiguity {
    /// The schedule the pair was found in, e.g. `Update`.
    schedule: String,
    first: String,
    second: String,
    /// Components or resources both systems touch. Empty means the conflict is
    /// on the whole `World`, which is what an exclusive system conflicts on.
    conflicts: Vec<String>,
}

impl Ambiguity {
    /// One line, for a verdict that is read in a terminal and grepped in CI.
    pub(crate) fn line(&self) -> String {
        let on = if self.conflicts.is_empty() {
            "World".to_string()
        } else {
            self.conflicts.join(", ")
        };
        format!(
            "  ambiguity {} :: {} and {} both touch {on}",
            self.schedule, self.first, self.second
        )
    }
}

/// Every ambiguity the game is answerable for, across every built schedule.
///
/// Must run after the schedules have run at least once: `conflicting_systems`
/// is populated by the build, and a schedule is built the first time it runs.
/// Called from the end of a scenario, which is as late as it gets.
///
/// **Not `ConflictingSystems::to_string`.** That is the obvious call and it
/// panics here. Building a schedule moves each system out of the graph and
/// into the executable, leaving the node with an empty `inner`, so the name
/// lookup the engine's own reporter uses is only valid during the build —
/// which is where the engine calls it. After a frame has run, the names have
/// to come from the schedule side, via `Schedule::systems`.
pub(crate) fn report(world: &mut World) -> Vec<Ambiguity> {
    let mut found = Vec::new();
    // `resource_scope` rather than a borrow, because naming the conflicting
    // components needs `Components` out of the same world the schedules live in.
    world.resource_scope(|world, schedules: Mut<Schedules>| {
        for (label, schedule) in schedules.iter() {
            let pairs = schedule.graph().conflicting_systems();
            if pairs.is_empty() {
                continue;
            }
            let Ok(systems) = schedule.systems() else {
                // Never initialized, so it never ran, so its graph holds
                // nothing to report anyway.
                continue;
            };
            let names: HashMap<_, _> = systems
                .map(|(key, system)| (key, system.name().to_string()))
                .collect();
            for (a, b, conflicts) in pairs.iter() {
                let (Some(first), Some(second)) = (names.get(a), names.get(b)) else {
                    continue;
                };
                if engine(first) && engine(second) {
                    continue;
                }
                found.push(Ambiguity {
                    schedule: format!("{label:?}"),
                    first: first.clone(),
                    second: second.clone(),
                    conflicts: conflicts
                        .iter()
                        .filter_map(|id| world.components().get_name(*id))
                        .map(|name| name.to_string())
                        .collect(),
                });
            }
        }
    });
    // Stable order: the verdict is diffed between runs, and a set that comes
    // out of a graph walk is in no order anybody can rely on.
    found.sort_by(|a, b| {
        (&a.schedule, &a.first, &a.second).cmp(&(&b.schedule, &b.first, &b.second))
    });
    found
}


#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Resource, Default)]
    struct Counter(u32);

    fn writes(mut counter: ResMut<Counter>) {
        counter.0 += 1;
    }

    fn reads(counter: Res<Counter>) {
        let _ = counter.0;
    }

    fn run(app: &mut App) {
        app.update();
    }

    #[test]
    fn two_systems_racing_on_a_resource_are_reported() {
        let mut app = App::new();
        app.init_resource::<Counter>()
            .add_systems(Update, (writes, reads));
        run(&mut app);
        let found = report(app.world_mut());
        assert_eq!(found.len(), 1, "one pair, got {}", found.len());
        assert!(found[0].conflicts.iter().any(|name| name.contains("Counter")));
    }

    #[test]
    fn an_order_between_them_settles_it() {
        let mut app = App::new();
        app.init_resource::<Counter>()
            .add_systems(Update, (writes, reads).chain());
        run(&mut app);
        assert!(report(app.world_mut()).is_empty());
    }

    #[test]
    fn systems_that_share_nothing_are_not_a_pair() {
        #[derive(Resource, Default)]
        struct Other(u32);
        fn elsewhere(mut other: ResMut<Other>) {
            other.0 += 1;
        }
        let mut app = App::new();
        app.init_resource::<Counter>()
            .init_resource::<Other>()
            .add_systems(Update, (writes, elsewhere));
        run(&mut app);
        assert!(report(app.world_mut()).is_empty());
    }

    #[test]
    fn a_pair_of_engine_systems_is_not_the_games_problem() {
        // The filter is on the rendered name, so this is the honest test of it:
        // names the engine actually produces, through the same predicate the
        // report uses.
        assert!(engine("bevy_time::fixed::run_fixed_main_schedule"));
        assert!(engine("bevy::prelude::apply_deferred"));
        assert!(!engine("game::world::orbit_camera"));
        // A game crate whose name starts with the engine's would be misread.
        // Nothing stops someone naming a crate `bevy_mygame`, so the limit is
        // recorded rather than guarded against: the cost is a missed report,
        // not a wrong one.
        assert!(engine("bevy_mygame::systems::tick"));
    }

    #[test]
    fn an_engine_system_generic_over_a_game_type_is_still_the_engines() {
        // Nine of these were reported as the game's on a scaffold with one
        // button, because the game's name appears in the type argument.
        assert!(engine(
            "bevy_state::state_scoped::despawn_entities_on_exit_state<game::GameState>"
        ));
        // And the converse must still work: a game system generic over an
        // engine type is the game's.
        assert!(!engine("game::ui::sync<bevy_ui::Node>"));
    }

    #[test]
    fn a_pipe_of_engine_systems_is_the_engines_and_one_of_mine_is_mine() {
        assert!(engine(
            "Pipe(bevy_state::state::transitions::last_transition<game::GameState>, \
             bevy_state::state::transitions::run_exit<game::GameState>)"
        ));
        // One game system anywhere in the pipe makes the pair actionable.
        assert!(!engine(
            "Pipe(bevy_ecs::system::noop, game::combat::resolve)"
        ));
    }

    #[test]
    fn a_name_with_no_path_in_it_is_not_attributed_to_the_engine() {
        // A closure has no type path. Reporting it is noisier than dropping it
        // is wrong: the pair may well be the game's, and a silent drop would
        // hide it.
        assert!(!engine("{{closure}}"));
        assert!(!engine(""));
    }

    #[test]
    fn the_report_is_in_a_stable_order() {
        #[derive(Resource, Default)]
        struct Shared(u32);
        fn a(mut shared: ResMut<Shared>) {
            shared.0 += 1;
        }
        fn b(shared: Res<Shared>) {
            let _ = shared.0;
        }
        fn c(shared: Res<Shared>) {
            let _ = shared.0;
        }
        let mut first = String::new();
        for _ in 0..3 {
            let mut app = App::new();
            app.init_resource::<Shared>().add_systems(Update, (a, b, c));
            run(&mut app);
            let lines: Vec<_> = report(app.world_mut())
                .iter()
                .map(Ambiguity::line)
                .collect();
            let joined = lines.join("\n");
            if first.is_empty() {
                first = joined;
                assert!(!first.is_empty(), "expected pairs to compare");
            } else {
                assert_eq!(first, joined);
            }
        }
    }
}
