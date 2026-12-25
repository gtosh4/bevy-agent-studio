# Bevy-specific agent/LLM prior art, and the knowledge-currency problem

Research date: **2026-12-24**. Target: Bevy **0.20.1**, Rust 1.98, Linux/x86-64.
Scope: Bevy itself and model-knowledge staleness. Sibling agents cover other engines,
general agent architecture, generative art, PM/narrative, and verification technique.

Everything marked **[verified]** was checked against a primary source or the vendored
crate sources on this machine. **[unverified]** means single-source or inferred.

---

## 0. Executive answer to the two questions that matter

**(a) Has anyone built agent tooling for Bevy?** Yes — more than I expected, but it is
shallow, recent, and concentrated in **four** artifacts, only one of which is
load-bearing software rather than prose:

| Artifact | What it is | Stars | Bevy | Verdict |
|---|---|---|---|---|
| [`natepiano/bevy_brp`](https://github.com/natepiano/bevy_brp) (`bevy_brp_mcp` + `bevy_brp_extras`) | MCP server driving a live Bevy app over BRP | 91 | **0.20.1** | **Real, maintained, reusable.** The find of this research. |
| [`chrisgliddon/bevy-skills`](https://github.com/chrisgliddon/bevy-skills) | 30+ Claude/Cursor/Codex skills for Bevy 0.20, compile-checked | 48 | **0.20** | **Real, directly comparable prior art.** Steal its verification mechanism. |
| [`JedimEmO/mathias-agent-toolbox`](https://github.com/jedimemo/mathias-agent-toolbox) | `bevy-api` + `bevy-debug-inspection` skills in a plugin marketplace | 1 | **0.20** | Thin adoption, but two genuinely good ideas. |
| [`jwhelland/bevy-dev-skill`](https://github.com/jwhelland/bevy-dev-skill) | Single Bevy skill + 17 reference files, offline-first | 0 | 0.19 (stale) | Zero adoption; best *procedure* writing of the four. |

Everything else is absent. There is **no** Bevy equivalent of the Unity/Unreal/Godot
editor-automation MCP ecosystem, no Bevy-specific agent benchmark, no "AI-assisted Bevy"
blog post by someone who shipped a game that way that I could find. See §1.4 for the
honest contrast.

**(b) The cheapest reliable procedure for establishing a current Bevy fact.** It is a
four-rung ladder that costs milliseconds and never touches the network, because **the
complete, exact, pinned Bevy source is already on this machine**. See §2.6 for the rule
text and §2.7 for the script. Short version:

> Never recall a Bevy API. `rg` the vendored source at the pinned version, read the
> example that uses it, then let `cargo check` arbitrate. Web search is the *last*
> resort and is actively harmful (§5).

---

## 1. Does anyone else do this for Bevy?

### 1.1 `bevy_brp_mcp` — the one piece of real software

**Primary sources:**
- Repo: <https://github.com/natepiano/bevy_brp> (monorepo; 91★, 15 forks, 1 open issue)
- Crate: <https://crates.io/crates/bevy_brp_mcp> · docs <https://docs.rs/crate/bevy_brp_mcp/latest>
- MCP README (tool surface): <https://raw.githubusercontent.com/natepiano/bevy_brp/main/mcp/README.md>
- **Dead link to avoid:** `natepiano/bevy_brp_mcp-ARCHIVED` is the old standalone repo.
  Content there is stale; the live code is in the monorepo's `mcp/` and `extras/`.

**Maintenance status [verified]** — via crates.io API, release cadence tracks Bevy closely:

| `bevy_brp_mcp` | published | requires |
|---|---|---|
| 0.24.1 | **2026-12-19** (5 days ago) | `bevy ^0.20.1` |
| 0.24.0 | 2026-12-01 | `bevy ^0.20.1` |
| 0.23.0 | 2026-10-09 (**1 day after Bevy 0.20.0**) | `bevy ^0.20.0` |
| 0.22.10 | 2026-10-06 | `bevy ^0.19.1` |

A documented compatibility table maps 0.16→0.1, 0.17→0.17.2, 0.18→0.19.0, 0.19→0.22.10,
**0.20→0.24.x**. This is not a three-star README; it is a maintained tool that shipped for
0.20 within a day of the engine release. Judgment: **usable now, on our pinned version.**

**Architecture.** Two halves:
1. `bevy_brp_mcp` — a stdio MCP server you `cargo install`, configured once in
   `~/.claude.json`. It is a *client* of BRP; it does not need to be compiled into the game.
2. `bevy_brp_extras` — an optional **plugin you add to your game** (`BrpExtrasPlugin`)
   that registers extra BRP methods the engine does not ship.

The game needs `bevy`'s `bevy_remote` feature and `RemotePlugin`. That is the whole
integration cost.

**Tool surface [verified from README]:**

- *Core ECS over BRP*: spawn/despawn/query entities; get/insert/list/remove/**mutate**
  components; same for resources; `world_query` with filters; reparent; `rpc_discover`.
- `brp_type_guide` — returns the correct **JSON shape** for spawning/inserting/mutating a
  reflected type, including valid mutation paths. This exists because BRP's JSON encoding
  of a reflected Rust type is non-obvious and an agent otherwise guesses wrong. *This is
  the most agent-aware design decision in the whole Bevy agent ecosystem.*
- `world_find_entities_by_name` — exact/prefix/suffix/contains match on `Name`, returns
  canonical `u64` entity IDs. Built on plain `world.query`; needs only `RemotePlugin` and a
  reflected `Name`. Solves "the agent has no stable handle on an entity".
- *App lifecycle*: `brp_list_bevy` (discover apps **and examples** in the workspace),
  `brp_launch`, build-status checks, `read_log`. Critically: **stdout is captured to a temp
  file and the agent is handed a path**, so launching a game does not block the agent on a
  foreground process. That is exactly the problem `scripts/env/run_app.sh --expect` solves
  here, solved a different way.
- *Watching*: `world_get_components_watch`, `watch_list` — streaming component change
  observation.
- *Via `bevy_brp_extras`*: `screenshot` (full window, camera viewport, **entity-ID crop**, or
  crop by unique `Name`), `start_recording`/`stop_recording` (MP4 via ffmpeg, reports a
  `repeated_frames` lateness count), `send_keys`, `type_text` (one char per two frames),
  full mouse (`click`, `double_click`, `send_mouse_button`, `move`, `drag`, `scroll`),
  trackpad gestures, **simulated gamepad** (`connect_gamepad`, `send_gamepad_button`,
  `set_gamepad_button` with analog values, `set_gamepad_axis`), `get_diagnostics` (FPS /
  frame time), `set_window_title`, `shutdown` (graceful).
- *Agent tool registration* (new): an app can publish a **curated subset** of its own BRP
  methods as an agent-facing catalog (`brp_list_agent_tools`), each entry carrying a
  name, description, backing BRP method, and optional JSON schemas; the agent then calls
  `brp_execute`. The catalog is validated against the live `RemoteMethods` resource on
  every request and fails closed (no partial list) with stable `name`/`method`/`reason`
  error fields.

**Honest limitations [verified from README]:**
- `rpc_discover` in Bevy 0.20 "reports method names but not descriptions or
  parameter/result schemas" — so generic discovery is weak; the curated catalog exists to
  work around that.
- Screenshot success "does not assert that scene content is nonuniform… a minimized,
  hidden, or fully occluded primary-window surface may legitimately produce a black image".
  The tool is honest that a green result is not a visual assertion. **This matters for us:
  it means BRP screenshots are not a substitute for the `--expect` marker discipline.**
- Entity screenshots crop the *composited* result, so overlapping layers bleed in.
- Camera inference only works when exactly one camera is eligible — "Bevy has no universal
  primary camera".
- Recording needs `ffmpeg` on the app host and the `recording` feature.

**Transferable mechanism, concretely:**
> Compile a thin dev-only plugin into the game that exposes (i) a reflected ECS over
> JSON-RPC, (ii) synthetic input injection, and (iii) screenshot-to-path. Then the agent's
> verification loop is `launch → query world state → inject input → query again → assert`,
> which is a *semantic* assertion about ECS state rather than a pixel diff or a log grep.
> The `brp_type_guide` idea generalizes: **when an agent must produce a serialized value
> for a type it cannot see, give it a tool that returns the schema rather than hoping it
> guesses.**

**Reuse decision for this repo.** Adopt rather than rebuild. Two caveats: it is a
*global* `cargo install` + `~/.claude.json` MCP entry (not vendored into the repo), and
`bevy_brp_extras` is a compile-time dependency of the game, so it must be feature-gated
out of release builds.

### 1.2 Bevy ships its own agent-shaped integration test [verified]

`bevy-0.20.1/examples/remote/` contains `server.rs`, `client.rs`, `app_under_test.rs`, and
**`integration_test.rs`**. The last one is an official, first-party demonstration of
exactly the pattern above: a separate binary connects over BRP, uses `BRP_QUERY_METHOD`
to find a `FeathersButton`, reads its `UiGlobalTransform` to get screen position, injects
a `WindowEvent` mouse click, and captures a `Screenshot` to verify.

Imports confirm the 0.20 API surface: `bevy::remote::builtin_methods::{BrpQuery,
BrpQueryFilter, BrpQueryParams, BrpSpawnEntityParams, BrpWriteMessageParams,
BrpObserveParams, ComponentSelector, BRP_QUERY_METHOD, BRP_SPAWN_ENTITY_METHOD,
BRP_WRITE_MESSAGE_METHOD, BRP_OBSERVE_METHOD}`, plus `bevy::remote::http::{DEFAULT_ADDR,
DEFAULT_PORT}` (15702).

Note `BRP_WRITE_MESSAGE_METHOD` and `BRP_OBSERVE_METHOD` — 0.20 BRP can **write a
`Message` into the app and observe events**, not just read components. That is a cleaner
test actuator than synthetic input for logic-level assertions.

**Transferable mechanism:** we do not need to invent a harness shape. Copy
`examples/remote/integration_test.rs` as the skeleton: a `#[test]`-or-bin client that
drives the app under test over BRP and asserts on query results. It is first-party, so it
cannot drift from the engine.

**Caveat:** it is `ureq`-based blocking HTTP against a *separately launched* app, and
assumes a window exists. Our lavapipe/headless path and the SIGSEGV-after-`AppExit`
problem are still ours to solve; BRP does not help with teardown crashes, because the
assertion happens while the app is alive — which, arguably, is the point and is *better*
than asserting on exit.

### 1.3 Published Bevy skills / rule-sets

**`chrisgliddon/bevy-skills` (48★, 8 forks, 3 issues, MIT, Bevy 0.20)** — the closest thing
to a competitor to this project's skill layer. Explicitly "inspired by
[pixijs/pixijs-skills]". Ships `.claude-plugin/`, `.cursor-plugin/`,
`.github/copilot-instructions.md`, `AGENTS.md`, `CLAUDE.md`, and 30+ skills under
`skills/<name>/SKILL.md` with `references/` subdirectories and, in some cases, `scripts/`
and `tests/` (e.g. `bevy-a11y` ships `check_contrast.py`, `validate_captions.py`,
`audit_input_map.py` plus pytest fixtures).

Structure worth noting:
- A **router skill** (`skills/bevy/SKILL.md`) that pins Bevy 0.20 and dispatches to
  siblings. "Load `skills/bevy/SKILL.md` first."
- **Three separate migration skills**, one per hop: `bevy-migration-0-17-to-0-18`,
  `-0-18-to-0-19`, `-0-19-to-0-20`. Migration is treated as first-class skill content, not
  an appendix.
- Topic skills split finely: `bevy-ecs-components` / `-queries` / `-systems` are three
  skills, not one ECS skill.
- `scripts/lint-skills.py` — strict YAML frontmatter linting, in CI.

**The mechanism worth stealing, stated concretely:**
> Every Rust code block in every `SKILL.md` and `references/*.md` is mirrored into
> `examples/<skill_name>.rs` in a **sibling crate**
> ([`bevy-skills-tester`](https://github.com/chrisgliddon/bevy-skills-tester)) pinned to
> `bevy = "0.20"` with a `rust-toolchain.toml`, and CI runs `cargo check --examples`.
> Third-party crates (rapier, hanabi, block-mesh, serde) are **stubbed inside the
> examples on purpose** so the harness does not inherit the ecosystem's version lag.

That last clause is the clever bit and the reason the harness stays green. It means skill
prose about Bevy is compile-verified, while skill prose about third-party crates is not —
an honest and cheap split. `bevy-skills-tester` itself has 0 stars, which tells you the
verification rig is invisible to users and purely an authoring discipline.

**Assessment:** 48 stars with 8 forks is modest but real adoption — the only Bevy agent
content with any. It is current to 0.20. We should assume overlap and **differentiate on
the things it does not have**: a running-app verification loop (it has none; no BRP
integration anywhere in its skill list), determinism/headless discipline, and
project-process agents (PM/design/art/writing).

**`JedimEmO/mathias-agent-toolbox` (1★)** — a Claude Code *and* Codex plugin marketplace.
Two Bevy skills:
- `bevy-api` ("Bevy API: what is current, and how to check") —
  <https://jedimemo.github.io/mathias-agent-toolbox/bevy/skills/bevy-api/SKILL.html>
- `bevy-debug-inspection` ("Agent-Readable Runtime Diagnosis") —
  <https://jedimemo.github.io/mathias-agent-toolbox/bevy/skills/bevy-debug-inspection/SKILL.html>

One star = no adoption. But the content is 0.20-current and contains three ideas worth
lifting (§2.3, §2.4, §3.0).

**`jwhelland/bevy-dev-skill` (0★, Bevy 0.19)** — one `SKILL.md` + 17 `references/*.md`.
Zero adoption and **already a version stale**, which is itself the most useful datum in
this report: *a skill written to solve API staleness went stale in one release cycle.*
Its `offline-docs.md` has the best-articulated version of the currency procedure I found
anywhere (§2.5).

**Real Bevy game repos with agent config [verified they exist]:**
- [`jan-xyz/walking-in-bevy`](https://github.com/jan-xyz/walking-in-bevy/blob/main/AGENTS.md)
  — multiplayer Bevy + Avian + lightyear + leafwing, workspace with
  `shared`/`server`/`client`. Genuinely good AGENTS.md (§4.3).
- [`AnthonE/Gates`](https://github.com/AnthonE/Gates) — survival game, native Bevy client,
  "Deterministic core that doubles as an RL environment. Open source, built in public by
  humans and agents." Has both `CLAUDE.md` ("the whole process, on one page") and
  `AGENTS.md`. **Nearest neighbour to this project's ambitions.** [unverified: I did not
  read its CLAUDE.md contents.]
- [`paulrobello/hex-world`](https://github.com/paulrobello/hex-world) — Bevy/WebGPU, ships
  `AGENTS.md`, `CLAUDE.md`, `DESIGN.md`, `PRD.md`, `PRODUCT.md`, `handoff.md`.
- [`bytemeadow/godot-bevy`](https://github.com/bytemeadow/godot-bevy/blob/main/AGENTS.md) —
  Bevy-in-Godot bridge; its AGENTS.md has a nice "run a deslop pass after work" rule
  (strip session-narrative comments, dead code, unused imports from the diff).
- [`agentkitco/agent-config-templates`](https://github.com/agentkitco/agent-config-templates/blob/main/stack-starters/AGENTS.bevy.md)
  — a generic `AGENTS.bevy.md` stack starter. [unverified: contents not read; generic
  template repos are usually low-signal.]

### 1.4 Honest contrast with Unity / Unreal / Godot

Siblings cover those engines; the contrast only:

The other engines' agent tooling is **editor automation** — an MCP server talks to a
long-lived, introspectable editor process that owns the scene graph, the asset database,
and a play-mode toggle. Bevy has **no editor**. There is nothing to automate. The entire
Bevy agent surface therefore collapses onto two things: (1) source code, and (2) a running
app reachable over BRP. That is why the Bevy side is thin — not (only) because Bevy is
less popular, but because **two-thirds of what an engine MCP server normally does has no
referent in Bevy.**

Consequences specific to us:
- There is no "open the scene and look at it". Scene content is Rust code, or BSN, or a
  glTF asset. Reading it is a code-reading problem, which agents are good at.
- There is no play-mode/edit-mode split, so "run the game" is `cargo run`, which is slow
  (compile) and which is the dominant cost in any agent loop. **Compile time, not API
  access, is the Bevy-specific bottleneck.** (Mitigations are standard: `opt-level=1` for
  the workspace + `3` for deps, lld, `dynamic_linking` for dev only, `cargo check` over
  `cargo build` wherever an answer permits.)
- Conversely, Bevy's reflection + BRP give *better* programmatic world access than a GUI
  editor would, and `bevy_brp_mcp` already exploits it.

**"Nobody has done this" is accurate for:** Bevy-specific agent evaluation/benchmarks;
agent-driven Bevy asset pipelines; any published multi-agent Bevy production system;
Bevy-specific fine-tunes or retrieval indices. I found zero evidence of any of these.

---

## 2. The knowledge-currency problem

### 2.0 First: correct a false premise

The briefing cites "`EventWriter` → `MessageWriter` in 0.20". **That is wrong, and the
error is instructive.** The Event/Message split landed in **0.17**, not 0.20.

- Official: <https://bevy.org/learn/migration-guides/0-16-to-0-17/> — "`Event` has been
  split into `Message` (for buffered events) and `Event` (for observers)".
- Release notes: <https://bevy.org/news/bevy-0-17>
- The final rename PR: [bevyengine/bevy#20953 "BufferedEvent -> Message Rename"](https://github.com/bevyengine/bevy/pull/20953)
  (merged 2025-09-10, by cart).
- **[verified locally]** `rg 'EventWriter|EventReader'` over
  `~/.cargo/registry/src/*/bevy_ecs-0.20.1/src` → **no matches**. Only
  `bevy_ecs-0.20.1/src/message/message_writer.rs:62 pub struct MessageWriter<'w, M: Message>`
  and `message_reader.rs:34 pub struct MessageReader<'w, 's, M: Message>`.

So by 0.20 the rename is three releases old and settled. The lesson: **even a human
writing a brief about API staleness mis-dated a rename by three releases.** Any skill
content that asserts "X changed in version N" must carry a citation, and the version
number must be checkable. A trap attributed to the wrong version is worse than no trap
documented, because it teaches the agent a false model of what is current.

**Trap for our own skill authoring:** a web search for `EventWriter bevy` right now
returns `https://docs.rs/bevy/latest/bevy/prelude/struct.EventWriter.html` as a live
result. docs.rs `/latest/` URLs are *not* latest in search-engine caches, and search
snippets will cheerfully present a type that no longer exists. See §5.

### 2.1 How Bevy authors migration guides — the machinery [verified]

**Location (note the underscore; `release-content/` without it 404s):**
- Process: <https://github.com/bevyengine/bevy/blob/main/_release-content/migration_guides.md>
- Template: <https://github.com/bevyengine/bevy/blob/main/_release-content/migration_guides_template.md>
- Drafts: `bevyengine/bevy/_release-content/migration-guides/*.md`
- Tracking issue for the whole in-repo system: [bevy#18441](https://github.com/bevyengine/bevy/issues/18441)

**The process.** A PR labelled `M-Migration-Guide` must add or edit a markdown file in
`_release-content/migration-guides/`. At the **first release candidate** of a cycle, these
drafts are merged and moved into `bevyengine/bevy-website` for a final editing pass, then
published at `bevy.org/learn/migration-guides/<a>-to-<b>/`. The website side has a
`generate-release` tool with a `migration_guides.rs` module and a `_guides.toml` metadata
registry [unverified — from a DeepWiki summary, not read directly].

**Front-matter format** (from the template):
```markdown
---
title: Feature that broke
pull_requests: [14791, 15458, 15269]
---
```

**Machine-usability: high, and deliberately so.** The style guide mandates:
- "Migration guides are **not read end-to-end**: instead, they are navigated via Ctrl+F as
  the reader follows the compiler errors." — i.e. the format is explicitly optimized for
  *lookup keyed by a symbol you just saw in an error message*. That is exactly an agent's
  access pattern.
- Standardized phrasings, verbatim from the style guide:
  - ``\`OldType\` is now \`NewType\`. Replace all references and imports.``
  - ``The \`Struct::method\` method now requires an additional \`magnitude: f32\` argument.``
  - ``The \`Type::method\` method has been removed. Use \`Type::other_method\` instead.``
  - ``The \`crate::old_module\` module is now \`crate::new_module\`. Update your imports.``
  - ``\`function\` now returns \`Option<String>\` instead of \`String\`.``
- "Make sure it's searchable by **directly naming the types and methods** involved."
- Backticks mandatory for types/methods/modules.
- Code examples use `// 0.15` / `// 0.16` comments rather than diffs.
- Relocations get a table: `| Item | 0.15 Path | 0.16 Path |`.
- "Avoid headings. If you must, use only level-two (`##`)."

**Transferable mechanism, concretely:**
> The guides are a near-parsable rename database. A regex over
> `` ^`?([A-Za-z_:<>]+)`? is now `?([A-Za-z_:<>]+)`? `` plus the relocation tables
> extracts an old→new symbol map per version hop, with PR numbers as provenance from the
> front matter. Build that map **once** for 0.19→0.20 and store it as a lookup table the
> agent greps before writing code, keyed on the *old* name. Because the phrasings are
> enforced by a style guide, coverage is high; because `pull_requests:` is structured,
> every entry is citable back to a PR diff.
>
> Even better: this works on the **draft** directory in `bevyengine/bevy` `main`, so the
> same extraction gives early warning of 0.21 breakage months before release.

**Caveat:** `#[deprecated]` is used where possible, and Bevy explicitly says it is "not a
substitute to a migration guide entry". So a deprecation warning from `cargo check`
is a *partial* signal only — some breaks are hard errors with no deprecation path.

### 2.2 The 0.20 breaking-change surface [verified against the official guide]

Authoritative list: <https://bevy.org/learn/migration-guides/0-19-to-0-20/> — **~80
entries**. Bevy 0.20.0 released **2026-10-08**.

The guide's own "most important" five:
1. **BSN syntax improvements** — scene references now require `@` prefixes
   (`@scene_variable`, `@{scene_expression}`); `template_value(x)` wrapper dropped; enums
   no longer need `VariantDefaults`/`FromTemplate` given `Default + Clone`.
2. **Observers lost the `B: Bundle` generic** — `On<Add, Health>` → **`On<Add<Health>>`**;
   the bundle moved into the event type.
3. **WESL shaders** — Bevy "fully adopted WESL as our primary shader language". `#import
   bevy_pbr::..` in `.wgsl` → `import bevy_pbr::..;` in `.wesl`; `#ifdef` → `@if(NAME)`.
4. **`ScreenSpaceTransmission` is now opt-in** — a silent *visual* regression, compiles fine.
5. **Flat pointer events** — `Pointer<Press>` → `PointerPress`, `On<Pointer<Click>>` →
   `On<PointerClick>`, and `click.pointer_location.position` → `click.pointer.position`.

Others that bite an agent, from the guide's section list:
- `NextState::set_if_neq` → **`set_if_different`**
- **`&str` must be `&'static str`** to convert to `Name`; otherwise `Name::new(s.to_owned())`
- `Query` "many" iterators (`iter_many`) now yield **`Result`** instead of
  `QueryData::Item`; `.matched()` restores skipping
- **Exclusive function systems unified with regular function systems** — `&mut World` is
  now an ordinary system param
- `Interaction` / `ui::widgets::Button` **deprecated** → `Hovered`
  (`bevy::picking::hover`) / `Pressed` (`bevy::ui`), `Button` from `bevy::ui_widgets`
  firing an `Activate` entity event
- **Several built-in schedules now order their system sets *weakly*** — an ordering
  behaviour change that compiles silently
- `ScheduleBuildSettings` gained a `shuffle_seed` field (§2.8)
- `Tonemapping`/`DebandDither` moved to `bevy_render::view`; **`Tonemapping::None` is now a
  full passthrough** (`Linear` is the old behaviour) — another silent visual change
- `bevy_shape` and `bevy_curve` split out of `bevy_math` (`bevy::math::primitives::*` →
  `bevy::shape::*`; `bevy::math::curve::*` → `bevy::curve::*`)
- `Sprite` migrated to `Mesh2d` + `SpriteMaterial`
- `FilteredResources` and similar **deprecated**
- `Some Entity::PLACEHOLDER` values replaced with `Option<Entity>`
- `BorderRadius` fields are now `CornerRadius` (a `Val` converts with `.into()`); `BorderRadius`
  and `ResolvedBorderRadius` fields are "now 2D"
- `TextFont::default()` font size is now `FontSize::Rem(1.)` (was 20 px); `Val::Em`/`Val::Rem` added
- `MeshAabb::compute_aabb` → `get_aabb`; `MeshTag(x)` → `MeshTag::new(x)`
- `ReflectFromPtr::as_reflect` → `ptr_as_reflect`; `from_ptr`/`from_ptr_mut` →
  `raw_pointer_cast`; `FromType` replaced by `CreateTypeData`
- `WorldQuery` trait no longer has default implementations
- `Access::reads_and_writes` → `reads`
- `UnpreparedBindGroup` → `BindGroupBuilder`; `WgpuWrapper` removed
- `PartialReflect::to_dynamic` now returns `Result`
- **UI rendering is now retained**; render world window data moved to ECS
- `define_label!` no longer defines an `Interner`
- "Expose system accesses and filters in BRP `schedule.graph`" — BRP itself gained schedule
  introspection in 0.20

**The 0.19 context an agent also gets wrong** (0.19 was a very large release; from
jwhelland's table and the mathias skill, cross-checked against the 0.18→0.19 guide index):
`#[derive(Resource)]` now also implements `Component` — **`#[derive(Component, Resource)]`
on one type is a compile error**, and broad queries like `Query<()>` / `Query<EntityMut>`
silently match hidden resource entities (filter with `Without<IsResource>`). `bevy_scene`
was repurposed for BSN and the old scene system moved to `bevy_world_serialization`
(`Scene`→`WorldAsset`, `SceneRoot`→`WorldAssetRoot`, `DynamicScene`→`DynamicWorld`,
`SceneSpawner`→`WorldInstanceSpawner`). Text moved `cosmic-text`→`parley` with
`font: FontSource` and `font_size: FontSize`.

### 2.3 Where the authoritative data lives — ranked by cost and reliability

| Source | Cost | Reliability | Notes |
|---|---|---|---|
| **Vendored crate source** `~/.cargo/registry/src/index.crates.io-*/bevy*-0.20.1/` | ~ms, offline | **Absolute** | 60+ crates at exactly 0.20.1 **[verified present on this machine]** |
| **Bundled examples** `bevy-0.20.1/examples/` | ~ms, offline | **Absolute** | 34 topic dirs; see §2.4 |
| `cargo check` / rust-analyzer LSP | seconds–minutes | **Absolute** | the final oracle; see §2.6 |
| `cargo doc -p bevy --no-deps` | one-time build | Absolute | generated from `Cargo.lock`, cannot be wrong-version; rustdoc search works offline |
| Official migration guide for the exact hop | network | High | §2.1 |
| `bevy.org/learn/errors/B000x` | network | High, stable | §3.1 |
| Bevy book / quick-start | network | Medium | tracks latest release, not pinned version |
| docs.rs **pinned** (`docs.rs/bevy/0.20.1/...`) | network | High | must pin the version in the URL |
| docs.rs **`/latest/`** | network | **Dangerous** | §5 |
| `bevy_cheatbook`, taintedcoders, blogs, Discord recall | network | **Actively harmful** | §5 |

**The structural point: for a pinned Bevy, the three highest-reliability sources are all
local and all free.** There is no reason for an agent on this machine to ever consult the
network for a Bevy API fact. That makes the rule in §2.6 cheap to *enforce*, not merely to
*advise* — which is the difference the briefing asks about.

### 2.4 The examples corpus and how it is indexed [verified]

`~/.cargo/registry/src/index.crates.io-*/bevy-0.20.1/examples/` ships with the crate. 34
category directories: `2d/ 3d/ animation/ app/ asset/ async_tasks/ audio/ camera/
dev_tools/ diagnostics/ ecs/ gizmos/ gltf/ helpers/ input/ math/ movement/ no_std/
picking/ reflection/ remote/ scene/ shader/ shader_advanced/ showcase/ state/
stress_tests/ testbed/ time/ transforms/ ui/ usage/ wasm/ window/` plus `hello_world.rs`.

**The index is `examples/README.md` — a 937-line generated file.** Its header says it is
produced by `cargo run -p build-templated-pages -- build-example-page`, and it contains a
per-category table of contents followed by `Example | Description` tables. So it is a
machine-generated, grep-friendly catalogue that ships *at the pinned version*, mapping a
one-line natural-language description to a file path.

**Transferable mechanism, concretely:**
> `rg -i '<concept>' examples/README.md` yields candidate example *names and descriptions*
> at the pinned version in one hop; then read that one file. This is a far better retrieval
> story than embeddings over docs, because the index is curated, versioned, tiny, and
> already written in task language ("how do I do X"). **An agent should grep
> `examples/README.md` before it greps the source**, because an example shows wiring
> (plugin registration, schedule choice, system ordering) that a type signature does not.

The README also carries a prominent warning that latest-release examples and `main`-branch
examples diverge, with `git checkout latest` / `v0.4.0` instructions — Bevy itself treats
example-version confusion as a known failure mode.

### 2.5 Prior-art statement of the procedure

`jwhelland/bevy-dev-skill`'s `references/offline-docs.md` has the cleanest existing
articulation. Its **"answer-finding strategy, in order"**:
1. The skill's own reference files (patterns/idioms).
2. `rg` the bundled examples — "working code for almost every feature".
3. `cargo doc` / source `rg` — exact signatures and doc comments.
4. The migration file, "when code/docs disagree — likely a version mismatch".
5. "`cargo check` early and often — the compiler is the final offline oracle; **let rustc
   errors steer API discovery (its suggestions often name the renamed method)**."

Its SKILL.md adds two framing rules worth keeping:
- **"Ground truth: generated docs beat this skill."** The skill explicitly subordinates
  itself to generated docs. A skill that declares its own fallibility and names its
  superior is far more likely to be overridden correctly when it is stale.
- **"Version banner for generated code."** State which Bevy version the code targets, and
  *"do not silently mix API generations"*. Mixing generations is the characteristic
  failure: `EventReader` (≤0.16) alongside `WorldAssetRoot` (0.19+) in one file.

The mathias `bevy-api` skill adds:
- **"Find the project's version first"**: `grep -A1 '^name = "bevy"$' Cargo.lock`. Read the
  **resolved** version from the lockfile, not the `^`-range in `Cargo.toml`. (For us this
  distinguishes 0.20.1 from 0.20.0 — and 0.20.1 is what is vendored.)
- **"If `cargo check` rejects a name this skill gave you, trust the compiler and the source."**
- **"Do not bump Bevy as a side effect of another task: an upgrade is its own piece of work."**
- Note that `bevy` is a **facade** — the code lives in `bevy_ecs`, `bevy_ui`, `bevy_pbr`,
  etc. at the same version, so a source grep must target `bevy_*-0.20.1`, not `bevy-0.20.1`.
- `#[deprecated]` notes in source **name the replacement**, so grepping for a dead name
  often yields the new one directly.

### 2.6 The rule we should ship

Synthesizing the above into something enforceable rather than advisory:

> **Rule: BEVY-GROUND-TRUTH.** You do not know Bevy's API. Bevy made ~80 breaking changes
> in 0.20 alone. Before writing or reviewing any line that names a Bevy type, method,
> module, or feature flag:
>
> 1. **Resolve the version once per session** from `Cargo.lock`, not `Cargo.toml`.
>    Record it. All subsequent lookups use `$BEVY_SRC` for that exact version.
> 2. **Look it up locally.** In order, stopping at the first hit:
>    a. `rg` `examples/README.md` for the concept → read that example.
>    b. `rg "pub (struct|enum|fn|trait|type) <Name>" $BEVY_SRC/bevy_*-<ver>/src`.
>    c. `cargo doc -p bevy --no-deps` / rust-analyzer hover via `lsp`.
> 3. **If a name you expected is absent**, grep the 0.19→0.20 rename map (§2.7) for the old
>    name before concluding it never existed. If still absent, it is gone — do not invent
>    a shim.
> 4. **`cargo check` arbitrates.** If the compiler disagrees with this rule's output, the
>    compiler wins and you fix the skill.
> 5. **Never** cite `bevy-cheatbook`, `taintedcoders`, a blog, a Discord recollection, or a
>    `docs.rs/bevy/latest/` URL as the basis for an API claim. Pin the version in any
>    docs.rs URL you do cite.
> 6. **Never mix API generations.** If a file already uses 0.20 forms, every addition is
>    0.20. Do not reintroduce `EventWriter`, `SceneRoot`, `Trigger<E>`,
>    `despawn_recursive`, `Pointer<Click>`, `set_if_neq`, `Interaction`.
> 7. **Never bump the Bevy minor version as a side effect** of another task.

**Why this is a rule and not advice.** Three enforcement hooks, in increasing strength:

1. **Make the cheap path cheaper than recall.** A single script (§2.7) that answers "does
   this symbol exist at the pinned version, and what replaced it" in one command, with no
   arguments to remember. Rules that require more keystrokes than guessing get ignored.
2. **Make violations mechanically detectable.** A grep-based check over the diff for a
   **banned-identifier list** derived from the migration guides (§2.7) — `EventWriter`,
   `EventReader`, `add_event`, `send_event`, `Trigger<`, `OnAdd`, `despawn_recursive`,
   `SceneRoot`, `DynamicSceneRoot`, `get_many_mut`, `StateScoped`, `apply_deferred`,
   `JustifyText`, `Color::rgb(`, `delta_seconds(`, `get_single(`, `Pointer<`,
   `set_if_neq`, `compute_aabb`, `Camera3dBundle`, `SpriteBundle`, `TextBundle`,
   `NodeBundle`, `PbrBundle`, `TextStyle`, `Style {`, `AmbientLight` as a resource. This
   is a pre-commit/CI hook that costs milliseconds and catches stale-API regressions
   *before* a 3-minute `cargo check`. **This is the single highest-leverage artifact in
   this whole report** — it converts "the model remembered 0.16" from a compile failure
   several minutes later into an instant, named, self-explaining rejection.
3. **`cargo check` in the loop,** plus `bevy_lint` if we accept its cost (§2.9).

The banned-list hook is strictly better than relying on the compiler alone for two
reasons: it fires *faster*, and it can carry the **replacement** in the error message,
which the compiler often cannot (a removed type produces "cannot find type in scope", not
"use `MessageWriter`").

### 2.7 The script to build (concrete spec)

Two pieces, both small, both offline after one fetch:

**(i) `scripts/bevy/api.sh <symbol>` — the lookup.**
```bash
BEVY_VER=$(awk '/^name = "bevy"$/{getline; gsub(/[^0-9.]/,""); print; exit}' Cargo.lock)
SRC=$(echo ~/.cargo/registry/src/index.crates.io-*/)
# 1. exact definition at the pinned version
rg -n "pub (struct|enum|trait|fn|type|const) $1\b" "$SRC"/bevy*-"$BEVY_VER"/src
# 2. how it is actually used
rg -ln "\b$1\b" "$SRC"/bevy-"$BEVY_VER"/examples
# 3. if absent, what replaced it
rg -n "^.*\b$1\b.*$" tmp/bevy/rename-map.tsv
```
Note `bevy*-$BEVY_VER` (glob) to cover the ~60 facade crates, per §2.5.

**(ii) `tmp/bevy/rename-map.tsv` — the rename database.** Built once by scraping, in order
of preference:
- `bevyengine/bevy` `_release-content/migration-guides/*.md` (drafts for the *next*
  release — early warning), and
- the published `bevy.org/learn/migration-guides/0-19-to-0-20/` (and 0-18-to-0-19,
  0-17-to-0-18) for the shipped hops,

extracting (old, new, version, PR) from the standardized phrasings in §2.1 plus the
relocation tables. Front-matter `pull_requests:` gives provenance. Emit:
- the TSV for lookup, and
- a **banned-identifier list** for the pre-commit hook in §2.6(2), where each entry carries
  its replacement string so the hook's message is actionable.

**(iii) Ecosystem compat check** — `scripts/bevy/crate-compat.sh <crate> [version]`, the
one procedure from mathias worth copying verbatim (§4.1):
```bash
curl -s -A "bevy-compat-check (contact)" \
  https://crates.io/api/v1/crates/avian3d/0.8.0/dependencies \
  | jq '[.dependencies[] | select(.crate_id|startswith("bevy")) | {(.crate_id): .req}]'
```
**crates.io rejects requests without an identifying `User-Agent`** — this is the one
non-obvious detail and the reason a naive attempt fails. Drop the version from the path
and read `versions` to list releases. **[verified: I ran exactly this shape against 13
crates; see §4.1 for results.]**

### 2.8 Schedule-level ground truth: ambiguity detection and `shuffle_seed`

**[verified in `bevy_ecs-0.20.1/src/schedule/schedule.rs:1824-1900`]** —
`ScheduleBuildSettings` fields and their defaults:

| Field | Default | Meaning |
|---|---|---|
| `ambiguity_detection: LogLevel` | **`Ignore`** | systems with conflicting access and indeterminate order |
| `hierarchy_detection: LogLevel` | `Warn` | redundant edges in the system-set hierarchy |
| `auto_insert_apply_deferred: bool` | `true` | inserts `ApplyDeferred` where a `Deferred`/`Commands` param meets an ordering dependency |
| `use_shortnames: bool` | `true` | shorten node names in reports |
| `report_sets: bool` | `true` | report all sets a conflicting system belongs to |
| `shuffle_seed: Option<u64>` | `None` | **`#[cfg(feature = "debug")]`** — see below |

Two findings here matter a lot for this project:

**(1) `ambiguity_detection` defaults to `Ignore`.** Bevy will *not* tell you about
order-dependent system pairs unless you opt in by setting it to `Warn`/`Error`. For a
project that cares about determinism, turning this to `Error` in a dev/test configuration
is a one-line change that converts a whole class of latent nondeterminism into a build
failure. An agent will never do this spontaneously.

**(2) `shuffle_seed` is new in 0.20 and is first-party order fuzzing.** Verbatim from the
doc comment:

> "If `Some`, systems will be shuffled according to the given seed. This allows randomizing
> the order of systems (while still satisfying ordering constraints), which is useful for
> ensuring that ordering constraints are more likely to be correct (i.e., **if you spot
> erroneous behavior when shuffling, that is an indication that the "default" ordering is
> correct by chance, meaning your ordering constraints are not sufficient**)."

With two caveats stated in the same comment:
- "Consider using the `SingleThreadedExecutor` for schedules using this. The
  `MultiThreadedExecutor` allows systems to run out-of-order… but can also produce
  orderings that are **not possible** in single-threaded execution."
- A known limitation: `auto_insert_apply_deferred` "will prevent stages from being truly
  shuffled", because it pins systems to the lowest sync-point depth.

**Transferable mechanism:**
> Run the headless test suite N times with `ScheduleBuildSettings { shuffle_seed: Some(n),
> ambiguity_detection: Error, .. }` and a `SingleThreadedExecutor`, asserting the same
> `--expect` marker each time. Any seed that changes the outcome is a missing `.before()`/
> `.after()`/`.chain()` constraint, reported with a reproducing seed. This is a *property
> test over schedule orderings*, it is built into the engine as of our exact pinned
> version, it requires the `debug` feature on `bevy`/`bevy_ecs`, and — as far as I can tell
> — **nobody in the Bevy agent space has noticed it exists.** None of the four prior-art
> projects mention it.

Also available: `bevy_mod_debugdump` (0.17.0, `bevy ^0.20.0`, 2026-10-17) emits schedule
and render-graph **dot** output — static, diffable, greppable schedule evidence that an
agent can read without running anything. And `bevy_debug_stepping` for stepping system
execution [unverified: not version-checked].

### 2.9 `bevy_cli` and `bevy_lint` — would the lints catch model mistakes?

Repo: <https://github.com/TheBevyFlock/bevy_cli> (436★, 48 forks, **146 open issues**,
Apache-2.0). Docs: <https://thebevyflock.github.io/bevy_cli/>. Lint list:
<https://thebevyflock.github.io/bevy_cli/api/bevy_lint/lints/index.html>.

**Status: alpha, unofficial, and expensive to install.** Verbatim from the README: "This is
an unofficial community project, hacked upon by the Bevy CLI working group until it is
eventually upstreamed… Pardon our rough edges." The CLI is **not published to crates.io**
— install is `cargo install --git … --tag cli-v0.1.0-alpha.2`.

**The real cost is the toolchain pin.** `bevy_lint` uses `rustc_private` internal crates,
so it requires a **specific nightly** with `rustc-dev` and `llvm-tools` components:
```sh
rustup toolchain install nightly-2026-01-22 --component rustc-dev --component llvm-tools
rustup run nightly-2026-01-22 cargo install --git … --tag lint-v0.6.0 --locked bevy_lint
```
and **that toolchain must stay installed** (it loads a dynamic library from `rustc-dev` at
runtime). There is a compatibility table mapping linter version → nightly. For a repo
pinned to Rust 1.98 stable, this means carrying a second toolchain purely for linting.

**Lint inventory [verified from `bevy_lint/src/lints/` tree + the lints module docs].**
Groups `correctness`, `suspicious`, `complexity`, `performance`, `style` are **on by
default**; `pedantic`, `restriction`, `nursery` are **off**.

| Lint | Group | Would it catch a model mistake? |
|---|---|---|
| `insert_message_resource` | suspicious | **Yes.** Inserting `Messages<M>` as a resource instead of `add_message::<M>()` — precisely the 0.17 Event→Message confusion surfacing as a runtime no-op. |
| `iter_current_update_messages` | suspicious | **Yes.** Reading messages written in the same frame via the wrong accessor — the classic double-buffer timing trap, which compiles and silently drops messages. |
| `unit_in_bundle` | suspicious | **Yes.** A `()` in a spawn tuple — common when a model conditionally builds a bundle. |
| `duplicate_bevy_dependencies` | nursery (**off**) | **Yes, and high value.** Two Bevy minor versions in the tree — the exact failure when an agent adds a crate that pins an older Bevy (§4). Produces "a wall of mismatched trait bounds" otherwise. |
| `missing_reflect` | restriction (**off**) | **Yes, for us specifically.** Components/resources without `Reflect` are invisible to BRP. If we adopt `bevy_brp_mcp`, this lint enforces the precondition. |
| `panicking_methods` | restriction (**off**) | Partly. `single()`/`resource()` panicking variants where a `Result` form exists. |
| `camera_modification_in_fixed_update` | nursery (**off**) | Yes — a real determinism/jitter bug a model would not anticipate. |
| `zst_query` | nursery (**off**) | Minor. `Query<&Marker>` where `With<Marker>` is meant. |
| `main_return_without_appexit` | pedantic (**off**) | Minor. |
| `borrowed_reborrowable` | pedantic (**off**) | Minor. `&mut Commands` params that should be `Commands`. |
| `missing_trait_for_unit_struct`, `unconventional_naming`, `schedule` (restriction) | style/restriction | Style only. |

**Verdict.** The three lints that would actually catch model-generated bugs —
`duplicate_bevy_dependencies`, `missing_reflect`, `camera_modification_in_fixed_update` —
are **all in groups that are off by default**, and two are in `nursery` ("may be removed
at any time for any reason"). So `bevy_lint` is worth it **only if** we (a) accept a second
pinned nightly toolchain, and (b) explicitly enable `nursery` and `restriction` and then
allow-list the noise. That is a real cost for a real but narrow benefit.

**Recommendation:** defer `bevy_lint`. Get `duplicate_bevy_dependencies`' value for free
with `cargo tree -d | rg '^bevy'` (no nightly, no install, instant), and get
`missing_reflect`'s value from a targeted grep or from BRP itself failing to see the type.
Revisit when it is upstreamed to `bevyengine` and runs on stable.

`bevy_cli` proper (`bevy new -t=2d`, `bevy run web`, `bevy lint`) is useful for
scaffolding and wasm, but it is alpha with 146 open issues and is not on crates.io.
Templates like `bevy_new_2d` (TheBevyFlock) are a reasonable source of idiomatic current
project layout [unverified: template contents not read].

### 2.10 Machine-readable API index / embeddings for a pinned crate

**Finding: nothing Bevy-specific exists, and we almost certainly do not need it.**

I found no Bevy API index, no embeddings-based doc search for a pinned Bevy, and no Rust
crate equivalent that would be worth wiring up. Generic options and why they lose:
- `cargo doc` produces rustdoc HTML with a **fully offline JS search index** — already
  version-exact, already installed, zero marginal cost.
- `rustdoc --output-format json` exists (nightly, unstable) and would give a true
  machine-readable API surface, but it needs nightly and the format is unstable
  [unverified: not tested against 0.20.1].
- docs.rs serves per-version pages, but over the network and with the `/latest/` hazard.

**The argument against building an index at all:** an embeddings index over Bevy docs
would be *worse* than `rg` over the source, because (i) the source is the ground truth the
index would be derived from, (ii) `rg` is exact where embeddings are fuzzy, and the
failure mode we are fighting is *plausible-but-wrong*, which is exactly what fuzzy
retrieval produces, and (iii) the index would need rebuilding every 3 months and would be
one more thing that silently goes stale. `examples/README.md` (§2.4) is already a
hand-curated natural-language → file index that ships at the pinned version.

**Conclusion: the retrieval problem for Bevy is already solved by the filesystem.** Spend
the effort on the rename map and the banned-identifier hook instead.

---

## 3. Hard-won community knowledge and recurring traps

### 3.0 A probe ladder worth adopting

From mathias `bevy-debug-inspection`. Framing line: *"The goal is to make the game
interrogable, not merely runnable. A screenshot can prove what pixels appeared, but Bevy
bugs usually need correlated evidence from ECS state, schedules, resources, logs, and
deterministic scenarios."*

Its ladder: reproduce narrowly (command, features, platform, scenario, **seed**, frame
count, input sequence) → smallest `cargo check`/test → **headless/render-free `App`/`World`
harness advancing fixed frames** → live ECS inspection → correlate visuals with state →
symptom playbook → convert the confirmed failure into a regression test.

Its **"Inspection Contract"** is the part to steal:
- Gate inspection behind a feature (`agent_inspect`); never on by default in release.
- Derive `Reflect` for anything that must be inspected, and **register** it.
- Put `Name` on important entities: player, camera, UI roots, bosses, levels, spawners,
  sensors, replicated actors.
- Deterministic launch inputs: scenario name, **seed**, fixed frame count, scripted input,
  screenshot path.
- "Store debug artifacts in stable, grep-friendly paths and **include the command that
  generated them**."

And its **"Evidence Standard"**: an answer is not complete until it names the repro
command, the observed evidence, a root cause *tied to a Bevy concept* (query filter, run
condition, deferred commands, transform hierarchy, camera/visibility, asset state, physics
timestep, UI focus/picking), and a verification command — **or a clear statement of what
could not be verified.**

`Name` + `Reflect` are the two cheap preconditions that make BRP useful. Both are
one-liners that nobody adds until they need them, and an agent will not add them
spontaneously. **They should be a project-wide convention enforced at review, not advice.**

A fast BRP liveness probe, if the app is running:
```bash
curl -fsS -H 'content-type: application/json' \
  --data '{"jsonrpc":"2.0","id":"discover","method":"rpc.discover"}' http://127.0.0.1:15702
```
then `registry.schema` "to learn what methods and reflected types are available **before
guessing type paths**".

### 3.1 Bevy's official error codes [verified]

`B0001`–`B0009`, documented at <https://bevy.org/learn/errors/introduction> with one page
each (`bevy.org/learn/errors/b0001`, …). These are **stable, official, and addressable by
code** — an agent that sees `B0001` in output has a canonical URL.

- **B0001** — conflicting queries: two queries in one system can reach the same component
  on the same entity and at least one is mutable. Fix: disjoin with `Without<T>`, or use
  `ParamSet`.
- **B0002** — same for resources: `ResMut<T>` with `Res<T>`, or two `ResMut<T>`, in one system.
- **B0003** — a command applied to a despawned entity (double-despawn, insert-after-despawn).
  Characteristic of `Commands` deferral (§3.2). Fix: dedupe despawn responsibility, use the
  `try_*` command variants.
- **B0004** — a component requires another component that is missing on the entity
  (hierarchy/required-component violation).
- B0005–B0009 exist; I did not read each page.

**Transferable mechanism:** map B-codes to canonical URLs in skill content, so the
diagnostic path is `observe code → fetch the one authoritative page` instead of
`reason from memory about borrow rules`. This is the only part of Bevy's docs that is
*designed* to be addressed by an identifier appearing in tool output.

### 3.2 The traps, with versions attached

Version attribution is the whole point here — per the brief, "a trap that was fixed is
worse than useless as skill content". Status as of **0.20.1**.

**Still live in 0.20 (worth documenting):**

- **`Commands` are deferred.** Structural changes (spawn/despawn/insert/remove) queue and
  apply at the next sync point, not instantly. A later system in the same schedule run may
  not see them. 0.20 inserts `ApplyDeferred` automatically where an ordering dependency
  meets a `Deferred` param (`auto_insert_apply_deferred: true`, §2.8) — which **hides** the
  problem in the common case and makes the uncommon case more confusing. Note the rename:
  the system is `ApplyDeferred`, **not** `apply_deferred` (the old function form).
  Primary consequence: B0003.
- **System ordering ambiguity is silent by default** — `ambiguity_detection: Ignore`
  (§2.8). Two systems with conflicting access and no ordering constraint run in an
  arbitrary, thread-count-dependent order. This is the single largest source of
  "works on my machine" nondeterminism in Bevy, and the engine does not warn.
- **Change detection fires on `DerefMut`, not on value change.** Touching a `Mut<T>`
  marks it changed even if the value is identical; hence `set_if_neq` existing at all.
  **0.20 renamed `NextState::set_if_neq` → `set_if_different`.** Change detection is also
  frame-scoped: `Changed<T>` is relative to the system's last run, so a system gated by a
  run condition that skipped frames sees a wider window than expected.
- **Message double-buffering.** `Messages<M>` are retained for two frames then dropped. A
  reader that does not run every frame (run-condition-gated, or in `FixedUpdate` when the
  writer is in `Update`) **silently misses messages**. `bevy_lint`'s
  `iter_current_update_messages` targets the related same-frame-read mistake. This remains
  the #1 "compiles, runs, does nothing" Bevy bug.
- **`Update` vs `FixedUpdate`.** `FixedUpdate` may run zero or many times per frame.
  Reading `Time<Virtual>` delta in `FixedUpdate`, or mutating a camera there
  (`bevy_lint::camera_modification_in_fixed_update`), produces jitter. Physics belongs in
  `FixedUpdate`; input sampling is frame-rate bound and must be buffered across the
  boundary.
- **Asset loading is asynchronous.** `AssetServer::load` returns a `Handle` immediately;
  the asset is not there. Branching on `Assets<T>::get()` returning `Some` in `Startup` is
  always wrong. Use `AssetEvent`/load-state or `bevy_asset_loader`'s loading states.
- **State transitions have timing.** `OnEnter`/`OnExit`/`OnTransition` run in a specific
  slot; a system in `Update` gated on the new state may run before/after `OnEnter` work
  depending on ordering. **0.18 changed `NextState::set` to re-trigger transitions even for
  the same state**; `set_if_neq`(0.18)/`set_if_different`(0.20) restores the old behaviour.
  Silent behaviour change that compiles.
- **Query filter traps.** `Query<&mut A, With<B>>` + `Query<&mut A, With<C>>` in one system
  → B0001 unless disjoint. `Changed<T>`/`Added<T>` in a filter position vs. in data
  position behave differently. `Or<(With<A>, With<B>)>` tuple semantics surprise people.
- **Required components (0.15+) replaced bundles.** `#[require(...)]` means spawning
  `Sprite` silently brings `Transform` and `Visibility`. A model that writes
  `SpriteBundle` is writing ≤0.14 code. **0.20 note:** `unit_in_bundle` lint exists because
  `()` in a spawn tuple is a silent no-op.
- **Observers vs hooks vs systems.** Observers (`On<E>`) run immediately and re-entrantly;
  component hooks run inside the structural change. Spawning from inside a hook is a
  footgun. Prefer observers for one-shot reactive logic, systems for per-tick logic.
- **`Option<Single<..>>` is `None` when *multiple* match**, not just when zero match
  (0.17+). Silently skips. Genuinely surprising.
- **Broad queries match resource entities (0.19+).** Because resources are components as
  of 0.19, `Query<()>` and `Query<EntityMut>` match hidden resource entities and conflict
  with `Res`/`ResMut` on the same type. Filter with `Without<IsResource>`.
- **Built-in schedules order their sets weakly (0.20).** Previously-implied ordering may no
  longer hold. Compiles; behaviour changes.

**Fixed or renamed — do NOT write these as live traps:**

- `EventWriter`/`EventReader`/`Events`/`add_event`/`send` — **gone since 0.17**, replaced by
  `MessageWriter`/`MessageReader`/`Messages`/`add_message`/`write`. Verified absent from
  0.20.1 source.
- `Trigger<E>` / `OnAdd`/`OnInsert`/`OnRemove`/`OnReplace`/`OnDespawn` — 0.17 → `On<E>` and
  `Add`/`Insert`/`Remove`/`Replace`/`Despawn`. And **0.20** moved the bundle generic into the
  event: `On<Add, Health>` → `On<Add<Health>>`.
- `Parent` / `despawn_recursive()` / `despawn_descendants()` — 0.16 → `ChildOf`
  (`child_of.parent()`), plain `despawn()` (recursive by default), `despawn_related::<Children>()`.
- `remove_children`/`remove_child`/`clear_children` — 0.18 → `detach_children`/`detach_child`/
  `detach_all_children`.
- `get_many_mut` — 0.18 → `get_disjoint_mut`.
- `StateScoped` — 0.17 → `DespawnOnExit` / `DespawnOnEnter`.
- `AmbientLight` as a resource — 0.18 → `GlobalAmbientLight` (component form survives as a
  per-camera override).
- `Pointer<Click>` etc. — **0.20** → flat `PointerClick`/`PointerPress`/`PointerOver`/
  `PointerDrag`, and `pointer_location.position` → `pointer.position`.
- `Interaction` / `Changed<Interaction>` — **deprecated in 0.20** → `Hovered`
  (`bevy::picking::hover`) and `Pressed` (`bevy::ui`).
- `timer.finished()`/`paused()` — 0.17 → `is_finished()`/`is_paused()` (`just_finished()`
  unchanged). `time.delta_seconds()` → `delta_secs()`. `Color::rgb` → `Color::srgb`.
- `JustifyText`→`Justify`; `Condition`→`SystemCondition`; `RenderSet`→`RenderSystems`,
  `UiSystem`→`UiSystems`, `TransformSystem`→`TransformSystems`, `PickSet`→`PickingSystems` (0.17).
- `query.get_single()` → `single()` returning `Result` (0.16/0.17 hardening).
- `Gizmos::cuboid` → `Gizmos::cube` (0.18). `Entity::row()` → `Entity::index()` (0.18).
- `SceneRoot`/`DynamicSceneRoot`/`Scene` — 0.19 → `WorldAssetRoot`/`DynamicWorldRoot`/
  `WorldAsset` in `bevy_world_serialization`; `bevy_scene` now means BSN.
- `apply_deferred` → `ApplyDeferred`.
- `Camera.hdr = true` → the `Hdr` component. `window.cursor_options` → a `CursorOptions`
  component on the window entity. `Gamepads` resource → gamepads are entities (0.17).

### 3.3 Where Bevy developers actually get unblocked — and the documentation vacuum

**`bevy_cheatbook` is dead. This is the most important negative finding in §3.**

Verbatim from <https://bevy-cheatbook.github.io/>, section "Is this book up to date?":

> **"This book is no longer maintained. Much of the information in it is outdated and
> possibly not relevant to the current version of Bevy. Consult Bevy's official website
> for documentation and migration guides."**

And from "Support Me": *"I no longer maintain this book or actively work on anything
Bevy-related."* Copyright line: **© 2021-2024 Ida Borisova (IyesGames)**.

Why this matters enormously for us:
1. For years the Cheatbook was *the* recommended Bevy resource and "aggregates a lot of
   community wisdom that is often not covered by official documentation". It is
   disproportionately represented in any model's training data.
2. It stopped at roughly Bevy **0.14/0.15** — i.e. **before** required components matured,
   before relationships/`ChildOf`, before the Event/Message split, before
   resources-as-components, before BSN.
3. Therefore a model's "community wisdom" about Bevy is anchored to an API that is
   **five-plus releases stale**, and it is stale in a *confident, idiomatic, well-written*
   register. That is the worst possible failure shape.

This largely **explains** the briefing's premise. It is not just that Bevy churns; it is
that the single densest source of Bevy prose in the training corpus froze in 2024 and
nothing replaced it. The official book exists (`bevy.org/learn/book/`, e.g.
`/control-flow/messages`, `/storing-data/queries`) but it is newer, thinner, and far less
represented in training data.

Other sources and their currency:
- **`taintedcoders.com/bevy/*`** — well-written, appears in search results, **~3 years
  old**. Same hazard class as the Cheatbook.
- **Bevy Discord** (`discord.gg/bevy`) — where people actually get unblocked, including a
  dedicated `bevy_cli` working-group channel. Not publicly indexed, so it contributes
  little to training data and cannot be cited. [unverified: I did not access Discord; this
  is inference from the CLI README's channel link and general practice.]
- **Bevy Assets** (`bevy.org/assets/`) — the ecosystem directory. Usefully, listings carry
  a **"Supported bevy versions"** field (I saw `^0.20.0-rc.1` for `bevy_common_assets`), so
  it is a *version-aware* index. Still a snapshot; prefer the crates.io API (§4.1).
- **Official examples** — current by construction, ship in the crate (§2.4). The best
  source, and the least represented in prose.
- **Migration guides** — current, authoritative, structured (§2.1).
- Low-quality SEO content is now appearing (e.g. a `bugnet.io` "How to Fix error[B0001]"
  post dated 2026-12-23). Treat as noise; the official B-code page is canonical.

**Transferable mechanism:**
> Encode an explicit **source-trust ordering** in the skill, naming the dead sources by
> name. "Do not cite bevy-cheatbook or taintedcoders" is far more actionable than "prefer
> current sources", because the model recognizes those names and will otherwise reproduce
> their content verbatim and in good faith.

---

## 4. Ecosystem crates and the version-lock problem

### 4.1 Measured 0.20 support [verified 2026-12-24 via crates.io API]

Bevy **0.20.0 released 2026-10-08**. Days-to-support, measured from published dates:

| Crate | 0.20-compatible release | Published | Lag | Previous (0.19) |
|---|---|---|---|---|
| `bevy_egui` | **0.43.0** (→0.43.2, 2026-12-11) | 2026-10-09 | **+1d** | 0.42.0 |
| `bevy_asset_loader` | **0.28.0** (→0.28.1) | 2026-10-09 | **+1d** | 0.27.0 |
| `bevy_kira_audio` | **0.27.0** (→0.27.1) | 2026-10-09 | **+1d** | 0.26.0 |
| `bevy_rapier2d/3d` | **0.37.0** | 2026-10-10 | +2d | 0.36.0 |
| `bevy_enhanced_input` | **0.27.0** (→0.27.2) | 2026-10-14 | +6d | 0.26.0 |
| `leafwing-input-manager` | **0.22.0** | 2026-10-15 | +7d | 0.21.0 |
| `bevy-inspector-egui` | **0.38.0** | 2026-10-17 | +9d | 0.37.0 |
| `bevy_mod_debugdump` | **0.17.0** | 2026-10-17 | +9d | 0.16.0 |
| `avian2d`/`avian3d` | **0.8.0** | 2026-10-20 | +12d | 0.7.0 |
| `bevy_ecs_tilemap` | **0.20.0** | 2026-10-21 | +13d | 0.19.0 |
| `bevy_tweening` | **0.17.0** | 2026-11-01 | +24d | 0.16.0 |
| `bevy_hanabi` | **0.20.0** | 2026-11-01 | +24d | 0.19.0 |
| `bevy_brp_mcp` | **0.23.0** (→0.24.1, `^0.20.1`) | 2026-10-09 | +1d | 0.22.10 |

**Finding: ecosystem lag is 1–24 days, not months.** Every crate on the list supports 0.20
today. Several published **release candidates before Bevy's own release**
(`bevy_egui 0.43.0-rc.1` 2026-09-28; `bevy_asset_loader 0.28.0-rc.1` 2026-09-20;
`bevy_kira_audio 0.27.0-rc.1` 2026-09-19), because Bevy publishes weekly release
candidates during the run-up specifically to give ecosystem crates time to update
(<https://bevy.org/learn/contribute/project-information/release-process>).

**This directly falsifies a snapshot table published ten weeks ago.** The mathias
`ecosystem.md` snapshot, dated **2026-10-11** (three days after 0.20.0), lists `avian`,
`leafwing-input-manager`, `bevy_enhanced_input`, `bevy-inspector-egui`, `bevy_hanabi`,
`bevy_ecs_tilemap`, `bevy_tweening`, `bevy_replicon` and `lightyear` as **"not yet
released"** for 0.20. Seven of those nine shipped within two weeks of that snapshot. To
its credit the page says so itself: *"Most of the crates below will have moved by the time
you read this."*

**This is the single cleanest empirical demonstration of the whole knowledge-currency
thesis**, and it happened to *prior art specifically written about knowledge currency*, in
ten weeks. **Conclusion: do not put a compatibility table in a skill. Put the query in the
skill.** A table of crate versions is guaranteed-wrong content with a ~2-week half-life
around a release; the `curl` to crates.io is permanently correct.

Not re-verified here: `bevy_replicon`, `lightyear` [unverified — not queried].

### 4.2 Choosing crates — the advice that holds

From mathias `ecosystem.md`, and consistent with what I verified:
- *"Prefer what Bevy ships before adding a dependency: picking, gizmos, states,
  `bevy_ui_widgets` and the remote protocol are all built in. Each third-party plugin is
  one more crate an upgrade has to wait for."*
- Physics: *"pick one backend and keep it. `avian` is ECS-native and configured through
  components; `bevy_rapier` wraps the Rapier engine and **tends to publish for a new Bevy
  release sooner**."* My data confirms the latter: Rapier +2d vs Avian +12d for 0.20, and
  Rapier 0.36 was out 2026-08-08 for 0.19 vs Avian 0.7 on 2026-06-20 (Avian was earlier
  that cycle — so the claim is directionally right for 0.20 but not a law).
- *"Add third-party crates with `default-features = false` and name the features the game
  uses"* — so an upgrade does not drag in a renderer or audio backend.
- When there is no release for your Bevy: look for an RC or a tracking branch and pin by
  `git` + `rev`; otherwise **the game stays on the older Bevy**.

### 4.3 Keeping the lockstep — the mechanism from a real repo

`jan-xyz/walking-in-bevy`'s `AGENTS.md` documents the best concrete practice I found:

> *"Dependency updates are grouped in `.github/dependabot.yml`: all
> `bevy*`/`avian*`/`iyes*`/`leafwing*`/`lightyear*` crates are bumped together as one group
> (monthly) **since they need to stay version-compatible**; remaining Cargo patch updates
> are grouped as `rust-patch`."*

Plus: workspace-centralized versions in root `Cargo.toml` `[workspace.dependencies]`, with
members using `<dep>.workspace = true`; `rust-toolchain.toml` pinning the toolchain.

**Transferable mechanism:**
> One dependabot group covering every Bevy-ecosystem crate, so a Bevy bump arrives as a
> single atomic PR that either builds or does not — never a partial upgrade that produces
> the "wall of mismatched trait bounds" `duplicate_bevy_dependencies` exists to diagnose.
> Combine with `cargo tree -d | rg '^bevy'` as a cheap always-on duplicate check.

That AGENTS.md is also a model of the genre generally — it documents *why* decisions were
made and what was tried and abandoned (e.g. a whole paragraph on why cross-compilation was
removed), which is exactly the content an agent needs to not re-litigate a settled choice.

---

## 5. What failed / what to avoid

**Sources that will actively mislead:**

1. **`bevy_cheatbook`** — explicitly unmaintained, frozen ~0.14/0.15, but heavily weighted
   in training data and still the top search result for many Bevy concepts. Name it in the
   skill as not-to-be-cited.
2. **`taintedcoders.com`** — ~3 years old, confident, well-written, wrong.
3. **`docs.rs/bevy/latest/...`** — search engines serve cached `/latest/` pages for types
   that no longer exist. A live search result today returns
   `docs.rs/bevy/latest/bevy/prelude/struct.EventWriter.html` for a type absent from
   0.20.1. **Always pin: `docs.rs/bevy/0.20.1/...`.**
4. **`github.com/bevyengine/bevy/tree/main/...`** — `main` is the *next* release and
   diverges from 0.20.1. The examples README warns about this explicitly. Use
   `tree/v0.20.1/` or, better, the local vendored copy.
5. **`natepiano/bevy_brp_mcp-ARCHIVED`** — superseded by the `natepiano/bevy_brp`
   monorepo. Easy to land on from search.
6. **Path trap:** Bevy's in-repo release content is `_release-content/` (leading
   underscore). `release-content/` 404s. I hit this; it cost a round trip.
7. **LLM-generated SEO content** on Bevy errors is now appearing (a `bugnet.io` B0001 post
   dated yesterday). Prefer `bevy.org/learn/errors/`.

**Approaches that fail by construction:**

8. **Version snapshot tables in skills.** Demonstrated above: a crate-compatibility table
   published 2026-10-11 was ~70% wrong by 2026-12-24. Ship the query, not the table.
   Corollary: any "as of version X" claim in skill content needs a mechanical refresh path
   or it becomes a liability.
9. **Writing a Bevy skill without a compile check.** `bevy-skills` solved this with a
   mirror-crate + `cargo check --examples`; the other three projects did not, and
   `bevy-dev-skill` is a release stale with no mechanism to notice. A skill asserting API
   facts with no verification rig **will** ship wrong code confidently. If we write skill
   content containing Rust, it must be compile-checked against the pin.
10. **Trusting a model's version attribution of a change.** The briefing itself mis-dated
    the Event→Message split by three releases (§2.0). Every "changed in N" claim needs a
    citation to a migration guide or PR.
11. **Embeddings/RAG over Bevy docs.** Redundant with `rg` over version-exact local
    sources, fuzzy where we need exact, and introduces a second thing that goes stale
    (§2.10). Do not build it.
12. **`bevy_lint` as a default dependency.** Requires a pinned nightly (`nightly-2026-01-22`
    for `lint-v0.6.0`) that must remain installed, in a repo pinned to Rust 1.98 stable;
    and its three genuinely valuable lints are all off-by-default, two in `nursery`
    ("may be removed at any time"). Cost > benefit today (§2.9).
13. **Treating a BRP screenshot as a visual assertion.** The tool's own docs say a success
    "does not assert that scene content is nonuniform"; occluded/minimized windows
    legitimately yield black images. Does not replace the `--expect` marker.
14. **Expecting `rpc_discover` to self-document.** In Bevy 0.20 it returns method names
    only — no descriptions, no schemas. Use `registry.schema` / `brp_type_guide`.
15. **Assuming `shuffle_seed` shuffles everything.** Known limitation in its own doc
    comment: `auto_insert_apply_deferred` pins systems to sync-point depth and prevents
    true shuffling across depths. And it needs `SingleThreadedExecutor` to be meaningful.
16. **Depending on `bevy_cli` for anything load-bearing.** Alpha, 146 open issues, not on
    crates.io, install is `--git --tag`.

**Areas where the honest answer is "nobody has done this":**

17. No Bevy-specific agent benchmark or evaluation set exists.
18. No published multi-agent Bevy production pipeline (the `AnthonE/Gates` repo is the
    closest claim and is a single game, not a toolkit).
19. No agent-driven Bevy asset pipeline.
20. No Bevy-specific model fine-tune or retrieval index.
21. **No prior-art project uses `shuffle_seed` or `ambiguity_detection`** — the determinism
    angle is genuinely unexplored in the Bevy agent space.
22. **No prior-art skill project integrates BRP.** `bevy-skills` (the only one with real
    adoption) has no running-app verification at all; `bevy_brp_mcp` (the only real tool)
    ships no skill content. **The gap between them is exactly where this project sits.**

---

## 6. Ranked recommendations

Ranked by value to *this* project, highest first.

1. **Adopt `bevy_brp_mcp` + `bevy_brp_extras` rather than building a runtime-inspection
   layer.** Maintained, 0.20.1-compatible as of five days ago, and already solves
   launch-without-blocking (log-to-tempfile + path), entity lookup by `Name`, component
   query/mutate, synthetic keyboard/mouse/**gamepad** input, screenshots and diagnostics.
   Costs: one `cargo install`, one `~/.claude.json` entry, `RemotePlugin` + a feature-gated
   `BrpExtrasPlugin` in the game. Pair with the official
   `bevy-0.20.1/examples/remote/integration_test.rs` as the harness skeleton. Treat its
   screenshots as artifacts, not assertions — keep the `--expect` marker discipline.
   → §1.1, §1.2

2. **Build the rename map + banned-identifier pre-commit hook.** Scrape the 0.19→0.20
   (and 0.18→0.19, 0.17→0.18) migration guides using Bevy's own mandated phrasings
   (``\`X\` is now \`Y\``` + relocation tables + `pull_requests:` front matter) into a TSV,
   and emit a banned-list hook that rejects `EventWriter`, `Trigger<`, `SceneRoot`,
   `despawn_recursive`, `Pointer<`, `set_if_neq`, `SpriteBundle`, `Style {`, … **with the
   replacement in the error message**. This converts stale-API recall from a slow compile
   failure into an instant, self-explaining rejection, and it is the main thing that makes
   §2.6 a *rule* rather than advice. → §2.1, §2.6, §2.7

3. **Write rule BEVY-GROUND-TRUTH and make the local lookup one command.** Version from
   `Cargo.lock` (not `Cargo.toml`); then `examples/README.md` → `bevy_*-0.20.1/src` →
   `lsp`/`cargo doc` → `cargo check` arbitrates. Everything is local and costs
   milliseconds; the whole 0.20.1 source tree and the 937-line example index are already on
   this machine. Include the explicit "never cite cheatbook/taintedcoders/`docs.rs/latest`"
   clause and the "never mix API generations" clause. → §2.3–§2.6

4. **Steal `bevy-skills`' compile-check rig for any skill content containing Rust.** Mirror
   every code block into `examples/<skill>.rs` in a sibling crate pinned to `bevy = "0.20"`,
   stub third-party crates deliberately, run `cargo check --examples` in CI. Without this,
   our skills will be wrong within one release and we will not know. Also mirror its
   frontmatter linter and its **router-skill** structure (one entry skill that pins the
   version and dispatches), and its choice to make **migration a first-class per-hop
   skill**. → §1.3

5. **Exploit `shuffle_seed` + `ambiguity_detection: Error` for determinism testing.** New
   in 0.20, first-party, and unused by every prior-art project I found. Run the headless
   suite across N seeds with `SingleThreadedExecutor`, asserting the same `--expect`
   marker; a failing seed names a missing ordering constraint and reproduces exactly. Note
   the `debug` feature requirement and the `auto_insert_apply_deferred` limitation. Flip
   `ambiguity_detection` from its default `Ignore` to `Error` in the test config —
   a one-line change that turns a class of latent nondeterminism into a build failure.
   → §2.8

6. **Make `Name` + `Reflect` a project-wide convention, enforced at review.** They are the
   preconditions for BRP being useful at all, they are one-liners, and no agent adds them
   spontaneously. Adopt mathias' "Inspection Contract": `agent_inspect` feature gate,
   `Reflect` derived *and registered*, `Name` on player/camera/UI roots/spawners,
   deterministic launch inputs (scenario, **seed**, frame count, screenshot path), and
   artifacts written to stable grep-friendly paths **with the generating command recorded
   alongside**. → §3.0

7. **Ship the crates.io compatibility *query*, never a compatibility table.** One script
   (`curl` + identifying `User-Agent` — crates.io 403s without one) answering "which Bevy
   does `<crate>@<ver>` require". Justified by hard evidence: a published snapshot table
   went ~70% wrong in ten weeks. Add `cargo tree -d | rg '^bevy'` as the always-on
   duplicate check and one dependabot group covering all `bevy*`/`avian*`/`leafwing*`/
   `lightyear*` crates so upgrades land atomically. → §4.1, §4.3

8. **Encode the version-attributed trap list as skill content, and prune the fixed ones.**
   Live in 0.20: `Commands` deferral/B0003, silent ordering ambiguity, change detection on
   `DerefMut`, message double-buffering (the #1 silent-no-op bug), `Update` vs
   `FixedUpdate`, async asset loading, state-transition timing, B0001 query conflicts,
   required components, `Option<Single>` multi-match, broad queries matching resource
   entities (0.19+), weakly-ordered built-in sets (0.20). Dead — must **not** appear as
   live advice: `EventWriter`(≤0.16), `Trigger<E>`/`OnAdd`(≤0.16), `Parent`/
   `despawn_recursive`(≤0.15), `get_many_mut`(≤0.17), `StateScoped`(≤0.16),
   `Pointer<Click>`/`Interaction`(≤0.19), `SceneRoot`(≤0.18). Map B0001–B0009 to their
   canonical `bevy.org/learn/errors/` URLs. → §3.1, §3.2

9. **Record the source-trust ordering explicitly, naming the dead sources.** The reason
   models are confidently wrong about Bevy is largely that `bevy_cheatbook` — the densest
   Bevy prose in the training corpus, and for years *the* recommended resource — froze at
   ~0.14/0.15 and now carries an explicit "no longer maintained" banner. Naming it (and
   `taintedcoders`) in the skill is more actionable than generic "prefer current sources"
   guidance, because the model recognizes those names and will otherwise reproduce their
   content in good faith. → §3.3

10. **Defer `bevy_lint`; revisit when upstreamed and on stable.** Its three valuable lints
    (`duplicate_bevy_dependencies`, `missing_reflect`,
    `camera_modification_in_fixed_update`) are all off-by-default and two are `nursery`;
    the cost is a permanently-installed pinned nightly alongside our Rust 1.98 stable pin.
    Get the first lint's value free from `cargo tree -d`. Do keep an eye on `bevy_cli` for
    wasm/scaffolding, but do not depend on it (alpha, 146 open issues, not on crates.io).
    → §2.9

---

## Source index

**Primary — Bevy project**
- Migration guide process: <https://github.com/bevyengine/bevy/blob/main/_release-content/migration_guides.md>
- Migration guide template: <https://github.com/bevyengine/bevy/blob/main/_release-content/migration_guides_template.md>
- Draft guides: <https://github.com/bevyengine/bevy/tree/main/_release-content/migration-guides>
- 0.19→0.20 guide (~80 entries): <https://bevy.org/learn/migration-guides/0-19-to-0-20/>
- 0.16→0.17 guide (Event/Message split): <https://bevy.org/learn/migration-guides/0-16-to-0-17/>
- Bevy 0.17 release notes: <https://bevy.org/news/bevy-0-17>
- `BufferedEvent -> Message` rename PR: <https://github.com/bevyengine/bevy/pull/20953>
- In-repo release-content tracking issue: <https://github.com/bevyengine/bevy/issues/18441>
- Error codes: <https://bevy.org/learn/errors/introduction> (B0001–B0009)
- Release process / RC cadence: <https://bevy.org/learn/contribute/project-information/release-process>
- Book: <https://bevy.org/learn/book/control-flow/messages>, <https://bevy.org/learn/book/storing-data/queries>
- Bevy Assets directory (carries "Supported bevy versions"): <https://bevy.org/assets/>

**Primary — local, version-exact [verified]**
- `~/.cargo/registry/src/index.crates.io-1949cf8c6b5b557f/bevy*-0.20.1/` (60+ crates)
- `bevy_ecs-0.20.1/src/message/{message_writer.rs:62,message_reader.rs:34}`; no
  `EventWriter`/`EventReader` anywhere in `bevy_ecs-0.20.1/src`
- `bevy_ecs-0.20.1/src/schedule/schedule.rs:1824-1900` — `LogLevel`, `ScheduleBuildSettings`
- `bevy-0.20.1/examples/README.md` (937-line generated index), 34 category dirs
- `bevy-0.20.1/examples/remote/{integration_test.rs,app_under_test.rs,client.rs,server.rs}`

**Agent tooling**
- `natepiano/bevy_brp`: <https://github.com/natepiano/bevy_brp> ·
  <https://raw.githubusercontent.com/natepiano/bevy_brp/main/mcp/README.md> ·
  <https://crates.io/crates/bevy_brp_mcp>
- `chrisgliddon/bevy-skills`: <https://github.com/chrisgliddon/bevy-skills> ·
  tester <https://github.com/chrisgliddon/bevy-skills-tester>
- `JedimEmO/mathias-agent-toolbox`: <https://github.com/jedimemo/mathias-agent-toolbox> ·
  <https://jedimemo.github.io/mathias-agent-toolbox/bevy/skills/bevy-api/SKILL.html> ·
  <https://jedimemo.github.io/mathias-agent-toolbox/bevy/skills/bevy-debug-inspection/SKILL.html> ·
  <https://jedimemo.github.io/mathias-agent-toolbox/bevy/skills/bevy-api/references/ecosystem.html>
- `jwhelland/bevy-dev-skill`: <https://github.com/jwhelland/bevy-dev-skill> ·
  <https://raw.githubusercontent.com/jwhelland/bevy-dev-skill/main/SKILL.md> ·
  `references/migration.md` · `references/offline-docs.md`
- `TheBevyFlock/bevy_cli` + `bevy_lint`: <https://github.com/TheBevyFlock/bevy_cli> ·
  <https://thebevyflock.github.io/bevy_cli/> ·
  <https://thebevyflock.github.io/bevy_cli/api/bevy_lint/lints/index.html>

**Real Bevy repos with agent config**
- <https://github.com/jan-xyz/walking-in-bevy/blob/main/AGENTS.md>
- <https://github.com/AnthonE/Gates>
- <https://github.com/paulrobello/hex-world>
- <https://github.com/bytemeadow/godot-bevy/blob/main/AGENTS.md>

**Community (currency-flagged)**
- `bevy_cheatbook`: <https://bevy-cheatbook.github.io/> — **explicitly unmaintained**, © 2021-2024
- `taintedcoders.com/bevy/*` — ~3 years old

**Ecosystem compatibility [verified 2026-12-24 via crates.io API]** — avian3d 0.8.0,
bevy_rapier3d 0.37.0, bevy_egui 0.43.2, bevy-inspector-egui 0.38.0,
leafwing-input-manager 0.22.0, bevy_asset_loader 0.28.1, bevy_tweening 0.17.0,
bevy_kira_audio 0.27.1, bevy_mod_debugdump 0.17.0, bevy_hanabi 0.20.0,
bevy_ecs_tilemap 0.20.0, bevy_enhanced_input 0.27.2, bevy_brp_mcp 0.24.1 — all on Bevy 0.20.
