# bevy_game_dev

A reusable toolkit for running a Bevy game project with agents: code, project management,
art, writing and testing. It is a **portable plugin package plus a verified build harness**,
installed into a game repo rather than copied into it.

Targets Bevy **0.20**, Rust **1.98**, Linux/x86-64, 3D.

## Why it is a toolkit and not a game repo

The reusable value is not agent prompts. It is:

1. a **harness** that lets an agent run the game and see the result without a human playing it, and
2. a **machine-readable project state** (markdown with front matter) that agents can query, and
3. **version-pinned Bevy knowledge**, because Bevy breaks APIs roughly every three months.

Agent definitions are thin wrappers over those three things.

## Layout

```
.claude-plugin/plugin.json   plugin manifest (agents + skills + commands)
agents/                      role definitions
skills/                      flat <name>/SKILL.md (discovery is not recursive)
commands/                    /playtest, /art-pass, /milestone, /bevy-upgrade
knowledge/bevy-0.20/         pinned API facts and migration deltas
container/Containerfile      the dev image
scripts/                     dev.sh, run_app.sh, doctor.sh
templates/game/              scaffold dropped into a new game repo
tests/smoke/                 environment fixture: builds Bevy, brings up the renderer
docs/decisions/              atomic decision notes, one per file
```

## Environments

Three ways to run, one shared build cache. The repo is mounted at its **host path** in every
case and `CARGO_TARGET_DIR` always points at `<repo>/target`, because cargo fingerprints embed
absolute manifest paths — a different mount point silently rebuilds everything.

| Mode | Command | Renderer | Use |
|---|---|---|---|
| CPU | `scripts/dev.sh --cpu <cmd>` | lavapipe (llvmpipe) | deterministic headless rendering; golden images; CI |
| GPU | `scripts/dev.sh --gpu <cmd>` | NVIDIA, via distrobox | real-driver playtests, performance |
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
containers, so it is a driver bug. `scripts/run_app.sh` therefore requires a success marker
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
