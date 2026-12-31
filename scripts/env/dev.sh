#!/usr/bin/env bash
# Run a command inside the toolkit dev container.
#
#   scripts/env/dev.sh [--gpu|--cpu|--windowed] <command...>
#
#   --cpu       (default) lavapipe software Vulkan: deterministic, no GPU needed.
#               This is what golden-image tests and CI must use.
#   --gpu       Real host GPU. On a host with distrobox this goes through
#               `distrobox enter`, which is the only integration that gets the
#               NVIDIA Vulkan ICD working here: plain rootless podman + CDI
#               passes NVML through but the ICD fails to initialise.
#               Fast, real driver; screenshots are NOT byte-stable across hosts.
#   --windowed  --gpu plus the host display, for an actually visible window.
#
# Engine: podman if present, else docker.
#
# Image: $BEVY_DEV_IMAGE wins and is used verbatim. Otherwise the published
# image is used and pulled on first use; BEVY_DEV_NO_PULL=1 (or a failed pull)
# falls back to building container/Containerfile locally under the same tag.
#
# CPU rendering: BEVY_DEV_CPU_CAPS and BEVY_DEV_VECTOR_WIDTH override the pinned
# lavapipe CPU capabilities, and BEVY_DEV_SHADER_CACHE overrides the per-pin
# shader cache. They exist so scripts/env/determinism.py can render the same
# scene under a *different* pin, and under a cache written by another pin, and
# show which pixels each owns; normal runs leave them alone, because a run under
# another pin is not comparable to a baseline captured under this one.
set -euo pipefail

DEFAULT_IMAGE=ghcr.io/gtosh4/bevy-dev:0.20
IMAGE="${BEVY_DEV_IMAGE:-$DEFAULT_IMAGE}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORKDIR="${BEVY_DEV_WORKDIR:-$PWD}"

ENGINE="${BEVY_DEV_ENGINE:-}"
if [[ -z $ENGINE ]]; then
    if command -v podman >/dev/null 2>&1; then ENGINE=podman
    elif command -v docker >/dev/null 2>&1; then ENGINE=docker
    else echo "dev.sh: neither podman nor docker found" >&2; exit 1
    fi
fi

MODE=cpu
case "${1:-}" in
    --gpu) MODE=gpu; shift ;;
    --cpu) MODE=cpu; shift ;;
    --windowed) MODE=windowed; shift ;;
esac

have_image() {
    "$ENGINE" image exists "$IMAGE" 2>/dev/null || "$ENGINE" image inspect "$IMAGE" >/dev/null 2>&1
}
build_image() {
    "$ENGINE" build -t "$IMAGE" -f "$REPO_ROOT/container/Containerfile" "$REPO_ROOT/container" >&2
}

# Every branch says out loud what it is about to do: a local build is minutes
# of dnf and rustup, and the user deserves to know why they are waiting.
if ! have_image; then
    if [[ -n ${BEVY_DEV_IMAGE:-} ]]; then
        echo "dev.sh: BEVY_DEV_IMAGE=$IMAGE is not present locally; refusing to build or pull a pinned image" >&2
        echo "dev.sh: pull it, or unset BEVY_DEV_IMAGE to use $DEFAULT_IMAGE" >&2
        exit 1
    elif [[ -n ${BEVY_DEV_NO_PULL:-} ]]; then
        echo "dev.sh: $IMAGE not present locally and BEVY_DEV_NO_PULL is set; building it from container/Containerfile (several minutes)" >&2
        build_image
    elif echo "dev.sh: $IMAGE not present locally; pulling the published image ..." >&2 && "$ENGINE" pull "$IMAGE" >&2; then
        :
    else
        echo "dev.sh: pull of $IMAGE failed (offline, no access, or not published yet); building it from container/Containerfile instead (several minutes)" >&2
        build_image
    fi
fi

# One build cache for every execution path: the host's registry and the repo's
# own target dir. Both are reachable from the host, podman and distrobox, and
# the linker flags below match what templates/common/.cargo/config.toml sets, so
# artifacts are not rebuilt just because the build moved into the container.
# The repo is mounted at its host path, not /work: cargo fingerprints embed the
# manifest's absolute path, so a different mount point rebuilds everything the
# host or distrobox already built.
args=(run --rm -i --init
      -v "$WORKDIR:$WORKDIR:z"
      -v "$HOME/.cargo:/cargo:z"
      -w "$WORKDIR"
      # Rootless keep-id leaves the uid without a passwd entry, so HOME falls
      # back to the cwd and Mesa drops its shader cache into the repo. Park it
      # under target/ instead, where it is ignored and survives between runs.
      -e HOME="$WORKDIR/target/devhome"
      -e CARGO_TARGET_DIR="$WORKDIR/target"
      -e CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=clang
      -e CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS=-Clink-arg=-fuse-ld=mold)
[[ -t 0 && -t 1 ]] && args+=(-t)

# Named volumes are root-owned under rootless podman unless the user is mapped in.
[[ $ENGINE == podman ]] && args+=(--userns=keep-id)

# Real-GPU execution. distrobox is preferred because it wires up the host
# NVIDIA userspace (ld.so paths included) in a way rootless podman + CDI does
# not: with CDI alone, nvidia-smi works but vkCreateInstance finds no driver.
run_on_gpu() {
    local box="${BEVY_DEV_BOX:-bevyshot}"
    if command -v distrobox >/dev/null 2>&1; then
        if ! distrobox list 2>/dev/null | grep -qE "\| +$box +\|"; then
            echo "dev.sh: creating distrobox '$box' from $IMAGE ..." >&2
            distrobox create --image "$IMAGE" --name "$box" --nvidia --yes >&2
        fi
        # distrobox mangles --additional-flags "-w <dir>" into a path with a
        # leading space, so change directory inside the container instead.
        local cmd
        printf -v cmd '%q ' "${@:-bash}"
        exec distrobox enter "$box" -- bash -lc \
            "cd $(printf '%q' "$WORKDIR") && \
             export CARGO_TARGET_DIR=$(printf '%q' "$WORKDIR/target") \
                    CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=clang \
                    CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS=-Clink-arg=-fuse-ld=mold && \
             exec $cmd"
    fi
    # Fallback for hosts where the container runtime's GPU support is complete.
    if [[ $ENGINE == podman ]]; then
        [[ -f /etc/cdi/nvidia.yaml || -f /var/run/cdi/nvidia.yaml ]] || {
            echo "dev.sh: no distrobox and no CDI spec; run 'sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml'" >&2
            exit 1
        }
        args+=(--device nvidia.com/gpu=all --security-opt=label=disable)
    else
        args+=(--gpus all)
    fi
    args+=(-e VK_ICD_FILENAMES=/etc/vulkan/icd.d/nvidia_icd.x86_64.json -e BEVY_HEADLESS=1)
    exec "$ENGINE" "${args[@]}" "$IMAGE" "${@:-bash}"
}

case $MODE in
    cpu)
        # Force lavapipe so a present GPU cannot silently change rendering output.
        args+=(-e VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json
               -e WGPU_BACKEND=vulkan
               -e BEVY_HEADLESS=1)
        # Pinning the ICD is only half of it: lavapipe JIT-compiles shaders with
        # LLVM tuned to whatever the *host* CPU advertises, so the same image on
        # a machine with wider vectors can emit different code. Mesa documents
        # these two variables to pin that (docs.mesa3d.org/envvars.html,
        # docs.mesa3d.org/drivers/llvmpipe.html); sse4.1 is the widest level
        # every x86-64-v2 machine has, so a CI runner and this workstation
        # compile the same code. Measured in
        # docs/decisions/2026-12-26-pin-lavapipe-cpu-capabilities.md.
        caps="${BEVY_DEV_CPU_CAPS:-sse4.1}"
        # 256, not 128: at 128 lavapipe advertises VK_KHR_cooperative_matrix
        # with the feature bit off, wgpu 30 asks for it anyway, and
        # vkCreateDevice fails before the first frame. The width is a vector
        # width, not a CPU requirement — sse4.1 codegen runs it on a machine
        # with no AVX at all.
        vecwidth="${BEVY_DEV_VECTOR_WIDTH:-256}"
        # The shader cache is keyed on the shader, not on the CPU features the
        # cached code was compiled for (Red Hat KB 6998839), so a cache written
        # under one pin is silently reused under another. Putting the pin in the
        # path makes changing it miss the cache instead of reading stale code,
        # and states where the cache lives rather than leaving it wherever HOME
        # happened to point.
        cache="${BEVY_DEV_SHADER_CACHE:-$WORKDIR/target/mesa-cache/$caps-$vecwidth}"
        mkdir -p "$cache"
        args+=(-e GALLIUM_OVERRIDE_CPU_CAPS="$caps"
               -e LP_NATIVE_VECTOR_WIDTH="$vecwidth"
               -e MESA_SHADER_CACHE_DIR="$cache")
        ;;
    gpu|windowed)
        # distrobox already shares the host display, so both modes are the same
        # call; the app decides whether it opens a window.
        run_on_gpu "$@"
        ;;
esac

mkdir -p "$WORKDIR/target/devhome"
exec "$ENGINE" "${args[@]}" "$IMAGE" "${@:-bash}"
