# Recipe index. Every recipe is a thin wrapper, so anything here can also be run
# by hand: `just` is a discoverable list of the scripts, never a dependency of
# them. Rust work stays plain cargo.
set positional-arguments

image := env_var_or_default("BEVY_DEV_IMAGE", "bevy-dev:latest")
kit := "templates/game/assets/greybox/kit.example.json"

default:
    @just --list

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

# Export placeholder geometry from a kit spec. Needs Blender (optional dep).
greybox spec=kit out="out/greybox":
    scripts/art/blender.sh --require "GREYBOX ok" scripts/art/greybox.py -- \
        --spec {{spec}} --out {{out}}

# End to end: Blender exports a part, the engine loads it and sees its sockets.
smoke-assets: (greybox)
    scripts/env/run_app.sh --expect "named=[Socket_barrel,Socket_hatch,Socket_mount,turret_base]" -- \
        scripts/env/dev.sh --cpu cargo run --release --manifest-path fixtures/smoke/Cargo.toml \
        -- --gltf out/greybox/turret_base.glb

# Mechanical validation of docs/ and work/: schema, ownership, lifecycle, shape.
docs-check *args:
    scripts/docs/docs_check.py {{args}}

# Regenerate work/STATUS.md; `just status --check` fails instead when it is stale.
status *args:
    scripts/docs/work_status.py {{args}}

# Tests for the MCP server and for the docs gate that imports its parser.
docs-test:
    cd mcp/markdown-outline && python3 -m unittest discover -s tests -q
    python3 tests/test_docs_check.py -q

# Prove the MCP server answers over stdio the way a client will call it.
mcp-check:
    scripts/docs/mcp_check.py

# Interactive shell in the container. Add --gpu for the real GPU.
shell *args:
    scripts/env/dev.sh {{args}} bash

# Deterministic software-render run of a command in the container.
run *args:
    scripts/env/dev.sh --cpu {{args}}

# Real-GPU run of a command in the container.
gpu *args:
    scripts/env/dev.sh --gpu {{args}}
