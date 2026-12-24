# Toolkit entry points. Game-facing recipes live in templates/game/justfile.
set positional-arguments

image := env_var_or_default("BEVY_DEV_IMAGE", "bevy-dev:latest")

default:
    @just --list

# Report what a build will use, on the host.
doctor:
    scripts/doctor.sh

# Same report from inside the container (software-Vulkan mode).
doctor-container:
    scripts/dev.sh --cpu scripts/doctor.sh

# Install the host-side tools the toolkit expects. Idempotent.
bootstrap:
    #!/usr/bin/env bash
    set -euo pipefail
    command -v mold >/dev/null || brew install mold || echo "install mold manually" >&2
    command -v cargo-nextest >/dev/null || \
        curl -LsSf https://get.nexte.st/latest/linux | tar zxf - -C ~/.cargo/bin
    command -v bevy >/dev/null || \
        cargo install --git https://github.com/TheBevyFlock/bevy_cli --branch main --locked bevy_cli
    scripts/doctor.sh

# Build (or rebuild) the dev image.
build-image:
    podman build -t {{image}} -f container/Containerfile container

# Prove an environment can build Bevy and bring up its renderer headlessly.
# CPU must report llvmpipe; GPU must report the discrete adapter.
# All three run from the repo root so they share one target dir; the fixture is
# reached by --manifest-path rather than by changing directory.
smoke-cpu:
    scripts/run_app.sh --expect "SMOKE adapter=llvmpipe" -- \
        scripts/dev.sh --cpu cargo run --release --manifest-path tests/smoke/Cargo.toml

smoke-gpu:
    scripts/run_app.sh --expect "device_type=DiscreteGpu" -- \
        scripts/dev.sh --gpu cargo run --release --manifest-path tests/smoke/Cargo.toml

# Export placeholder geometry from a kit spec. Needs Blender (optional dep).
greybox spec="templates/game/assets/greybox/kit.example.json" out="out/greybox":
    scripts/blender.sh --require "GREYBOX ok" scripts/blender/greybox.py -- \
        --spec {{spec}} --out {{out}}

# End to end: Blender exports a part, the engine loads it and sees its sockets.
smoke-assets: (greybox)
    scripts/run_app.sh --expect "named=[Socket_barrel,Socket_hatch,Socket_mount,turret_base]" -- \
        scripts/dev.sh --cpu cargo run --release --manifest-path tests/smoke/Cargo.toml \
        -- --gltf out/greybox/turret_base.glb

# Mechanical validation of docs/ and work/ (front matter, ownership, lifecycle).
docs-check *args:
    scripts/docs_check.py {{args}}

# Regenerate work/STATUS.md; `just status --check` fails instead when it is stale.
status *args:
    scripts/work_status.py {{args}}

# Tests for the vendored markdown-outline server. Run after syncing it: the
# docs checker imports its parser, so a change in return shape breaks the gate.
docs-test:
    cd tools/markdown-outline && python3 -m unittest discover -s tests -q
    python3 tests/test_docs_check.py -q

# Prove the MCP server answers over stdio the way a client will call it.
mcp-check:
    scripts/mcp_check.py

# Pull upstream changes into the vendored copy, then re-run its tests.
sync-markdown-outline src="~/claude-skills/plugins/markdown-outline":
    #!/usr/bin/env bash
    set -euo pipefail
    src=$(eval echo {{src}})
    [[ -d $src ]] || { echo "upstream checkout not found at $src" >&2; exit 1; }
    diff -ru tools/markdown-outline/server.py "$src/server.py" || true
    cp "$src/server.py" tools/markdown-outline/server.py
    rsync -a --delete --exclude __pycache__ "$src/tests/" tools/markdown-outline/tests/
    just docs-test

# Interactive shell in the container. Add --gpu for the real GPU.
shell *args:
    scripts/dev.sh {{args}} bash

# Deterministic software-render run of a command in the container.
run *args:
    scripts/dev.sh --cpu {{args}}

# Real-GPU run of a command in the container.
gpu *args:
    scripts/dev.sh --gpu {{args}}
