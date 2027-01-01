# Recipe index. Every recipe is a thin wrapper, so anything here can also be run
# by hand: `just` is a discoverable list of the scripts, never a dependency of
# them. Rust work stays plain cargo.
set positional-arguments

# Matches scripts/env/dev.sh's default, so `just build-image` produces the tag
# dev.sh looks for locally before it tries the registry.
image := env_var_or_default("BEVY_DEV_IMAGE", "ghcr.io/gtosh4/bevy-dev:0.20")
kit := "templates/3d/assets/greybox/kit.example.json"

default:
    @just --list

# Scaffold a new game repo from templates/ and wire this toolkit into it.
# `--kind 2d` (default) or `--kind 3d` picks which scaffold overlays the common one.
# Add --link to point at this checkout instead of adding a submodule.

# Create a new game repository from the template.
new-game dir *args:
    scripts/new_game.py {{dir}} {{args}}

# Wire this toolkit into an existing game repo (idempotent; --check verifies).
install target="." *args:
    scripts/install.py {{target}} {{args}}

# Report what a build will use, on the host.
doctor:
    scripts/env/doctor.sh

# The same report from inside the container, in software-Vulkan mode.
doctor-container:
    scripts/env/dev.sh --cpu scripts/env/doctor.sh

# Install the host-side tools the toolkit expects. Idempotent.
bootstrap:
    #!/usr/bin/env bash
    set -euo pipefail
    command -v mold >/dev/null || brew install mold || echo "install mold manually" >&2
    command -v cargo-nextest >/dev/null || \
        curl -LsSf https://get.nexte.st/latest/linux | tar zxf - -C ~/.cargo/bin
    command -v bevy >/dev/null || \
        cargo install --git https://github.com/TheBevyFlock/bevy_cli --branch main --locked bevy_cli
    scripts/env/doctor.sh

# Build (or rebuild) the dev image.
build-image:
    podman build -t {{image}} -f container/Containerfile container

# Prove the environment builds Bevy and brings up its renderer: must be llvmpipe.
smoke-cpu:
    scripts/env/run_app.sh --expect "SMOKE adapter=llvmpipe" -- \
        scripts/env/dev.sh --cpu cargo run --release --manifest-path fixtures/smoke/Cargo.toml

# The same fixture on the real GPU: must report the discrete adapter.
smoke-gpu:
    scripts/env/run_app.sh --expect "device_type=DiscreteGpu" -- \
        scripts/env/dev.sh --gpu cargo run --release --manifest-path fixtures/smoke/Cargo.toml

# Prove the agent-facing view end to end: protocol, interface tree, input, frame.
smoke-agent:
    scripts/env/run_app.sh --expect "AGENT ok" -- \
        scripts/env/dev.sh --cpu cargo run --release --manifest-path fixtures/agent/Cargo.toml

# Unit tests for the agent_view crate; the smoke run covers the wire contract.
agent-test:
    scripts/env/dev.sh --cpu cargo test --manifest-path crates/agent_view/Cargo.toml

# Prove the software-render path is byte-stable instead of assuming it: one
# scene rendered five times and compared byte for byte, then again under a
# differing CPU-capability pin. Takes about a minute.

# Prove the software renderer is byte-stable across runs.
determinism *args:
    scripts/env/determinism.py {{args}}

# Run every scenario against the fixture game, with the flake policy applied.
# No container: the fixture simulates and never renders, so it runs anywhere.
# Add --bless to pin the state hash of a scenario whose logic changed on purpose.

# Run every scenario in the fixture, with the flake policy applied.
scenarios *args:
    scripts/test/run_scenarios.sh {{args}}

# Unit tests for the scenario crate: the predicate language, loading, the hash.
scenario-test:
    cargo test --manifest-path crates/scenario/Cargo.toml

# Export placeholder geometry from a kit spec. Needs Blender (optional dep).
greybox spec=kit out="out/greybox":
    scripts/art/blender.sh --require "GREYBOX ok" scripts/art/greybox.py -- \
        --spec {{spec}} --out {{out}}

# Fail a .glb that violates the art profile, naming the rule and the measurement.
audit *args:
    scripts/art/audit.py {{args}}

# Export the kit and audit every part of it, which is the gate an art change meets.
audit-greybox out="out/greybox": (greybox kit out)
    scripts/art/audit.py {{out}}/*.glb

# End to end: Blender exports a part, the engine loads it and sees its sockets.
smoke-assets: (greybox)
    scripts/env/run_app.sh --expect "named=[Socket_barrel,Socket_hatch,Socket_mount,turret_base]" -- \
        scripts/env/dev.sh --cpu cargo run --release --manifest-path fixtures/smoke/Cargo.toml \
        -- --gltf out/greybox/turret_base.glb

# Where a symbol is defined in the pinned Bevy, from the vendored sources.
bevy-find symbol *args:
    scripts/bevy/facts.py find {{symbol}} {{args}}

# Which shipped Bevy example demonstrates something.
bevy-examples query *args:
    scripts/bevy/facts.py examples {{query}} {{args}}

# Reject identifiers Bevy renamed away. `--staged` is what the git hook runs.
bevy-check *args:
    scripts/bevy/facts.py check {{args}}

# Show the rename map, or rebuild it from Bevy's migration guides with --refresh.
bevy-renames *args:
    scripts/bevy/facts.py renames {{args}}

# Which crates the ecosystem uses for a need, and whether they still build
# against the pinned Bevy. `need` reads the committed index, `search` asks
# crates.io now, `audit` checks what this tree already depends on.

# Ecosystem crates for a need, and whether they still build against this Bevy.
crates *args:
    scripts/bevy/crates.py {{args}}

# Measure whether a skill earns its tokens: each case runs with and without it.
# Spends money on model calls; --dry-run prints the plan and spends nothing.
evals *args:
    scripts/evals/run.py {{args}}

# Ceilings on crates, dependencies, features, API surface, long files and work
# in flight. Raising one needs `--raise <name>=<n> --why "<argument>"`, which
# writes the argument into budgets.toml; `--tighten` lowers them to what is
# actually there.

# Ceilings on crates, dependencies, features, API surface, files and work.
budget *args:
    scripts/budget.py {{args}}

# Mechanical validation of docs/ and work/: schema, ownership, lifecycle, shape.
docs-check *args:
    scripts/docs/docs_check.py {{args}}

# Regenerate work/STATUS.md; `just status --check` fails instead when it is stale.
status *args:
    scripts/docs/work_status.py {{args}}

# Build the reading surface: decisions, backlog and research as a static site,
# with the views the Markdown cannot carry -- which decisions share an area,
# where the project is on the stage ladder, what is at its ceiling. Markdown
# stays the source; `--serve PORT` builds and then serves.

site *args:
    scripts/docs/site.py {{args}}

# Render every page and write nothing. Fails on Markdown this renderer will not
# guess at and on a link to a document that is not there, naming file and line.

site-check:
    scripts/docs/site.py --check

# Tests for the MCP server and for the docs gate that imports its parser.
docs-test:
    cd mcp/markdown-outline && python3 -m unittest discover -s tests -q
    python3 tests/test_docs_check.py -q
    python3 tests/test_bevy_facts.py -q
    python3 tests/test_evals.py -q
    python3 tests/test_scenarios.py -q
    python3 tests/test_art_audit.py -q
    python3 tests/test_determinism.py -q
    python3 tests/test_budget.py -q
    python3 tests/test_crates.py -q
    python3 tests/test_site.py -q
    python3 tests/test_template_scope.py -q

# Prove the MCP server answers over stdio the way a client will call it.
mcp-check:
    scripts/docs/mcp_check.py

# Prove the scaffold still produces a repo that builds, tests and passes its gate.
#
# Two tiers, chosen from what changed rather than from a flag: instantiating the
# scaffold and checking its shape takes a second, building and running it takes
# four minutes, and a documentation edit cannot affect the second. The rule
# fails safe -- an unrecognised path builds. `just template-test --all` forces.

template-test *args:
    tests/test_template.sh {{args}}

# Interactive shell in the container. Add --gpu for the real GPU.
shell *args:
    scripts/env/dev.sh {{args}} bash

# Deterministic software-render run of a command in the container.
run *args:
    scripts/env/dev.sh --cpu {{args}}

# Real-GPU run of a command in the container.
gpu *args:
    scripts/env/dev.sh --gpu {{args}}
