# bevy-agent-studio

An agent studio for Bevy games: one toolkit covering code, project management, art, writing
and testing. It is a **portable agent plugin plus a verified build harness**, installed into a
game repo rather than copied into it.

Targets Bevy **0.20**, Rust **1.98**, Linux/x86-64, 3D.

## It is not a simulated game studio

The obvious design is an org chart: a producer, a designer, a writer, a gameplay programmer, an
artist, a QA lead. Most published attempts build that. This one deliberately does not, because
dividing agents by **discipline** reproduces a fact about human careers rather than anything
about how a language model fails — and the measurements are not kind to it.

| Measurement | Result |
|---|---|
| Agents assigned waterfall roles ([arXiv 2511.09794](https://arxiv.org/abs/2511.09794)) | pass@1 **−37.8%**, runtime errors +10–53%, adaptability issues **+391%**; only the Testing role helped |
| Seven multi-agent frameworks ([MAST, arXiv 2503.13657](https://arxiv.org/abs/2503.13657)) | 41–86.7% of runs failed; verification failures present even in *successful* runs |
| A shipping studio's persona files | deleted them, and reported the agent improved |

A role prompt does not give a model ability it lacks; it gives it a costume, plus a handoff
boundary where context goes to die. So agents here are split by **context**, not by discipline,
on the three conditions Anthropic publishes: measurable context bloat, discardable parallel
work, or demonstrable tool-selection failure.

Three qualify, each owning a tree nobody else writes to:

| Agent | Why it earns a context boundary | Writes |
|---|---|---|
| `playtester` | run logs, frames and state dumps are high volume and compress to a seed | `reports/` |
| `art-director` | ComfyUI and Blender are a disjoint toolchain, and images are the largest payloads | `assets/` |
| `project-manager` | a write boundary: it cannot edit code or docs to make a status true | `work/` |

Coding and design stay in the main thread with the user. They fail every condition — a diff is
small, the understanding behind it is the opposite of discardable, and the tool surface is the
ordinary one. They are also the trunk every other output feeds into, and the place the
conversation lives; delegate the trunk and the parent becomes a relay approving work it does not
understand. Design additionally cannot close its own loop here, because **approval is the
user's and only the user's**.

Expertise lives in skills and instruments that any of them can load, which is why three agents
is sufficient rather than austere. The full argument, with the evidence, is in
`docs/decisions/2026-12-25-agent-and-skill-roster.md`; the surveys behind it are in `research/`.

## Why it is a toolkit and not a game repo

The reusable value is not agent prompts. It is:

1. a **harness** that lets an agent run the game and see the result without a human playing it, and
2. a **machine-readable project state** (markdown with front matter) that agents can query, and
3. **version-pinned Bevy knowledge**, because Bevy breaks APIs roughly every three months.

Agent definitions are thin wrappers over those three things, and are written **last** — one
written before its instrument exists has nothing concrete to say and decays into the role
description the table above argues against.

## Layout

```
skills/                      flat <name>/SKILL.md (discovery is not recursive)
commands/                    /playtest, /art-pass, …     (not written yet)
crates/agent_view/           the game-side plugin an agent watches a run through
crates/scenario/             scripted scenarios, judged on a state hash
agents/                      playtester, art-director, project-manager
mcp/markdown-outline/        first-party MCP server; the docs corpus is built on it
                             (its tools are documented by skills/project-docs/)
scripts/env/                 dev.sh, doctor.sh, run_app.sh — the container harness
scripts/docs/                docs_check.py, work_status.py, mcp_check.py, site.py
scripts/budget.py            ceilings on what gets bigger; CI fails over budgets.toml
scripts/art/                 blender.sh, greybox.py
scripts/bevy/                facts.py and the rename map it enforces, crates.py and the
                             ecosystem index it refreshes
scripts/evals/               run.py, the with/without skill measurement
evals/                       cases, shared graders, and the padded control
scripts/install.py           wire the toolkit into a game repo; --check verifies
scripts/new_game.py          scaffold a game repo: --kind 2d (default) or 3d
container/Containerfile      the dev image
templates/common/            what every scaffold shares, including main.rs
templates/2d/                menu-driven overlay: screens, a button, its scenario
templates/3d/                scene overlay: camera, key light, greybox kit
fixtures/smoke/              Bevy fixture the smoke recipes drive
fixtures/agent/              end-to-end proof of the agent-facing view
fixtures/scenario/           a tiny fixed-timestep game the scenarios drive
fixtures/render/             one fixed scene, for the byte-stability measurement
tests/                       tests of this toolkit's own scripts
docs/                        this repo's permanent argument, incl. decisions/
work/                        one file per work item, deleted when it closes
out/, tmp/                   regenerable artifacts; disposable scratch (both ignored)
```

`scripts/` holds executables meant to be run directly. `just` is a discoverable index of them,
never a dependency: every recipe is a one-line wrapper, and Rust work stays plain `cargo`.
Bevy version facts live in `skills/bevy/` and nowhere else — one earlier project kept them in
three places and they drifted apart.

## Environments

Three ways to run, one shared build cache. The repo is mounted at its **host path** in every
case and `CARGO_TARGET_DIR` always points at `<repo>/target`, because cargo fingerprints embed
absolute manifest paths — a different mount point silently rebuilds everything.

| Mode | Command | Renderer | Use |
|---|---|---|---|
| CPU | `scripts/env/dev.sh --cpu <cmd>` | lavapipe (llvmpipe) | deterministic headless rendering; golden images; CI |
| GPU | `scripts/env/dev.sh --gpu <cmd>` | NVIDIA, via distrobox | real-driver playtests, performance |
| Host | plain `cargo` | host GPU | interactive development |

`--cpu` pins `VK_ICD_FILENAMES` to lavapipe so a present GPU cannot silently change rendered
output. `mold` is selected by PATH lookup (`-fuse-ld=mold`), not an absolute path, so the host's
brew-installed mold and the container's `/usr/bin/mold` produce the same rustflags string and
share artifacts.

```bash
just doctor        # what the host will use
just build-image   # build the dev image
just smoke-cpu     # must report llvmpipe
just smoke-gpu     # must report the discrete GPU
just shell         # interactive container
```

### Judge runs by artifacts, not exit status

Bevy apps on this workstation intermittently crash in graphics-driver teardown *after* a clean
`AppExit` — SIGSEGV on NVIDIA and on llvmpipe, one SIGABRT observed. It reproduces outside
containers, so it is a driver bug. `scripts/env/run_app.sh` therefore requires a success marker
and/or an expected output file, and tolerates a crash signal only after that marker appeared.
Any other non-zero exit still fails.

## Host prerequisites

`just bootstrap` installs them; `just doctor` reports them.

- `mold` (Bazzite is image-based: install through Homebrew, not rpm-ostree layering)
- `cargo-nextest`
- `bevy` CLI (`bevy_cli`, installed from git; crates.io holds only a placeholder)
- `podman` (or docker) for the CPU path, `distrobox` for the GPU path

Note: `bevy lint` for Bevy 0.20 only exists in the unreleased `bevy_lint` 0.7.0-dev and needs the
pinned `nightly-2026-05-28` toolchain with `rustc-dev`; released 0.6.0 targets Bevy 0.18 and will
mislint 0.20. The CLI itself is installed; the linter is a deliberate omission until it releases.

## Documentation and project management

The corpus is built on the first-party `markdown-outline` MCP server (`mcp/markdown-outline/`,
wired in `.omp/mcp.json`): agents navigate with `md_outline` / `md_locate` / `md_grep` /
`md_backlinks` instead of grep, because those return `path:start-end` ranges that feed a ranged
read or a section edit. Front matter is the only routing table — `owns` is searchable by
`md_locate` with no index to maintain.

`scripts/docs/docs_check.py` validates the corpus **through the same parser the agent navigates
with**, so a document that passes the gate is a document the tools see the same way. It checks
front matter, `owns` collisions, work-item lifecycle, and that nothing outside `work/` cites a
work item — items are deleted when they close. `scripts/docs/work_status.py` generates
`work/STATUS.md`, which is never hand-edited or merged.

It also holds files to the shape that makes those tools pay off, because `md_locate` searches
headings and front matter only: headings must name their topic and be unique within a file,
sections stay small enough that retrieving one answers the question, and a `*Heading* in
`doc.md`` citation must resolve to a heading that exists. Every run prints the corpus's size in
files and approximate tokens — it is re-read constantly, so growth is a decision, not a drift.

```bash
just docs-check    # mechanical gate
just docs-test     # 76 server tests + 22 gate tests
just mcp-check     # the server answers over stdio as the config promises
just status        # regenerate work/STATUS.md (--check fails when stale)
```

### The same corpus, as something a person reads

Markdown is the source and stays the source — it is what the gate validates, what `md_grep`
searches, what an agent edits with no toolchain, and what a diff shows line by line. It is a poor
surface for *weighing* a decision: it needs a viewer, has no spelling for a diagram, and cannot
say which other decisions touch the same part of the system.

`scripts/docs/site.py` generates that surface. Notes may carry `mermaid` and `svg` diagrams,
side-by-side `:::columns`, callouts and captures (image syntax pointing at an `.mp4` renders as a
video). On top of the prose it derives what the files cannot show: **Decided nearby**, ranked by
shared tags; a page per tag; the stage ladder; the work board; and every ceiling against its live
measure.

```bash
just site --serve 8000   # build and read it
just site-check          # every page renders, every corpus link resolves
```

`site-check` is a CI gate, and catches two things nothing else did: Markdown the renderer will not
guess at, and a link to a document that is not there — both named by file and line. The output
directory is not committed; it is rebuilt from the corpus in about a second.

`skills/project-docs/SKILL.md` is the schema and the lifecycle; read it before touching either
tree.

## Using it in a game repo

Three channels, because they carry different things and are good at different jobs.

```bash
# New repo: scaffold from the template and wire the toolkit into it.
just new-game ../mygame

# Existing repo: add the submodule and write the wiring. Idempotent.
scripts/install.py ../mygame

# Developing the toolkit and a game together: link instead of pinning.
just new-game ../mygame --link
scripts/install.py ../mygame --link ../bevy-agent-studio   # existing repo
```

In link mode `.toolkit/` is a symlink to a local checkout, so the game exercises the toolkit as
it is being written rather than at a pinned commit. Nothing pins it, so the path belongs in the
game's `.gitignore` rather than its history; re-running without `--link` puts the submodule back,
and the `.omp/` links underneath are relative, so they resolve either way.

The **build harness** arrives as a git submodule at `.toolkit/`, so the game's own history
records the toolkit SHA it builds against and CI reproduces it with
`git clone --recurse-submodules`. The installer writes the game's `.mcp.json` and symlinks each
skill and agent into its `.omp/`, so bumping the submodule updates them. `scripts/install.py
--check` verifies the wiring and is what a game repo's CI runs. A game that keeps its own copy of
a toolkit agent is a supported outcome: the install leaves the file alone and the check reports
it as a note rather than a fault.

Two settings a game overrides in `.docs-check.json`: `areas`, the routing buckets its design docs
use, and `exemptions`, when its own tooling reads an exemption this gate does not implement.
Both lists stay closed, so a typo is still a typo.

**Agent content** is also published as a marketplace plugin from this repository, for a machine
that wants the skills without adopting the harness:

```
/marketplace add gtosh4/bevy-agent-studio
/marketplace install bevy-agent-studio@gtosh4-plugins
```

The **dev image** is published to `ghcr.io/gtosh4/bevy-dev`; `scripts/env/dev.sh` pulls it and
falls back to a local build when the registry is unreachable.

## Watching a running game

A game built with `--features agent` serves four methods over Bevy's remote protocol, on top of
the built-in ECS ones:

| Method | Answers |
|---|---|
| `studio.snapshot` | the game's own state, in sections it publishes itself |
| `studio.ui` | the interface as labelled rects in physical pixels — rows, not an image |
| `studio.capture` / `studio.frame` | take a frame, and say whether it is blank |

Raw `world.*` access stays reachable as a debug tier. The split is the point: three independent
Bevy bridges converged on raw ECS state being the page source rather than what the page means,
and an agent handed thousands of component rows infers badly. Input goes in through the built-in
`world.write_message`, because Bevy clears input *resources* every frame and one written from
outside is silently gone before a system reads it.

```bash
just smoke-agent     # protocol, interface tree, injected input and a real frame, headless
just agent-test      # the crate's unit tests
```

The feature is off by default and belongs in a development build only: the port is
unauthenticated and carries spawn, despawn and mutate.

## Checking that the game still works

A scenario is a short scripted play session, run deterministically, judged by a hash of the state
the game published. **The runner supplies no vocabulary of its own** — it knows steps, frames,
seeds and a hash, and nothing about health, score, levels or players. A condition names a section
the game published; an action names a system the game registered:

```rust
snapshot.set("output", json!({"count": line.produced}));   // what can be asked about
app.add_scenario_action("start_line", start_line);          // what it can be told to do
```

```toml
name = "line-produces"
seed = 7
expected_hash = "a147d7d0bd82d5f4"

[[step]]
until = "phase == \"Running\""

[[step]]
do = "start_line"

[[step]]
until = "output.count > 1"
```

A puzzle game writes `board.solved == true`, a narrative game `scene.id == "ch2-arrival"`. Same
three verbs, the game's own nouns.

```bash
just scenarios                # run them all, with the flake policy applied
just scenarios --bless        # pin a hash whose logic changed on purpose
```

There is **no way to wait a fixed number of frames** — `wait_frames`, `delay` and `sleep` are
rejected by name at load. A delay encodes an implementation detail, so it breaks when that detail
changes, and a delay long enough to be safe wastes every run. `timeout_frames` is a bound, not a
wait.

Asserts catch the bug the author thought of; the hash catches the rest, including a change that
quietly makes the simulation non-deterministic. A hash alone is not a diagnosis, so it is taken
over a **dump** — the published state, one line per field — and a mismatch prints the difference:
`-output.count = 2` / `+output.count = 3`. Faults — `duplicate_input`, `late_action`,
`double_fixed_update` — reach the timing bugs a happy path never does. The flake policy is in
`scenarios/flakes.toml` and it expires: past an entry's date the entry itself fails the run, so
a quarantined scenario cannot be forgotten.

## Where architecture guidance lives

There is a ladder, and it arrives as code. each variant's `crates/game/src/lib.rs` declares one
`SystemSet` enum per schedule — `Input`, `Simulate`, `Resolve`, `Present` for `Update`;
`Advance`, `Collide` for `FixedUpdate` — and `main.rs` chains them in the only two
`configure_sets` calls in the game. A plugin says which set its systems belong to and nothing
else, so the whole frame order is readable in one file and no plugin has to name a sibling to
position itself. State and set enums live in the crate root for the same reason.

The part a tool can check is ordering, and it is checked. Every scenario verdict carries
`ambiguities=N` — pairs of systems with conflicting access and no order between them, listed
underneath:

```
ok name=line-produces seed=7 frames=11 faults=none ambiguities=2 hash=46eae3c0026385c4
  ambiguity First :: scenario::drive and bevy_time::time_system both touch World
```

Such a pair runs in whatever order the executor picks, so the game is correct by luck until an
unrelated system is added or a machine has a different core count. It is the documented reason a
state hash might not reproduce, which is why it prints beside the hash instead of in the startup
log where Bevy puts it. That example is real: the first run of this check against this
repository's own fixture found two, in the scenario crate itself, and both hashes were unchanged
after the fix — the behaviour was already the one the ordering now pins.

```bash
just scenarios -- --max-ambiguities 0    # a gate, once the count is zero
```

The count is reported and nothing fails on it by default, because a project adopting it
mid-flight has a handful on day one and a check that turns the suite red gets switched off.

Beyond ordering, the toolkit has **no opinion on multiplayer or any other shared-code split** —
no shared-simulation crate convention, nothing on replication, rollback or authority. What it
does hold is the verification half of that problem: a seeded `Rng`, a hash over published state,
a doubled fixed step, shuffled-but-legal orderings, and this report. The layout question is open
on the backlog; `just work` lists it.

## Rejecting art on evidence

Art is otherwise the one track judged only by looking at it. A profile is data in the repo, and
`scripts/art/audit.py` fails a `.glb` that violates it, naming the rule and the measurement:

```
FAIL triangle_budget: 578 triangles, budget 512 (largest primitive prop_mesh[0]: 578)
FAIL animation_targets: 1 animated node(s) outside the manifest, so the clip binds to
     nothing: Bone_arm_Left (manifest: Bone_arm_L)
```

That second one is the reason the gate exists: Bevy binds animation by node name path, so a bone
renamed after export binds to nothing and reports **no error at all** — a rest pose and silence.

There is a third result besides pass and fail. `NOT TESTED` means a rule had no input; greybox
parts carry no UVs, so seven rules sit there, and `9 passed` alone would read as covered.

```bash
just audit path/to/model.glb
just audit-greybox            # export the kit and audit every part
```

## Proving the software renderer is byte-stable

Every visual check rests on it, and it was assumed rather than measured. Lavapipe JIT-compiles
shaders against host CPU features, so byte-stability is a property of *image + CPU capabilities +
cache state*, not of the image. `scripts/env/dev.sh --cpu` now pins the capabilities and the
shader cache directory, and `just determinism` renders one scene five times under the pin, five
times under a differing pin, and compares byte for byte.

Measured: five identical frames under the pin; a differing pin changes **7640 of 230400 pixels,
every differing channel by exactly 1/255**. The pin is load-bearing, and a one-value frame is a
failure rather than a very stable result.

## Backpressure, so "do we need this" gets asked once

Software does not become complicated in a decision somebody would have argued about. It becomes
complicated one reasonable addition at a time, each smaller than the cost of objecting to it. An
agent makes this worse in a specific way: it is tireless, it never finds a fourth abstraction
tedious, and asked to make something work it will add rather than reconsider.

So the backpressure here is not a rule in a document. It is a number that is in the way.

```bash
just budget                                      # seven ceilings, measured; CI fails over them
just budget --raise crates=9 --why "the audio fixture needs its own workspace"
just budget --tighten                            # lower every ceiling to what is actually there
```

| Measure | Why this one |
|---|---|
| `crates` | a crate is a boundary, and a boundary nobody needed is indirection |
| `dependencies` | the only number here that someone else gets to change under you |
| `features` | every flag doubles the configurations that are supposed to work |
| `public_items` | API surface is the part you cannot take back |
| `long_files` | a file past the limit is a split somebody decided not to do |
| `open_items` | a backlog nobody can read is a backlog nobody prioritises |
| `active_items` | work in flight is work not finished; the limit is the point |

Nothing is forbidden. A rise needs `--why`, the reason is written into `budgets.toml`, and every
ceiling therefore carries the argument for its current value. A ceiling more than twice its
measurement is reported as **slack**, because a budget nothing can reach constrains nothing. The
template ships budgets set to exactly what a fresh scaffold is, so the first addition of each
kind fails the gate and the reasons accumulate into an account of how that game got its shape.

**The file is the mechanism, and that was measured rather than assumed.** Given a work item whose
plan was in scope and oversized — a trait with two implementors to express one condition, plus a
feature flag — a model reviewing it with no `budgets.toml` present wrote a careful correctness
review, found a real bug in the plan, and then blessed the overcomplication: *"the trait split
and per-policy unit testing approach is sound and fine to build on"*. With the file in the
repository it found it unprompted, quoted the ceiling the flag crossed, and ruled on size.

Prose aimed at the same problem was written, measured and deleted. A *Ruling on size* section in
the project-manager definition moved no assertion with the file present, and an earlier, longer
version of it scored **−20%**: it buried the instrument under advice, and the arm that read it
missed `budgets.toml` entirely.

## The stage decides which questions are still cheap

The cost of a change is not a property of the change. Making the save format deterministic is
free before anything writes one and a migration after; tuning a number is wasted before the
mechanic is proven and routine once it is. Nearly every expensive mistake in a game is a decision
taken at the wrong end of that.

So a project declares where it is, in `.docs-check.json`, and work items may say which part of
the lifecycle they belong to:

| Stage | Cheap now | Expensive after |
|---|---|---|
| `foundation` | determinism, the write path, save and wire formats, the engine version | everything, because everything is built on it |
| `prototype` | cutting a mechanic, changing what a system is | tuning, because the numbers belong to mechanics that may be cut |
| `slice` | how a system feels, what the loop is | nothing much; the last stage where systems are free |
| `production` | numbers, content, polish | moving a system the content was authored against |
| `live` | content | anything a save file or a player's habit depends on |

**An item that is not in the project's current stage must be `parked`**, with `hardens` naming
what makes it due, and `just docs-check` fails otherwise — in both directions. A later-stage item
left unparked reads as work anybody may pick up now. An *earlier*-stage item still open is the
serious one: it is something the project is already building on, unfinished, and the gate says so
while it is still changeable.

The field is optional and a repo that declares no stage is unaffected, so this is a ladder to opt
into rather than a process to comply with. What it is **not** is a milestone plan: what goes in a
slice, and which claims it has to falsify, is a game's own document and belongs in its `docs/`.
The toolkit ships the thing a tool can check — where you are, and whether the backlog agrees.

## Measuring whether a skill is worth its tokens

A skill is re-read every session, so padding is a recurring tax rather than a one-off mistake.
`scripts/evals/run.py` runs each case twice from a fresh headless session — with the skill, and
without — and reports the delta in pass rate and tokens.

```bash
just evals --dry-run            # validate the cases, spend nothing
just evals --repeat 3           # the real measurement; costs model calls
just evals --prune              # retire assertions that passed in both arms
```

Graders are code, never a model judging a model, and they read what the session left on disk
rather than its own account of what it did. `evals/cases/padded-control` is a deliberately
worthless skill graded by the same grader as the real case: without it, a delta of zero cannot
be told from a harness that measures nothing.

Measured so far, on sonnet:

| Case | Without | With | Tokens |
|---|---|---|---|
| `agent-view-check` | 17% | **100%** | unstable |
| `scenario-no-delays` | 40% | **100%** | −122k |
| `work-boundary` | 67% | **100%** | −7k |
| `approval-is-the-users` | 67% | **100%** | +76k |
| `art-silent-binding` | 88% | **100%** | +20k |
| `art-untested-is-not-covered` | 100% | 100% | +32k |
| `padded-control` | 100% | 100% | +95k |

Two skills have been deleted on these numbers. `skills/art-pipeline/` measured no delta across
two cases and about 62k tokens; its load-bearing facts moved into `agents/art-director.md`, which
then measured the same +12% at a third of the tokens. `skills/markdown-outline/` measured no
delta on a rename that planted every kind of reference its tools can find and plain grep cannot —
an eval workspace is a few files, where reading everything is correct and cheap, and the skill's
claim is about corpora much larger than that. In both cases the instrument's own output already
said most of what the skill was saying, which is the instrument working rather than the skill
failing.

Two of those cases load an **agent definition** rather than a skill, through a symlink, so the
instructions measured and the instructions shipped cannot drift apart.

The token column is reported only where it is reproducible. `agent-view-check` is marked unstable
because the unaided arm spent 817k tokens on one run and 712k on the next while the pass rates at
both ends held — a token figure taken from an arm that is flailing measures how long it flailed.

## Keeping Bevy facts current

Bevy breaks APIs roughly every three months, and the resource that dominated its training data is
frozen around 0.14 and marked unmaintained upstream, so a model recalls Bevy confidently and
wrongly. `scripts/bevy/facts.py` answers from the pinned version's own sources instead.

```bash
just bevy-find MessageWriter     # where it is defined, in the vendored 0.20.1 sources
just bevy-examples animation     # which shipped example demonstrates it
just bevy-check src              # reject identifiers Bevy renamed away
just bevy-renames --refresh      # rebuild the map from Bevy's migration guides
```

`check` is wired into `.git/hooks/pre-commit` by the installer and run again in CI, since hooks
are not cloned. A rejection names the replacement — `EventWriter` was renamed to `MessageWriter`
in Bevy 0.17 — which is the part a compiler error cannot give you. An existing pre-commit hook is
chained, not replaced.

The language server remains the right tool for symbols in your own code: references, types at a
position, cross-file renames. This instrument covers what it structurally cannot — whether a name
exists at all, what replaced it across releases, and rejecting a stale one at commit time.

### Choosing a crate

The same staleness, one level up. A Bevy crate has to be republished for every engine release, so
what decides whether a crate is usable is not whether it is good but whether anyone has touched it
since the engine moved — and a model's training data holds whatever was standard eight releases
ago, named in the same confident register as something current. `bevy_editor_pls` was the editor
everyone used and wants Bevy 0.14; `big-brain` was the utility-AI crate and stopped at 0.15.

```bash
just crates need audio           # the committed index, by need
just crates search inspector     # ask crates.io now
just crates show avian2d         # one crate; exit 1 if it cannot resolve
just crates audit .              # what this tree already depends on, before a Bevy bump
```

Every verdict comes from the crate's own published dependency on `bevy`, read out of the sparse
registry index — the one statement about compatibility that cannot be out of date, because it is
what cargo resolves. The web API is used only for search and download counts, once per query,
because its edge rate-limits an anonymous caller hard enough to abort a rebuild.

**There is no approved list and there will not be one.** `scripts/bevy/ecosystem.json` records
what crates.io returned for each need on the day it was refreshed, filtered to crates that resolve
against the pinned Bevy and ranked by recent downloads. Downloads measure adoption, not fitness,
and nothing in it has been reviewed. A blessed list is a claim that goes stale silently, which is
the failure the whole instrument exists to prevent.

## Placeholder assets

`just greybox` builds `.glb` parts from a JSON kit spec in headless Blender. Attachment points
export as empties named `Socket_<name>` and arrive in `Gltf.named_nodes`, so the engine reads
them from the model instead of a duplicated offsets table. Output is deterministic, which is
what makes excluding generated art from git safe.

Blender is optional — install it with `flatpak install --user flathub org.blender.Blender`, or
put a native `blender` on PATH, or set `$BLENDER`. Nothing else in the toolkit needs it.

```bash
just greybox                 # export the example kit to out/greybox
just smoke-assets            # export, then load the result in Bevy and read its sockets
```

## Conventions this toolkit enforces

Derived from two earlier Bevy projects (`exergon`, `instar`); see `docs/decisions/`.

- **One file per work item**, filename is the id, `docs/` holds the permanent argument and
  `work/` the expiring items. A single monolithic `tasks.md` does not survive agent editing.
- **Front matter is the routing table.** No prose duplicate of it anywhere; duplicates drift.
- **Generated files say so** and are never hand-edited; generators default to dry-run.
- **Content lives in data files**, one entity per file, so content edits are lintable and
  reachability is testable.
- **Every quality gate terminates in the same headless run.** Content lint, balance sweep and
  feature tests all drive one harness; that chokepoint is what makes agent-authored content
  verifiable.
- **Bevy facts are read out of the vendored crate sources**, never recalled, and live in exactly
  one place per version.

## License

MIT or Apache-2.0, at your option — the Rust ecosystem's dual default, and what Bevy itself
uses, so nothing here constrains a project that depends on it.
