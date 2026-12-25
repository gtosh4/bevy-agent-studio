# bevy-agent-studio

An agent studio for Bevy games: one toolkit covering code, project management, art, writing
and testing. It is a **portable agent plugin plus a verified build harness**, installed into a
game repo rather than copied into it.

Targets Bevy **0.20**, Rust **1.98**, Linux/x86-64, 3D.

## Why it is a toolkit and not a game repo

The reusable value is not agent prompts. It is:

1. a **harness** that lets an agent run the game and see the result without a human playing it, and
2. a **machine-readable project state** (markdown with front matter) that agents can query, and
3. **version-pinned Bevy knowledge**, because Bevy breaks APIs roughly every three months.

Agent definitions are thin wrappers over those three things.

## Layout

```
skills/                      flat <name>/SKILL.md (discovery is not recursive)
agents/                      role definitions            (not written yet)
commands/                    /playtest, /art-pass, …     (not written yet)
mcp/markdown-outline/        first-party MCP server; the docs corpus is built on it
scripts/env/                 dev.sh, doctor.sh, run_app.sh — the container harness
scripts/docs/                docs_check.py, work_status.py, mcp_check.py
scripts/art/                 blender.sh, greybox.py
scripts/bevy/                facts.py and the rename map it enforces
scripts/evals/               run.py, the with/without skill measurement
evals/                       cases, shared graders, and the padded control
scripts/install.py           wire the toolkit into a game repo; --check verifies
scripts/new_game.py          scaffold a game repo from templates/game
container/Containerfile      the dev image
templates/game/              scaffold a new game repo starts from
fixtures/smoke/              Bevy fixture the smoke recipes drive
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
```

The **build harness** arrives as a git submodule at `.toolkit/`, so the game's own history
records the toolkit SHA it builds against and CI reproduces it with
`git clone --recurse-submodules`. The installer writes the game's `.mcp.json` and symlinks each
skill and agent into its `.omp/`, so bumping the submodule updates them. `scripts/install.py
--check` verifies the wiring and is what a game repo's CI runs.

**Agent content** is also published as a marketplace plugin from this repository, for a machine
that wants the skills without adopting the harness:

```
/marketplace add gtosh4/bevy-agent-studio
/marketplace install bevy-agent-studio@gtosh4-plugins
```

The **dev image** is published to `ghcr.io/gtosh4/bevy-dev`; `scripts/env/dev.sh` pulls it and
falls back to a local build when the registry is unreachable.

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
