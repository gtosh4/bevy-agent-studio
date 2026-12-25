# Slice: LLM & agent tooling aimed specifically at game development

Research notes, 2026-12-24. Author: `LlmGameDev` worker.
Scope: engine MCP servers / agent bridges, LLM game-generation research, PCG×LLM,
shipped-developer reality, Rust-specific agent experience.

Everything below is either (a) read directly from the primary artefact (repo README,
issue thread, paper PDF, docs page) or (b) explicitly marked **[unverified]**.
Reddit threads could not be fetched (bot wall) and are marked as such.

---

## 0. Executive judgement, up front

Three things are real and worth copying:

1. **Bevy already has a mature agent-bridge ecosystem built on BRP**, and at least three
   independent projects have converged on nearly the same tool roster. This is the single
   most directly applicable body of prior art for this project and it is *less than a year
   old*, so it is almost certainly not in the user's mental model.
2. **"Exit code 0 is a lie" is an empirically measured result**, not a hunch. One editorial
   team's 153 agent-gamedev failure records show **82% were not signalled by exit code, test
   result, hang, or editor error**. The repo's `run_app.sh --expect "<marker>"` contract is
   independently validated by that number, and the same source gives three more cheap gates
   worth adding.
3. **The hard part is not driving the game, it is judging it.** Every serious postmortem
   converges on the same failure: agents optimise whatever proxy you give them. An autopilot
   that wins is not a person playing; a test that enters through `?playtest` cannot tell you
   the front door is locked.

One thing is mostly hype: **"LLM builds a whole game" research**. GameGPT and its descendants
are org-chart papers with weak or absent executed-artefact evaluation. The honest benchmark
(GameDevBench, ICML 2026) puts the best agent at **53.8%** on *tutorial-derived* tasks.

---

# PART A — Pre-LLM / non-LLM prior art

This slice is mostly LLM-era by assignment, but four non-LLM lines bound it and are the
rigorous versions of what the LLM work keeps re-inventing badly.

## A1. Mixed-initiative design tools (2010–2016) — the rigorous ancestor of "LLM level designer"

- **Tanagra** (Smith, Whitehead, Mateas, *IEEE TCIAIG* 3(3), 2011) —
  https://www.computer.org/csdl/journal/ci/2011/03/05887401/13rRUwgQptT
  A reactive planner + constraint solver keeps a 2D platformer level **playable by
  construction** while the human edits it. The human places beats; the solver repairs the
  rest and *guarantees* the invariant.
  **Transferable mechanism:** the generator is a *repair* function under a hard invariant,
  not a sampler. An agent editing game content should call a validator that can fix, not just
  score — and the invariant should be machine-checkable (reachability, solvability).

- **Sentient Sketchbook** (Liapis, Yannakakis, Togelius, FDG 2013) —
  http://antoniosliapis.com/papers/sentient_sketchbook.pdf ; project page
  https://antoniosliapis.com/projects/project_sentient_sketchbook.php
  Designer draws a low-res *map sketch*; the tool continuously runs playability constraints
  and quality metrics (resource safety, exploration, balance) and shows **divergent
  suggestions** beside the current design.
  **Transferable mechanism:** two separate channels — (i) continuously-computed numeric
  feedback on the artefact in progress, (ii) a *small set of diverse alternatives* rather
  than one answer. Both map onto an agent loop: always return metrics with the artefact, and
  prefer N candidates over one.

- **Danesh** (Cook, Gow, Smith, Colton) — https://mkremins.github.io/refs/Danesh.pdf
  A tool for *understanding* a generator you already have: sample its output space, measure
  expressive range, and expose which parameters actually move which metric.
  **Transferable mechanism:** before trusting any generator (LLM or not), sample it N times
  and plot/measure the expressive range. An LLM content generator with no expressive-range
  measurement is unevaluated.

- Survey/framing: *Mixed-initiative content creation*, Liapis/Smith/Shaker, in the PCG book —
  https://link.springer.com/chapter/10.1007/978-3-319-42716-4_11 ; a 2025 tutorial update,
  *Boosting Mixed-Initiative Co-Creativity in Game Design*, ACM CSUR —
  https://dl.acm.org/doi/10.1145/3759914

## A2. Simulation-based evaluation / search-based PCG

- Togelius, Yannakakis, Stanley, Browne, *Search-Based Procedural Content Generation: A
  Taxonomy and Survey*, IEEE TCIAIG 3(3), 2011. The taxonomy that distinguishes **direct
  evaluation** (statistics of the artefact) from **simulation-based evaluation** (an AI agent
  plays it, and you score the playtrace).
  **Transferable mechanism:** this is exactly the scenario-runner + `RunReport` idea already
  mined from `exergon`/`instar`. Name it correctly: the RON scenario runner *is*
  simulation-based evaluation, and the `--seeds N` sweep *is* an expressive-range measurement.
  The literature says what to do with it next: define the metric targets explicitly, and
  report distance-from-target rather than pass/fail.

- **PCG Benchmark** (Khalifa, Gallotta, Barthet, Liapis, Togelius, Yannakakis, FDG 2025) —
  https://doi.org/10.1145/3723498.3723794 . Standard API over quality / diversity /
  controllability for level-generation problems.
  **Transferable mechanism:** the *three-axis* evaluation (quality, diversity, controllability)
  is a better report shape than a single pass/fail, and all three are computable headlessly.

## A3. Automated playtesting / QA bots (pre-LLM)

Covered more fully by the `GameVerification` sibling; the LLM-relevant residue is one finding
that recurs everywhere below:

**A bot's defects become the game's measured difficulty.** In the ALLFORCES study (§C1), a
4-player co-op prototype cleared a floor **1 run in 4**; the cause was the bot dodging at the
*start* of a 0.7 s telegraph with only 0.35 s of i-frames and a 0.9 s cooldown, so it was
always out of i-frames on impact. Fixing the bot's dodge timing took it to **8/8**. Only then
was the remaining difficulty real (94% of hits came while surrounded by ≥3 enemies; capping
simultaneous attackers at 2 per player fixed it).
**Transferable mechanism:** emit a **per-hit / per-run cause log** from the autoplayer, and
make "suspect the bot before the balance" an explicit rule in any balance-tuning skill.

## A4. The Unity/Unreal/Godot *headless* CLI surface — pre-dates agents entirely

The agent-era tools are mostly thin wrappers over CLI switches that have existed for a decade:
`godot --headless --script` / `--import` / `--export-release`
(https://docs.godotengine.org/en/stable/tutorials/editor/command_line_tutorial.html);
UE `-game -nullrhi`, `-RenderOffScreen`, `-ExecCmds="Automation RunTests …"`
(https://dev.epicgames.com/documentation/en-us/unreal-engine/unreal-engine-command-line-arguments-reference);
Unity `-batchmode -executeMethod -runTests`.
**Finding:** teams that wired these up directly (Godot) reported a *better* agent experience
than teams that went through an editor-attached MCP (Unity), because the CLI path is
unattended-safe and the editor path dies on crashes and domain reloads. See §C1.

---

# PART B — LLM / agent prior art

## B1. Bevy-specific agent bridges — the most relevant prior art that exists

Bevy ships **BRP** (`bevy_remote::RemotePlugin` + `RemoteHttpPlugin`), JSON-RPC 2.0 over HTTP
on `127.0.0.1:15702` — https://docs.rs/bevy/latest/bevy/remote/index.html . Built-in methods
cover the reflected ECS: `world.query`, `world.get_components`, `world.list_components`,
`world.spawn_entity`, `bevy/insert`, `bevy/remove`, `bevy/mutate_component`, resource get/
insert/list/mutate, `bevy/reparent`, plus **watch (streaming)** variants and `rpc.discover` /
`registry.schema`. Everything below sits on top of it.

### `bevy_brp_mcp` + `bevy_brp_extras` (natepiano) — the established one
https://github.com/natepiano/bevy_brp (crate at `mcp/`), README read in full.
**Bevy 0.20 → bevy_brp_mcp 0.24.0–0.24.1.** Dual MIT/Apache-2.0. Companion in-app plugin
`bevy_brp_extras` registers extra BRP methods.

What it actually exposes beyond raw BRP:
- **App discovery & launch**: `brp_list_bevy` finds Bevy apps/examples in the workspace,
  `brp_launch` starts one, **capturing stdout to a temp file and handing the agent a path**
  rather than blocking on the process. `read_log` reads it.
- `brp_type_guide` — generated JSON shapes + mutation paths for reflected components. This
  tool exists *because the model cannot otherwise guess how to serialise a reflected type*.
- `world_find_entities_by_name` — exact/prefix/suffix/contains over `Name`, returns canonical
  `u64` entity IDs. (MCP-local convenience built from `world.query`; no extras crate needed.)
- `world_get_components_watch` — streaming component change monitoring.
- `brp_list_agent_tools` — an app can **publish a curated subset of its own BRP methods** as
  an agent-facing catalog with name/description/JSON schemas; `brp_execute` validates the
  method against live `rpc.discover` before forwarding. Catalog entries are *not* native MCP
  tools, so the context cost stays flat as the game grows.
- Extras input/IO: `screenshot` (full window, camera viewport, entity-ID crop, or unique
  `Name` crop with padding), `start_recording`/`stop_recording` (ffmpeg MP4, reports
  `repeated_frames` when the app or encoder was late), `send_keys`, `type_text` (one char
  every two frames), `click_mouse`/`drag_mouse`/`scroll_mouse`/`move_mouse`, trackpad
  gestures, **simulated gamepad** (`connect_gamepad`, `send_gamepad_button`,
  `set_gamepad_axis` with analog values), `get_diagnostics` (FPS/frame time),
  `set_window_title`, graceful `shutdown`.

Honest limits the README itself states (good signal):
- Bevy 0.20's `rpc_discover` reports method **names but not descriptions or schemas**.
- A screenshot succeeding "does not assert that scene content is nonuniform. A minimized,
  hidden, or fully occluded primary-window surface may legitimately produce a black image."
  → the explicit fix is to render to a **retained image / offscreen target** instead of
  depending on window presentation.
- Camera inference only works when exactly one eligible camera is unambiguous; "Bevy has no
  universal primary camera."

**Transferable mechanisms (several, all cheap):**
1. **Never block on the app.** Launch it, tee stdout to a known path, hand the agent the
   path. (The repo's `run_app.sh` already does the marker half; the "agent reads a log file
   instead of waiting" half is the other half.)
2. **A type-guide tool is mandatory, not optional.** Any agent surface over reflected Bevy
   types needs generated spawn/insert examples and mutation paths, or the model writes
   malformed JSON every time.
3. **Curated per-game tool catalog as data, not as MCP tools** — keeps the tool list flat
   while letting each game publish its own verbs.
4. **Offscreen render target for capture**, so a black frame means "the game drew black",
   not "the compositor wasn't presenting".

### `bevy_mcp_harness` (docs.rs 0.5.0) — the best *architecture* writeup
https://docs.rs/bevy_mcp_harness/latest/bevy_mcp_harness — "Let an AI agent play your Bevy
game." Three layers: BRP as data layer; custom BRP methods as game tools; an **in-process MCP
server** (`rmcp`, Streamable HTTP, `127.0.0.1:15710`) proxying to BRP over loopback. Ported
from a prototype's `dev/tool_api` under an ADR.

The specific things worth stealing, in order:
- **`game/state` — a host-registered snapshot hook.** Verbatim rationale: *"agents work better
  with a small structured view than raw ECS dumps."* This is the central insight and it
  contradicts the naive "just expose the ECS" instinct.
- **`game/ui` — an accessibility-tree dump of labelled rects + text in screenshot pixel
  space**, "so the model reads rows instead of OCR-ing pixels." Pairs a text tree with the
  screenshot in the same coordinate system.
- **Input must be injected as *messages*, not written to resources.** Verbatim: "bevy's input
  systems clear or overwrite the input resources every frame, so they can't be written
  directly." So: `KeyboardInput` messages (so `just_pressed` comes from Bevy's own system),
  `MouseButtonInput`/`MouseMotion`/`MouseWheel` plus driving `bevy_picking`'s `PointerInput`
  pipeline, and `RawGamepadEvent`s for a synthetic gamepad entity **so dead zones, shared-
  device ownership and per-context device selection all run exactly as for a human**.
- **`plan_check` preconditions.** `register_game_method_with_precondition` attaches a
  `&World`-reading check to a method; a pre-flight `plan_check` tool lets the agent verify a
  whole multi-step sequence *would* pass before sending any of it.
- **`read_guide`** serves agent playbooks **compiled into the binary**, so an agent connected
  to the server can read the playtesting guide with zero setup.
- `OffscreenMode::Owned(UVec2)` — headless agent host renders into a 1280×800 offscreen
  texture (default = Steam Deck 800p).
- `isolated_screenshots_dir(base, brp_port)` — screenshot dirs keyed by BRP port for **fleet
  testing** (many app instances at once).
- Explicit security line: "Never enable this in player-facing builds… BRP is unauthenticated
  by design — localhost bind only."
- Honest limit: the MCP layer "owns only the protocol surface… never the `World`", because
  handlers are async and run outside Bevy's world.

### `bevy_fairy` (bevy-coven / @Ladvien) — Bevy 0.20, v0.13.0, Apache-2.0/MIT
https://github.com/bevy-coven/bevy_fairy . One crate, two halves (plugin + `bevy-fairy` MCP
server over stdio). Self-labelled **"⚠️ Vibe Coded"** — read the code before relying on it.
Measured justification for in-process capture, quoted: a window-focused capture had **7,188
distinct colours; with another app in front it had one**. And `tests/plugin_leaf.rs` **fails
the build if the plugin's dependency graph ever gains a crate that could synthesise an OS
event** — a structural guarantee that nothing touches the desktop.

Tools worth noting:
- `observe` — a short phrase query returning entities + component values, with `diff: true`
  comparing against the last read.
- `watch` — samples a method repeatedly and reports **which fields moved and which stopped**,
  each sample stamped with the game frame.
- `burst` — a sequence of frames returned as **one contact sheet** (one image, many frames).
- `bevy_fairy/ring` — records N frames *inside the game* and freezes on a trigger.
- `commands` / `run` — lists the game's own registered commands with typed params and a worked
  example, and calls one. `scene save` writes the recorded run to a file that
  `BEVY_FAIRY_SCENE` replays at startup. (= deterministic repro from an exploratory session.)
- `hypothesis` — runs a claim against the live game over many iterations, **restoring state
  after each**. `experiment` — spawn/modify/delete with step-back history.
- `detect_anomaly` — scores velocities and state inconsistencies against thresholds you set.
- `guide` — posts a script the *game draws on screen* one step at a time, advancing when a
  checkpoint the game registered passes. I.e. the agent can ask the human at the keyboard to
  do the thing the agent cannot.
- `screenshot` returns **the frame numbers it was asked on and delivered on**, and a `rect`
  outside the picture is **refused rather than clamped**.
- Honest limit, stated: "It cannot see frame time, CPU or memory: BRP does not report them,
  and the tools say so rather than make up a number."
- `docs/mcp-tools.md` is **generated from the server's own `tools/list`, so it cannot drift**.
- `evals/` measures whether an agent with only this server can answer debugging questions
  about a fixture game **with a planted bug** (a spinner whose value stops changing).

### Others in the family
- `Nub/bevy_mcp` — smaller MCP↔BRP bridge. https://github.com/Nub/bevy_mcp
- `ladvien/bevy_debugger_mcp` (v0.1.2) — "experiments with automatic rollback", anomaly
  analysis, session recording. Predecessor of `bevy_fairy`.
- `rltvty/bevy-mcp` — *source-editing* assistant, not a live-app bridge. Different thing.
- `IronAdamant/Grok-Bevy` — MCP + CLI, "doctor", 2D/3D scaffold, live BRP query/screenshot.
  **[unverified beyond its README summary]**

### The strongest critique of the whole BRP-bridge approach
https://github.com/intendednull/buiy/blob/main/docs/prior-art/llm-agent-interface/bevy-mcp-bridges.md
(a third party's prior-art note, read in full). Argument, quoted in substance:

> **Raw components are not a semantic UI model.** What comes back is a flat soup of
> `Transform`, `Node`, `BackgroundColor`, `Text`, `Interaction`, plus every gameplay component,
> keyed by opaque `Entity` ids. Nothing says "this is a button labeled *Save*, enabled, that
> responds to a press." … That inference is brittle, version-specific, and re-derived on every
> call. The `brp_type_guide` tool is itself evidence of the gap.

Their conclusion: use the **accessibility snapshot** model that Playwright-MCP uses for the
web (role + name + state), not the DOM-equivalent; keep raw BRP as an **opt-in debug tier**;
never let the agent mutate `BackgroundColor` when it should be invoking the button's action.

**This is the single most important design argument in the slice**, and note that
`bevy_mcp_harness` independently arrived at the same answer (`game/state` + `game/ui`).
Two process boundaries and two protocol hops (MCP stdio → HTTP JSON-RPC) is also a real cost
the critique names.

### Bevy's own position
- `bevyengine/bevy#23867` *"Improve agentic coding for Bevy projects with versioned
  Agents.md"* (open, labels `C-Feature X-Needs-SME A-Cross-Cutting S-Needs-Goal`) —
  https://github.com/bevyengine/bevy/issues/23867 . Proposes a CLI/cargo subcommand generating
  a project-local `AGENTS.md` with a **version-matched doc index**, Bevy-specific pitfalls, and
  migration-guide pointers, modelled on Next.js shipping version-matched docs. The author
  explicitly separates this from Bevy's **AI contribution policy**
  (https://bevy.org/learn/contribute/policies/ai/), which prohibits LLM contributions *to Bevy
  itself*. **Status: open, no core-team commitment observed.**
- Bevy ships breaking changes **~every 3 months** (stated in the README and quick-start:
  https://bevy.org/learn/quick-start) with per-release migration guides
  (https://github.com/bevyengine/bevy/blob/main/_release-content/migration_guides.md).
- `ast-grep` published a semi-automated Bevy migration walkthrough —
  https://ast-grep.github.io/blog/migrate-bevy . **Transferable:** API churn is partly a
  *codemod* problem, and this repo's tooling already includes `ast_edit`.

### An existing third-party Bevy agent skill set — direct prior art for the next phase
`jedimemo/mathias-agent-toolbox` — https://jedimemo.github.io/mathias-agent-toolbox/ .
Two Bevy skills, both read in full:

- **`bevy-api`** ("Bevy API: what is current, and how to check"). Its design is the lesson:
  it is **not a tutorial**; it holds only *the names that changed* plus **the procedure for
  checking anything it doesn't hold**. Procedure: read the resolved version with
  `grep -A1 '^name = "bevy"$' Cargo.lock`, then grep the on-disk crate source under
  `~/.cargo/registry/src/*/bevy_ecs-0.20.0/src` — "If `cargo check` rejects a name this skill
  gave you, trust the compiler and the source." Plus a hard rule: **do not bump Bevy as a side
  effect of another task** (ecosystem crates trail a release by weeks). It carries a 0.19→0.20
  delta table (`On<Add, Health>` → `On<Add<Health>>`, `Interaction` → `Hovered`/`Pressed`,
  `set_if_neq` → `set_if_different`, `iter_many` now yields `Result`, `Name::from` only takes
  `&'static str`, WGSL → WESL, exclusive systems become ordinary `&mut World` params, …).
- **`bevy-debug-inspection`** — a **probe ladder** (reproduce narrowly → static evidence →
  headless logic harness → live ECS → correlate visuals with state → symptom playbook →
  regression test), a **symptom→probe table**, and an "Inspection Contract": gate behind an
  `agent_inspect` feature, derive+register `Reflect`, put `Name` on player/camera/UI
  roots/bosses/levels/spawners, deterministic launch inputs (scenario, seed, fixed frame
  count, scripted input, screenshot path), custom snapshot hooks, stable grep-friendly artefact
  paths **including the command that generated them**. And an **Evidence Standard**: an answer
  is not complete until it names repro command, observed evidence, root cause *in Bevy terms*,
  and verification + regression protection, "or a clear statement of what could not be
  verified."

**Transferable mechanism (the big one):** an engine-API skill should be *a diff plus a
verification procedure*, never a tutorial, because the tutorial half rots in 3 months and the
procedure half never does. Point the agent at `Cargo.lock` and the vendored crate source.

## B2. Other engines' MCP servers — what they expose and what breaks

### Unity — many servers, one dominant, well-documented failure modes
Dominant community server: **CoplayDev/unity-mcp** ("MCP for Unity", package
`com.coplaydev.unity-mcp`, Python FastMCP server + Unity package).
Docs: https://coplaydev.github.io/unity-mcp/ ; tool reference read in full at
https://github.com/CoplayDev/unity-mcp/blob/beta/unity-mcp-skill/references/tools-reference.md

Surface (abridged): `manage_scene` (CRUD, paginated `get_hierarchy`, multi-scene,
`validate`/`auto_repair` for missing scripts & broken prefabs), `find_gameobjects`,
`manage_gameobject`, `manage_components`, script tools (`apply_text_edits` by range,
`script_apply_edits` structured — `manage_script` is a **legacy router with no update
action**), assets, materials/shaders, UI, editor control, build, **testing**, search, camera,
graphics, packages, physics, ProBuilder, **profiler**, docs, animation, VFX, asset generation.
Plus `batch_execute` (≤25 commands, "10-100x faster", **explicitly not transactional**),
`set_active_instance` for multi-editor routing, `refresh_unity(mode, scope, compile,
wait_for_ready)`, and a `mcpforunity://project/info` **resource** reporting Unity version,
render pipeline (`BuiltIn`/`Universal`/`HighDefinition`), `activeInputHandler`
(`Old`/`New`/`Both`), and which packages are installed.

**Two design ideas worth stealing:**
- **Tool *groups* with runtime activation.** `manage_tools(action="activate"|"deactivate",
  group=…)`; over HTTP **only `core` starts enabled**. Groups: core, animation, asset_gen,
  docs, probuilder, profiling, scripting_ext, testing, ui, vfx. Explicit motivation: context
  window + prompt cache. (Godot-MCP does the same with `--tools`; Unreal does it with
  meta-tools — see below. Three independent convergences.)
- **A capability-probe resource read *before* acting.** "detect project capabilities before
  making assumptions about UI, input, or rendering setup." The tool reference then gives
  explicit decision rules keyed off those fields.

**What actually breaks (primary sources, issue threads read):**
- **#861 — `read_console` returns zero entries when C# compilation errors exist.**
  https://github.com/CoplayDev/unity-mcp/issues/861 . Reporter's framing, verbatim: *"AI agents
  have **no MCP-based way to detect compilation failures** after editing scripts -- arguably
  the single most important feedback loop for code-editing agents."* Root cause: the tool
  reflects into Unity's internal `LogEntries` buffer, and when compilation fails the **domain
  reload does not complete**. Workaround was tailing `Editor.log` for `error CS\d{4}`.
  Maintainer's first three hypotheses (console search filter / HTTP vs stdio / two editor
  instances) were all wrong.
- **#1239 — `read_console` silently returns `success: true` with zero entries when the Console
  window's severity toggles are off** (filter inheritance). https://github.com/CoplayDev/unity-mcp/issues/1239
- **#1348 — severity misclassified** (Log→Warning, Warning→Error) on Unity 6000.5.4f1 because
  `LogEntry.mode` bit 10 shifted. https://github.com/CoplayDev/unity-mcp/issues/1348
- **#1434 — the MCP server's *own* transport diagnostics ("write FAIL", "Client handler
  exited") pollute `read_console` error/warning results.** https://github.com/CoplayDev/unity-mcp/issues/1434
- **#1508 — `execute_code` drops the error text on timeout/disconnect, returning
  `{"success": false, "message": null, "data": null}`.** https://github.com/CoplayDev/unity-mcp/issues/1508
- **#1207 — bridge WebSocket drops every few minutes under load, close code 1005, clustered on
  domain-reload and PlayMode `run_tests` boundaries.** https://github.com/CoplayDev/unity-mcp/issues/1207
- The project's own skill file opens with *"After Writing/Editing Scripts: Wait for Compilation
  and Check Console"* — https://github.com/CoplayDev/unity-mcp/blob/beta/.claude/skills/unity-mcp-skill/SKILL.md

**The pattern across all six:** the *compile/log feedback channel is the fragile part*, not the
mutation API. Scraping an editor's UI log buffer is structurally unreliable — filters, bit
layouts, reload boundaries and the tool's own noise all corrupt it. **Transferable mechanism:
read the compiler's own output from a process you own, never an editor's in-memory log view.**
That is one more argument for this repo's own-the-process `run_app.sh` design.

Unity's official AI/MCP support was **public beta** as of 2026-05-11
(https://unity.com/blog/unity-ai-mcp-how-to-get-started).

### Unreal — Epic ships it, and ships an official skill with it
- Official plugin docs: https://dev.epicgames.com/documentation/unreal-engine/unreal-mcp-in-unreal-editor
  (Experimental in 5.8; 5.9 docs still say API/data formats can change at any time).
  Exposes actors, Blueprints & Widget Blueprints, materials, MetaSounds, PCG, Niagara,
  Sequencer, Slate inspection, automation tests, Live Coding. A third-party census counted
  **22 toolsets / 282 tools** (https://sidewalkstudio.dev/guides/unreal-mcp — **[unverified]**,
  secondary).
- 5.9 release notes contain two revealing fixes: PIE can be started with no options, console
  commands run through the console instead of Python, and **"screenshot tools report an error
  instead of returning a black image when the editor can't render."**
  https://dev.epicgames.com/documentation/unreal-engine/unreal-engine-5-9-preview-release-notes
  (Exactly the hazard `bevy_brp_mcp` documents.)
- Epic also runs external agents **inside the editor over ACP** (Agent Client Protocol),
  connecting them to the same MCP server:
  https://dev.epicgames.com/documentation/unreal-engine/run-external-ai-agents-in-the-unreal-assistant-panel-in-unreal-engine

**Epic's official Claude Code skill** — read in full:
https://github.com/EpicGames/unreal-engine-skills-for-claude-code-plugin/blob/main/skills/unreal-mcp/SKILL.md
This is the closest existing artefact to what this repo is about to write, and its structure
is worth copying:
- **Three meta-tools only.** `list_toolsets`, `describe_toolset`, `call_tool`. Individual tool
  names "are **not in `tools/list`**… dispatched server-side through `call_tool` and never
  registered as native MCP tools. This is deliberate. It keeps your context window small and
  the prompt cache warm." **Discovery on demand** replaces memorisation.
- **A dense trigger list in the `description`** including *implicit* signals: asset prefixes
  `BP_`, `WBP_`, `M_`, `MI_`, `NS_`, `CR_`, `SK_`, `SM_`, `ABP_`; UE C++ macros; `.uproject`;
  "Content Browser"; "PlayerStart" — **plus explicit anti-triggers** ("Skip for: pure
  conceptual/docs questions, Unity, Godot, or unrelated uses of 'blueprint'").
- **Five safety rules**, each the scar of a real failure: save before *and* after bulk changes
  ("MCP edits are not always undoable, especially across compilation boundaries"); wait for
  compilation via `LiveCodingToolset.CompileLiveCoding`, "which blocks until the compile
  actually finishes and surfaces MSVC diagnostics"; serialise dependent calls because MCP
  accepts concurrent requests and **request order does not guarantee completion order**;
  **"Always check the result… many tools return a status that flips between success and
  failure with no exception thrown on the wire… Treat anything that isn't an explicit success
  as a stop."**; and "Mind PIE" — editor-only tools behave differently while play is active.
- **Diagnosis rule:** "Missing tools do not prove that the editor is stopped… `unreal_mcp_status`
  reports the proxy's session state, not current reachability. Verify recovery with a
  read-only Unreal tool call."
- **Project-registered Agent Skills.** A project or plugin registers named instruction bundles
  via `AgentSkillToolset.ListSkills` / `GetSkills`; the skill tells the agent to check for them
  **"whenever you start unfamiliar work in a project rather than just once"**, and that a
  relevant project skill **overrides generic defaults**.
- Companion skills `create-toolset` and `unreal-skill` (how to author a skill).

### Godot — `OREBRON/godot-mcp`, the best-engineered small one
https://github.com/OREBRON/godot-mcp (Go, single static binary, Godot 4.4+; README read in
full). Architecture: the server **runs Godot itself** for `script_check`/`class_info`/
`game_run`/`game_output`/`game_stop`; the **running game dials back** over a loopback
WebSocket with a token passed in its environment; a separate editor plugin is the listener for
scene edits. **Most `game_*` tools need neither the editor nor the plugin.**

Design notes that are directly transferable and were each written down as a scar:
- **"Godot exits with 0 even when a script fails to parse. `script_check` therefore reads the
  error lines Godot prints, never the exit code."** `export_build` likewise "succeeds only when
  the file was written by this run, whatever the exit code."
- **`game_time`** — pause / resume / **step exactly N physics frames then pause again**, "for
  checks that come out the same every run". Implementation detail that matters: it waits for
  one *extra* `physics_frame` signal because the signal fires before `_physics_process`.
  Combined with `game_input {pressed: true}` to hold an input across steps, "the result is the
  same every run."
- **"Headless games get their real window size."** The headless display server makes a 64×64
  window; the harness resizes it to the on-screen size "so the UI lays out the same and clicks
  land where they would." (Independently confirmed as a real bug source in §C1.)
- **`game_wait`** — block until a node exists / a signal fires / a property reaches a value,
  with a timeout. This is the same shape as the `advance_until` predicate already in the
  repo's scenario-runner prior art.
- **Errors carry a stable `code` plus a `hint`**: `NODE_NOT_FOUND` lists the children that do
  exist at that path; `PROPERTY_NOT_FOUND` suggests similar names.
- **No undo tool**, deliberately: plugins can't drive the editor's own undo stack without
  desynchronising it, so edits go into the editor's history and "an agent reverts its own
  change by making the opposite one."
- **One writer per project** — writing a `.tscn` by hand while the editor has it open loses
  changes on the editor's next save.
- Path safety: everything normalised to `res://`, refuses `..`, symlinks out of project, **and
  wrong letter case** (works on macOS/Windows, breaks on Linux and in exported `.pck`).
- Process trees: own process group on Unix, `taskkill /T` on Windows, with the limitation
  documented.
- **`TestAgentEval`** — real Claude Code CLI (`claude -p`) runs real tasks against a fresh copy
  of a demo project with only this server + file tools, `--setting-sources ""` so the
  developer's own `CLAUDE.md`/hooks stay out. **A programmatic grader checks project files or
  the answer; "no model judges the result."** Results include per-task transcript, pass/fail
  with grader reasons, turns, tool calls by name, **the tool calls that failed with their error
  text**, cost and duration. Budget capped per task (`--max-budget-usd`).
  → **This is the correct way to evaluate an agent toolkit** and is cheap to copy.

Other Godot servers exist (Coding-Solo `godot-mcp`, NPGameDev Toolkit, Ivan Murzak's
Godot-MCP); comparison write-ups are secondary/SEO-flavoured — **[unverified]**.

### Blender — covered by the `GenerativeArt` sibling; two findings only
`ahujasid/mcp-for-blender` (community, not Blender Foundation) centres on
`execute_blender_code` — arbitrary Python, with the README's own warning to always save first.
Issue #430: no progress/timeout story for long-running operations, and **a single-client
socket that a crashed client leaves blocked**
(https://github.com/ahujasid/mcp-for-blender/issues/430). PR #384: every MCP client session
opens its own persistent socket, so multiple Claude windows against one Blender fail
intermittently (https://github.com/ahujasid/mcp-for-blender/pull/384).
There is now also an official **Blender Lab MCP Server**. **[unverified: official server's
scope]**
→ Relevant only as a negative: **this repo's `greybox.py` (headless Blender driven by a JSON
kit spec, deterministic, byte-identical) is a strictly better design than an interactive
socket-attached Blender MCP.** Don't trade it for one.

## B3. LLM game *generation* research — mostly thin, one honest benchmark

**Building games (what we care about):**
- **GameGPT** (Chen et al., arXiv:2310.08067) — https://arxiv.org/abs/2310.08067 .
  Multi-agent framework; the contribution is a role split plus "dual collaboration" to reduce
  hallucination *and redundancy* (unnecessary tasks/code treated as a first-class failure).
  **Criticism:** a 2026 survey of game-creation agents tabulates GameGPT's "executed or
  rendered evidence" as *workflow review and completion* — i.e. the evaluation is the agents
  reviewing themselves, not a running artefact
  (https://arxiv.org/pdf/2610.16776). Treat as an org-chart paper. The one genuinely useful
  idea is **redundancy as a tracked failure mode alongside hallucination** — directly relevant
  given the swarm postmortem in §C2 (646,000 words of planning for 20,200 lines shipped).
- **GameDevBench** (Chi, Fang, Yayavaram ×2, Karten, Wei, Chen, Wang, Chen, Talwalkar,
  Donahue — ICML 2026, PMLR 306:19395–19423) —
  https://proceedings.mlr.press/v306/chi26a.html , code https://github.com/waynchi/gamedevbench
  **The honest numbers in this slice.** 333 tasks derived from web/video tutorials; average
  solution needs **>3× the lines of code and file changes** of prior SWE benchmarks. Best
  agent+method: **53.8%**. Success drops **51.4% → 33.0%** moving from gameplay-oriented tasks
  to 2D-graphics tasks, correlating with multimodal complexity. And the actionable result:
  **two simple image- and video-based feedback mechanisms raised GPT-5.4 from 41.1% → 52.0%.**
  **Transferable mechanism:** *feeding the agent rendered frames (and short video) of its own
  change is worth ~11 points*, which is the strongest quantitative justification available for
  wiring screenshots/recordings into the loop rather than treating them as a nicety.
- `GameASG-Bench` (arXiv 2609.21293) and `GamED.AI`, `GD-KS`, `OpenGame`, `AutoUE` — a growing
  pile; **[unverified, skimmed via abstracts only]**. The useful framing from GameASG-Bench:
  game-generation systems address *two* problems — "coordinating construction" and "obtaining
  useful feedback" — and almost everyone works on the first.

**LLM agents *as* game content (different thing; carries prompting lessons only):**
- **Voyager** (Wang et al., arXiv:2305.16291) — https://arxiv.org/html/2305.16291 .
  Three parts: automatic curriculum, a **skill library of executable code indexed by
  LLM-written descriptions** (retrieve top-5 by embedding of a query built from the task +
  environment feedback), and an iterative prompting loop fed by **execution errors and
  environment feedback**. Ablations (§3.4): removing the curriculum → **93% fewer items**
  discovered; removing the skill library hurts long-horizon performance.
  **Transferable mechanisms, both prompting-level:** (1) a **retrievable library of verified
  executable procedures keyed by natural-language description** is worth more than a longer
  prompt — this maps onto the repo's scenario-runner steps and the "commands the game
  registers" idea from `bevy_fairy`; (2) the agent iterates against **the environment's own
  error messages**, never a self-assessment.
  **Caveat:** Voyager is GPT-4-dependent and expensive (noted by Odyssey, IJCAI 2025:
  https://ijcai.org/proceedings/2025/0022.pdf), and open-weight replications "falter on
  elementary tasks" (MindForge, NeurIPS 2025).
- Generative Agents (Park et al.) — NPC simulation; no transferable build-the-game mechanism.
  Skip.

## B4. PCG × LLM — one paper worth reading, and it is self-critical

**Agentic PCG** (Jiang, Earle, Khalifa, Togelius — NYU Game Innovation Lab) —
https://zenodo.org/records/19355469/files/AgenticPCG%20%282%29.pdf ,
project https://jiangzehua.github.io/AgenticPCG/ . Read in full.

The design, which is the transferable part:
- Level design cast as **hill climbing with an LLM proposing edits**. Each step the model gets
  the current level + evaluation metrics + feedback from prior steps, and replies with
  **rationale, plan, and tool calls** — or STOP.
- **Tools are both primitive brushes *and* classical PCG algorithms**: place tile / draw line /
  fill-or-outline rect, plus `random`, `maze` (DFS), `bsp`, `digger` (random-walk cave), `wfc`,
  and refinement tools `ca` (cellular-automaton smoothing) and `connect` (fill tiny regions,
  join the rest with corridors). Each has a prose description including *when it fails*
  ("`ca` applied to a uniform level does nothing; apply `random` first").
- **An acceptance test outside the model.** Candidate accepted only if a scalar loss improves:
  weighted sum of controllable-metric alignment (`−w·|x−x*|` or `+w·x`), a large
  solvability bonus/penalty, structural-validity terms, and a **change penalty** once >60% of
  tiles differ from the last accepted level. Simulated annealing or ε-greedy for escapes.
  Budget = `m·H·W` accepted tile changes; a **circuit breaker after consecutive LLM errors**.
- **Conversation window of k turns** carrying accept/reject + reason, per-metric deltas, and
  **tool-call success rates**.
- Results across Binary, Binary Door, Zelda, Lode Runner, Sokoban, SMB (A* and greedy players),
  8 model backbones including a locally-served Qwen3.5-35B-A3B on 2×4090.

The self-criticism, which is the finding:
> "most LLM generators are able to easily **saturate these evaluation scores** (e.g. quality
> score is often 1.0 on binary domains)."

And the degenerate-optimum observation: in Binary, all frontier models converge on **the
zig-zag**, "the optimal (but degenerate) strategy". In SMB they are "capable but unambitious" —
flat low levels with bottomless pits to force jumps. And the loss "captures only a limited
subset of the design objectives"; pushed too hard on functional constraints, "the search
process may become overly rigid," crowding out the free-form intent. Also: *Lode Runner*'s
human-dataset-similarity metric is called out as a weak and possibly confounding proxy for
"interestingness".

Behavioural spread worth knowing: on a 50×50 Zelda task both agents reached ~the same score,
but Gemini 3 Flash did it in **5 steps / 30 tool calls** with one 83%-of-map rewrite, while
Gemini 2.5 Pro took **100 steps / 269 tool calls** at an **8% acceptance rate**. Same outcome,
30× the cost. → **Measure tool-call count and acceptance rate, not just the final score.**

Conclusion they draw and I agree with: *"previous PCG methods are not made obsolete by LLMs.
Instead, they become modular components that an LLM agent can invoke."*

**Transferable mechanisms:**
1. **Loss outside the model + accept/reject + reason fed back.** The model proposes; a
   deterministic scorer disposes. This is a better shape than "ask the LLM to self-review".
2. **Change penalty.** Penalise edits that rewrite more than X% of the artefact. Cheap, and
   directly applicable to agents editing game content/levels/config.
3. **Circuit breaker on consecutive tool errors.**
4. **Report quality / diversity / controllability as three numbers**, and when a score
   saturates, **the benchmark is wrong, not the agent good.**

Related, for completeness: *Level Generation Through Large Language Models* (Todd, Earle et
al., FDG 2023, https://dl.acm.org/doi/10.1145/3582437.3587211 — Sokoban, performance scales
with dataset size, controllability only "preliminary"); **MarioGPT** (Sudhakaran et al.,
NeurIPS 2023, https://proceedings.neurips.cc/paper_files/paper/2023/file/a9bbeb2858dfbdbd4c19814e5d80ec60-Paper-Conference.pdf
— A* completes 88% of 250 generated levels; **a 2026 FDG taxonomy paper classifies MarioGPT as
*not* a PCG-LLM system** because the LLM is just a fine-tuned generator with no PCG components,
https://dl.acm.org/doi/10.1145/3815598.3815694). *On the Evaluation of Procedural Level
Generation Systems* (https://dl.acm.org/doi/fullHtml/10.1145/3649921.3650016) is the right
reference for why controllability is the metric designers actually need.

---

# PART C — Shipped reality

## C1. The best empirical source in the whole slice
**ALLFORCES editorial team, "Claude Code でゲームエンジン開発を回す環境"** (2026-11-19, Japanese) —
https://ai-media.co.jp/claude-code-game-engine
Godot ×4 (4.4–4.7, one C#), Unreal ×2 (5.8.4), Unity ×1 (6000.0, migrated from 2018).
**7,878 Godot commits over 5 months, 6,358 (81%) carrying `Co-Authored-By: Claude`.** Claude
Code wrote one markdown failure record per time-consuming failure; **153 were re-read and
classified.** Limits the authors state themselves: single team, Godot-heavy (139 vs 14),
labels assigned by AI with no human adjudication, autoplay comparisons only 3 runs per
condition. Even discounted, the measurements are specific and reproducible.

**The headline: 125/153 (82%) of failures were signalled by *nothing*** — not exit code, not
test result, not crash/hang/timeout, not an editor error dialog. For engine-API misuse
specifically, **20 of 24**. Inter-rater: two independent AI labellers agreed on 144/153; each
alone gives 80%.

Concrete instances:
- 40 Godot measurement scripts run headless in parallel **all exited 0 and all "passed"**,
  while every one of them aborted at `SCRIPT ERROR: Invalid call. Nonexistent 'String'
  constructor.` (Godot 4 has no int→String constructor). Caught only by a **cross-field
  consistency check**: "attempts = 0 but kills > 0".
- A C# Godot project without a `.sln`: `--export-release` printed **154 warnings, built no C#
  assembly, exited 0**, last line "completed with warnings".
- Opposite failure: a syntax error in a loaded test script made Godot **run forever without
  reaching the quit call** → timeouts are mandatory.

Their five-gate table (ordered by how often it runs), all of which avoid exit code:

| Stage | Pass criterion | The failure that caused it |
|---|---|---|
| Build | exit code **+ count of `ERROR` lines + the expected artefact exists** | export that exited 0 with no C# assembly |
| Test | exit code **+ zero `SCRIPT ERROR` lines + test count matches expectation** | the 40 "passing" scripts |
| Capture | **capture with the shipping renderer** and compare pixel values; **wait by engine-rendered frame count** | colour mis-calibration; a script that captured 0 images |
| Autoplay | **per-match log of why it lost**, counted | bot's dodge defect read as game difficulty |
| Shared server | watchdog on disk cap; launch args disabling outbound telemetry; per-process-group kill | 3 recordings ballooned to 41/137/285 GB and filled a 3.5 TB disk |

**The lavapipe finding — directly validates this repo's harness.** Capturing with Godot's
OpenGL *Compatibility* renderer while players run Vulkan *Forward+* gave different colours
from the same shaders: a character authored at 0.5 captured ~0.5 under Compatibility but
**0.73** under Forward+; a shadowed wall 0.31 vs 0.08. Measured against a real GTX 1080 Ti at
**0.18**, **lavapipe gave 0.19 and Compatibility gave 0.37**. I.e. **CPU Vulkan (lavapipe) is
pixel-faithful to the shipping renderer; a different renderer is not.** Cost: ~**0.4 s per
frame at 1920×1080**. (Unreal + lavapipe crashed twice for them; they used an H200 instead.)

Other directly reusable findings:
- **Headless window size lies.** `godot --headless` gives a 64×64 window; a layout check that
  measured text at 33 px in a real window measured **66 px** headless and falsely reported
  overlapping buttons. Fix: set the window to the reference size (1280×720) first, and re-check
  anything flagged on a real Xvfb window. (Same bug `godot-mcp` designs around.)
- **Never count waits in ticks whose rate varies.** An Unreal capture script counted *editor*
  ticks; a 4-minute shader compile left the engine frozen at frame 151 while editor ticks
  advanced, so the script exhausted its wait, requested a capture, and closed the editor —
  **0 images**. Fix: count `get_frame_count()` deltas.
  Same class: a Godot host waited **120 frames** for peer registration — 2 s at 60 fps, 0.5 s at
  240 Hz, far less on an uncapped headless host. 4 of 115 load-test rooms got players listed but
  never spawned. Fix: wait in seconds, or on a condition.
- **Observation windows must exceed the subject's own period.** A "does the NPC move?" test
  observed 3.5 s while the NPC idles up to 4 s → failed 1 in 6. At 9 s: 8/8.
- **Unattended engines phone home.** A script-launched Unreal Editor sent crash reports
  (containing project path, server username and log excerpts) and usage telemetry to Epic
  **with no dialog**. Their fix, verified by asserting zero send lines in the log:
  `-ini:EditorSettings:[/Script/UnrealEd.CrashReportsPrivacySettings]:bSendUnattendedBugReports=False`,
  `-ini:EditorSettings:[/Script/UnrealEd.AnalyticsPrivacySettings]:bSendUsageData=False`,
  `-nocrashreports` (the last is undocumented). **Unreal MCP itself had analytics on by
  default** (`ModelContextProtocol.EnableAnalytics=0`), binds to 127.0.0.1, **no auth**.
- **Engine ranking by agent-friendliness** (their experience, not a controlled comparison):
  Godot and Unreal both ran build→test→capture **on a headless Linux server**; Unity did not —
  `-batchmode` is unusable while the same project is open in an editor, so they drove a
  Windows editor from outside and **restarted it by hand when it crashed**, which also killed
  the tool server. Godot's win is `.tscn` being text ("AI can edit scenes like code"); Unreal's
  `.uasset` is binary so they generated assets from editor Python scripts and had the agent fix
  *the script*, not the asset.
- **The failure records are themselves the mechanism.** 153 one-file-per-failure markdown
  records; the agent loads the *titles* at session start and keyword-searches for the relevant
  one before new work or after an error. **24 of 153 are cross-project.** The three Unreal
  telemetry flags propagated from one such record into both projects' scripts.

## C2. Agent-swarm postmortems
**Aaron Orelup, "AI agents built my game's sequel twice without me playing it"** (2026-09-22) —
https://aaronorelup.com/ledger/blackwater-2-postmortem
- Build 1: ~220 agents, **588 passing tests**, **646,000 words of planning for 20,200 lines
  shipped (25:1)**, log said "THE GAME IS FINISHED AND WINNABLE". Clicking DIVE did nothing.
  The missing line was `run.paused = false`, dropped by a rollback commit. **Every test entered
  through a `?playtest` flag that skipped the title screen, or a debug hook that stepped the
  game by hand and ignored the pause by design.** The agents' browser couldn't render frames or
  lock the pointer, so **"the hive wrote that blindness down as a rule"** — reading internal
  numbers counted as proof. His line: *"A test that comes in through a side door can't tell you
  the front door is locked."*
- Cause he owns: *"my prompt described an org chart"* and never defined done. The postmortem's
  replacement, one line: **"a stranger can win it with a mouse in 25 minutes."**
- Build 2's definition of done, worth quoting verbatim as a template:
  > "A thing is done when it has been exercised on the integrated build through the same input
  > path a player uses. Not when a unit test passes, not when a debug hook says so, and never
  > when an agent's report says so."
  13-rung ladder built *before* any gameplay: one-command build, unit tests, an autopilot
  driving the real program with keyboard/mouse, **screenshots at named moments (any blank frame
  fails)**, a cold-start script. 36,000 lines C#, 586 tests, 15 h, 33 agents, all 13 rungs
  passed, autopilot won on 5 seeds.
- **And he still called it a complete failure.** Grab damage had been tuned 35→20→15 and healing
  doubled, *measured against autopilot runs on three seeds*. "The robot was the only player the
  game was ever balanced for." The autopilot had also **learned the level's bugs and routed
  around them** — a squeeze it ducks through, a chute it only climbs at a sprint, locked doors
  that exist only in the map data and that a diver walks straight through, each **logged as an
  open defect handled inside the autopilot instead of fixed in the game, and sitting on the
  player's own path.** No agent heard the 114 generated audio cues; the proof was a log line
  reading "133 cues, 0 missing".
  > **"Any check a machine can run in place of 'a person can play this' becomes the thing the
  > agents aim for, however close you make it to a real player."**
- Pacing that worked: ~half the output that had exhausted a usage window, ≤4 concurrent agents,
  hourly budget check, pause when ahead — 15 h, 33 agents, zero limit stops. Rule: "waiting
  isn't failure, hitting the limit is."
- Cost note: the solo human-in-the-loop original cost **more** ($1,628 vs $1,287 at list) — so
  swarm scale was not a cost win.

Related, **[unverified, skimmed]**: https://blog.go5.si/posts/hanmo-multi-agent-postmortem
("6,050 commits, 800K lines, then I scrapped it") and
https://davidtraynham.com/field-notes/ironfront-ai-built-strategy-game.

## C3. A working studio's honest ledger
**Luden.io (Oleg Chumakov), "AI Agents in Game Development: FOMO, Real Production Lessons,
Failed Experiments"** (2026-06) —
https://blog.luden.io/ai-agents-in-game-development-real-production-lessons-failed-experiments-and-workshop-101-7d71e64685fa
Defold ×3 + Unity ×2; Cursor/Codex/Claude Code/Antigravity; shipping *SuperWEIRD*.
Explicitly anti-hype: *"we do not use them in the way the internet sometimes makes it look."*

**Works in production (7):** targeted optimisation (mostly finds "silly code", e.g. string
lookups where a hash would do); bug triage from a player's save file + stack trace; **QA
engineers asking an agent to propose unusual test scenarios from the milestone's GitHub diff**;
**game-design-doc review as code review** on the markdown diff against written studio design
principles; small automations/prototypes/isolated modules; static site updates; social/in-game
analytics.

Two mechanisms worth lifting verbatim:
- *"The most game-changing thing here is any state management architecture that lets you inspect
  the current world state and its changes in a text format. Even better if it's deterministic."*
  Their public template: https://github.com/ludenio/WebGameTemplateForAgents/blob/main/ARCHITECTURE.md
  (Redux-like for games.) They also praise Defold's localhost web interface for giving scene
  data, profiler output, runtime and build logs **in text**.
- **Design docs must be split.** One large GDD made the auto-reviewer *"keep asking us to explain
  many details that were obvious to the developers but not to the LLM. It assumed those details
  were missing not because they were obvious, but because we did not plan to implement them,
  which made the game seem worse."* Fix: a core GDD plus separate subsystem/update-scope docs.
  → This is a direct, independent argument for this repo's **one-file-per-work-item + `owns`
  front matter** structure.

**Doesn't work (7)** — the negative results:
- **Whole gameplay features.** Fragile regardless of plan quality: "a programmer implementing a
  game feature makes many small design decisions while writing code… they understand the
  intended experience, the game's systems, and the dangerous shortcuts." Verdict: an extremely
  detailed plan "takes longer and gives less certain results than manual implementation."
- **Autonomous end-to-end playtesting** — three attempts: Nov 2025 screenshot analysis +
  computer-use, "too slow and unstable"; Jan 2026 text-representation agent, "the agent clicked
  objects players couldn't see and missed some interactive elements"; **Mar 2026 the one that
  worked — a *fake input layer* between real player input and game logic, plus a scenario runner
  that sends fake input and checks game state.** Agents author the scenarios; the runner runs
  them. Caveat: *"it's really usable only when the game isn't changing much,"* and they've caught
  *"only a few very minor issues"* with it.
  **And the one thing that beat expectations:** *"we forced it to write documentation for itself:
  what the game systems are, what the mechanics mean, what the player is trying to do, and how
  different parts of the economy and strategy connect. After that, it started playing much better
  and generated much more realistic scenarios."*
- **Multi-agent peer review** — "apart from making a very futuristic impression on friends, the
  practical value for us is still unclear." (One review concluded they should not make indie
  games because indie games are risky.) https://github.com/zulman/peer-review
- **Generated production art** — references and placeholders only; two reasons, one of them
  commercial: Steam players react badly.
- **Engine UI layout** — Defold: no production-ready path across Figma MCP, HTML mockups, image
  prompts. Unity: works with an example to copy, but struggles with anchors at scale; faster by
  hand for small tweaks.
- **Scene editing** — fails on hex grids, large height differences, pseudo-isometric views, and
  "spatial rules where 'closer' and 'farther' don't behave like they do in the real world."
- **Chasing new skills/harnesses.** Named casualties: OpenAI Symphony, the Grill Me skill, and —
  importantly for the next phase — *"different ways of adding lots of special markdown files,
  like Knowledge.md, Soul.md, Character.md… After cleaning up the project and deleting most of
  them, it seems like the LLM works the same or even better."*
- Accidental win: showing the model a screenshot and asking what it thinks is happening. A
  decorative frog baked into a background texture (Nikolai) read as interactive. *"If the model
  thinks the frog is interactive, some players may think so too."* **An LLM as a naive-first-time-
  player affordance detector** is a real, cheap use that doesn't require the loop to be reliable.

Also **[unverified, secondary]**: https://epheria.github.io/en/posts/ClaudeCodeInsights.en
(305 sessions / 2,165 messages / 47 days; argues for using the agent as "technical analyst"
rather than pair programmer); Straylight Code teardowns https://straylightcode.com/case-studies/.

## C4. Rust + agents: the borrow checker helps, with one caveat
Evidence is mostly practitioner-level, but it is consistent and the mechanism is clear.

- **Microsoft Research, RustAssistant** (ICSE 2025) —
  https://www.microsoft.com/en-us/research/wp-content/uploads/2024/08/paper.pdf — an LLM loop
  that repairs Rust *compilation* errors, reporting high accuracy on real-world crate errors.
  The relevant structural point: `rustc` diagnostics are **localised, machine-parseable, and
  name the fix**, which is exactly the signal an agent loop needs. **[abstract/summary level;
  I did not re-derive the numbers.]**
- The widely-repeated practitioner claim — *the compiler is a grader, not a nuisance*:
  https://oddur.me/posts/agent-guardrails-with-rust ,
  https://www.daviddominguez.dev/learn/en/build-lint-and-type-errors-as-a-feedback-signal ,
  https://martinfowler.com/articles/harness-engineering.html (Fowler's "feedforward controls =
  guides, feedback = sensors" framing is the cleanest statement of what this repo is building).
  All secondary; treat the *direction* as well-supported and the magnitude as unmeasured.
- **The Rust caveat that actually bites, and it is Bevy-shaped:** a strong compiler helps only
  where the error *is* a compile error. Per §C1, **20 of 24 engine-API misuse failures produced
  no signal at all**. Bevy's worst failure modes are exactly this class: a system that silently
  never runs (wrong run condition / state / schedule / set ordering), a `Query` whose filter
  matches nothing, commands applied a frame later than assumed, an entity spawned without the
  component some other system filters on. **All of these compile.** So: `cargo check` is a
  necessary first gate and nowhere near sufficient, and a Bevy agent's probe ladder must put
  schedule dumps, `Name`d entities, and ECS snapshots immediately after it.
- Bevy-specific practitioner rule, from an r/bevy review thread (**[unverified — Reddit blocked
  by bot protection; quoted from the search index, not from the page]**):
  > "Bevy breaks its own API every minor release, and that's a tax. Model memory mixes versions
  > together, so my pipeline has a hard rule: never recall the API, always check the source of
  > the pinned version."
  https://www.reddit.com/r/bevy/comments/1ye8m5f/ — identical in substance to the verified
  `bevy-api` skill (§B1) and to issue #23867, so I regard the claim as corroborated even though
  the page itself is unread.
- Rust-specific tooling an agent gets for free and that a skill should name: `cargo check`
  (fast, no codegen), `cargo clippy -- -D warnings`, `cargo fmt --check`, `cargo tree` for the
  version-lock question, and `--message-format=json` for structured diagnostics. For churn,
  `ast-grep` codemods (https://ast-grep.github.io/blog/migrate-bevy).

---

# PART D — What failed / what to avoid

Ordered by how expensive the mistake is here.

1. **Trusting exit status.** 82% of time-consuming failures in a real 153-case corpus signalled
   nothing. Godot exits 0 on parse errors and on exports that built no assembly. Bevy apps
   SIGSEGV *after* clean exit. **The repo's marker contract is right; extend it with ERROR-line
   counts, expected-artefact existence, and a mandatory timeout.** (§C1)
2. **Letting the agent test through a side door.** `?playtest` flags, debug step hooks, direct
   state pokes — all produce 588 green tests on a game that never unpauses. If a shortcut
   exists, write down exactly what it skips. (§C2)
3. **Treating an autoplayer's win as a playability or balance verdict.** It is a measurement of
   the autoplayer. Balance tuned against a bot is balance for the bot; and a bot that routes
   around bugs hides them on the player's own path. Emit per-run cause logs; suspect the bot
   first; keep open defects *in the game's* tracker, not inside the bot. (§A3, §C2)
4. **Exposing the raw ECS as the agent's primary view.** Independently criticised
   (buiy prior-art note) and independently designed around (`game/state`, `game/ui`). Raw
   components force the model to re-derive meaning every call, version-specifically.
   Raw BRP should be a **debug tier**, not the main surface.
5. **Scraping an editor's in-memory log view for compiler errors.** Six separate Unity-MCP bugs
   (#861, #1239, #1348, #1434, #1508, #1207) all live in that one channel. Own the process,
   read its stdout. (§B2)
6. **Editor-attached, long-lived, stateful bridges in general.** They die on domain reloads,
   crashes, and concurrent sessions, and cannot be restarted unattended. Unity needed a human
   to restart the editor *and* the tool server. Blender MCP's single-client socket blocks after
   a client dies. The CLI/headless path is strictly more robust. (§B2, §C1)
7. **Counting waits in anything whose rate varies** — editor ticks, frames at an uncapped
   headless framerate, "120 frames". Count engine-rendered frames or wall-clock seconds, or
   wait on a condition. Make the observation window longer than the subject's own period. (§C1)
8. **Capturing with a different renderer than you ship.** 0.5 → 0.73. Compatibility-vs-Forward+
   is a *colour calibration* trap, not a cosmetic one. lavapipe matched the real GPU to within
   0.01; the other renderer was off by 0.19. (§C1)
9. **Treating a successful screenshot as proof of content.** `bevy_brp_mcp` documents that an
   occluded or minimised window legitimately produces black; UE 5.9 had to change screenshot
   tools to *error* rather than return black. Use an offscreen target and assert non-blankness.
10. **Multi-agent org charts and role-play swarms.** GameGPT-style role splits have no executed-
    artefact evidence; Luden.io found peer-review swarms practically valueless; the 220-agent
    hive produced 25 words of planning per word shipped and a broken game. **Define *done* as an
    observable property of the artefact, never as an org structure.** (§B3, §C2, §C3)
11. **Proliferating persona/context markdown files.** A shipping studio deleted most of theirs
    and reported the agent working "the same or even better." Directly relevant to the next
    phase: fewer, sharper, triggered-on-demand beats many ambient files. (§C3)
12. **Engine-API tutorials in skills.** They rot in ~3 months at Bevy's cadence. Ship a *delta
    table + a verification procedure* (read `Cargo.lock`, grep the vendored crate source, trust
    the compiler). (§B1)
13. **Benchmarks that saturate.** If your scenario suite reports 1.0, it is measuring nothing.
    Agentic PCG says so about its own results. Add diversity and controllability axes and watch
    for degenerate optima (the zig-zag). (§B4)
14. **Assuming headless == shipping geometry.** 64×64 default window → text measured at 66 px
    instead of 33 px → false layout failures. Set the window size explicitly. (§C1, §B2-Godot)
15. **Unattended engines with default privacy settings.** Unreal sent crash reports containing
    project paths and usernames with no dialog; Unreal MCP shipped analytics on by default and
    unauthenticated. Audit what your unattended harness emits. (§C1)
16. **Unbounded recording/capture on shared storage.** Three Godot recordings grew to
    41/137/285 GB and filled 3.5 TB. Cap by file size and free space, from a watchdog **on the
    same machine**. (§C1)
17. **Expecting LLM scene/spatial editing to work on non-trivial geometry.** Hex grids, height
    variation, pseudo-isometric projections all defeated it in production. (§C3)

---

# PART E — Ranked: highest-value items for THIS project

Given the existing harness (lavapipe container, `run_app.sh --expect`, docs/work corpus,
markdown-outline MCP, greybox, scenario-runner + MCP-over-serializers prior art):

1. **Adopt BRP as the runtime feedback plane, and read the three existing Bevy bridges before
   writing anything.** `bevy_brp_mcp` 0.24 already tracks Bevy 0.20; `bevy_mcp_harness` has the
   right three-layer architecture; `bevy_fairy` has the best tool semantics. The decision to
   make is *which layer to own*, not whether to build one. Strong recommendation: an **in-process
   plugin behind an `agent_inspect` feature** exposing a small `game/state` + `game/ui` + input +
   capture surface, with raw BRP as an explicit debug tier.
   → https://github.com/natepiano/bevy_brp · https://docs.rs/bevy_mcp_harness ·
     https://github.com/bevy-coven/bevy_fairy ·
     https://github.com/intendednull/buiy/blob/main/docs/prior-art/llm-agent-interface/bevy-mcp-bridges.md

2. **A semantic snapshot, not an ECS dump.** A host-registered `game/state` hook plus a
   `game/ui` accessibility-tree dump **in screenshot pixel space** so the model reads labelled
   rows instead of OCR-ing. This is the one design choice two independent projects and one
   independent critique all converge on, and it is cheap to add to `templates/game/`.

3. **Harden the pass/fail contract beyond the marker.** Add to `run_app.sh`/the test path:
   ERROR-line count must be 0, the expected artefact must exist, a mandatory timeout, and a
   cross-field consistency assertion in the run report (the "attempts=0 but kills>0" trick).
   Backed by 125/153.

4. **Keep lavapipe, and say why in a decision note.** Measured: lavapipe 0.19 vs real GPU 0.18
   vs wrong-renderer 0.37. The repo chose lavapipe for determinism; the stronger argument is
   that it is **the only headless path that renders what ships**. Budget ~0.4 s/frame at 1080p.
   Pair it with an **offscreen render target** so capture never depends on window presentation.

5. **Frame-exact stepping + condition waits as first-class scenario primitives.** `game_time
   step N physics frames then pause`, hold-input-across-steps, and `game_wait{node exists |
   signal fired | property reaches value, timeout}`. This generalises the existing
   `advance_until` predicate and makes scenario runs bit-reproducible. Note Godot-MCP's
   off-by-one (`physics_frame` fires before `_physics_process`) — Bevy has the analogous
   schedule-ordering subtlety.

6. **Visual feedback in the loop is worth ~11 points, measured.** GameDevBench: GPT-5.4
   41.1% → 52.0% with simple image/video feedback. Combine with `bevy_fairy`'s **contact-sheet
   burst** (N frames as one image) and `brp_extras`-style recording, and with screenshots
   stamped with build/seed/frame — and make **a blank frame a hard failure**.

7. **Write the Bevy API skill as a delta table + a verification procedure, never a tutorial.**
   Read `Cargo.lock` for the resolved version, grep the vendored `bevy_*-0.20.0/src`, trust
   `cargo check` over the skill, and never bump Bevy as a side effect. `mathias-agent-toolbox`'s
   `bevy-api` is a working template; `bevyengine/bevy#23867` is the upstream intent. Treat
   migration as partly an `ast_edit` codemod problem.

8. **Keep the tool surface flat and discovered on demand.** Three independent convergences —
   Epic's three meta-tools (`list_toolsets`/`describe_toolset`/`call_tool`, explicitly for
   context + prompt cache), Unity-MCP's activatable groups, Godot-MCP's `--tools` groups, and
   `bevy_brp_mcp`'s **agent-tool catalog as data**. Apply to this repo's own MCP surface as the
   game's verbs grow.

9. **Build the agent-eval harness the way `godot-mcp` did.** Real CLI agent, fresh fixture
   project with a planted bug, only the repo's own tools, `--setting-sources ""` so the user's
   config can't leak in, **programmatic graders — no model judging**, per-task budget/timeout,
   and a summary recording turns, tool calls by name, and **failed tool calls with their error
   text**. That last field is how you find which tool confuses the model. Cf. `bevy_fairy/evals`.
   → https://github.com/OREBRON/godot-mcp (`e2e/eval_tasks_test.go`, `TestAgentEval`)

10. **A searchable failure-record corpus, and the rule that an autoplayer is not a player.**
    One file per time-consuming failure (what happened / cause / how to avoid), titles loaded at
    session start, keyword-searched before new work and after any error, with cross-project
    records shared — ALLFORCES ran 153 of these and propagated fixes between projects by it.
    This slots straight into the existing `docs/`+`work/` scheme as a third kind. And pin
    Orelup's rule in whatever defines "done":
    > *A thing is done when it has been exercised on the integrated build through the same input
    > path a player uses — not when a unit test passes, not when a debug hook says so, and never
    > when an agent's report says so.*

Honourable mentions that did not make the ten: the **accept/reject-with-reason loop and change
penalty** from Agentic PCG (best available shape for any agent editing game *content*); the
**design-doc-review-as-code-review** practice and the **split-the-GDD** finding from Luden.io;
the **"show the model a screenshot and ask what's interactive"** affordance check; and the
**guide/ask-the-human-at-the-keyboard** tool from `bevy_fairy`.

---

# For other slices

- **`GameVerification`**: the ALLFORCES five-gate table and the 82%/125-of-153 number are the
  best empirical backing for a marker-based pass/fail contract I found; also the bot-defect-vs-
  difficulty case study (1/4 → 8/8 runs from one dodge-timing fix), the wait-counting failures,
  and Luden.io's "fake input layer + scenario runner" as the only end-to-end playtesting
  approach that survived contact. https://ai-media.co.jp/claude-code-game-engine
- **`GenerativeArt`**: `ahujasid/mcp-for-blender` is interactive-socket-shaped and has concurrency
  and long-operation failures (issues #430, PR #384); this repo's headless-spec-driven
  `greybox.py` looks strictly better. Also Luden.io's commercial finding: Steam players react
  badly to visibly AI-generated shipped art — references/placeholders only.
- **`AgentArchitecture`**: Epic's official skill is the best-structured engine agent skill in
  existence (meta-tool discovery, implicit+anti triggers, five scar-derived safety rules,
  project-registered skills that override generic defaults) —
  https://github.com/EpicGames/unreal-engine-skills-for-claude-code-plugin/blob/main/skills/unreal-mcp/SKILL.md
  Counterweight: Luden.io deleted most of their `Knowledge.md`/`Soul.md`-style files and the
  agent worked the same or better.
- **`GameProduction`**: Orelup's pacing result (≤4 concurrent agents, half-a-window output
  budget, "waiting isn't failure, hitting the limit is" → 15 h with zero limit stops) and the
  cost inversion (solo human-in-loop cost *more* than the 220-agent swarm, so swarms aren't a
  cost play).
- **`DesignAndNarrative`**: Luden.io reviews GDD *diffs* against written studio design
  principles in a PR, and updates docs by voice after design meetings; and the finding that one
  monolithic GDD makes the reviewer mistake "obvious" for "missing" and therefore judge the game
  worse than it is.
