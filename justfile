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
smoke-cpu:
    cd tests/smoke && ../../scripts/run_app.sh --expect "SMOKE adapter=llvmpipe" -- \
        env BEVY_DEV_WORKDIR=$PWD ../../scripts/dev.sh --cpu cargo run --release

smoke-gpu:
    cd tests/smoke && ../../scripts/run_app.sh --expect "device_type=DiscreteGpu" -- \
        env BEVY_DEV_WORKDIR=$PWD ../../scripts/dev.sh --gpu cargo run --release

# Interactive shell in the container. Add --gpu for the real GPU.
shell *args:
    scripts/dev.sh {{args}} bash

# Deterministic software-render run of a command in the container.
run *args:
    scripts/dev.sh --cpu {{args}}

# Real-GPU run of a command in the container.
gpu *args:
    scripts/dev.sh --gpu {{args}}
