#!/usr/bin/env bash
# Report the toolchain a build will actually use. Runs on the host or inside
# the dev container; both are expected to be able to pass.
set -uo pipefail

ok() { printf '  ok    %-16s %s\n' "$1" "$2"; }
no() { printf '  MISS  %-16s %s\n' "$1" "$2"; FAIL=1; }
FAIL=0

check() { # name  command  version-args...
    local name=$1 bin=$2; shift 2
    if command -v "$bin" >/dev/null 2>&1; then
        ok "$name" "$("$bin" "$@" 2>&1 | head -1)"
    else
        no "$name" "not on PATH"
    fi
}

echo "toolchain"
check rustc      rustc         --version
check cargo      cargo         --version
check mold       mold          --version
check nextest    cargo-nextest nextest --version
check just       just          --version
check ffmpeg     ffmpeg        -version

echo "tooling"
check python3 python3 --version
if python3 "$(dirname "${BASH_SOURCE[0]}")/../docs/mcp_check.py" >/dev/null 2>&1; then
    ok markdown-outline "MCP server answers over stdio"
else
    no markdown-outline "scripts/docs/mcp_check.py failed"
fi
# Blender is optional: only the greybox asset pipeline needs it.
if command -v blender >/dev/null 2>&1; then
    ok blender "$(blender --version 2>&1 | head -1)"
elif flatpak info org.blender.Blender >/dev/null 2>&1; then
    ok blender "flatpak org.blender.Blender"
else
    printf '  opt   %-16s %s\n' blender "absent; greybox asset generation unavailable"
fi

echo "vulkan"
if command -v vulkaninfo >/dev/null 2>&1; then
    devices=$(vulkaninfo --summary 2>/dev/null | grep -E 'deviceName' | sed 's/.*= //')
    if [[ -n $devices ]]; then
        while read -r d; do ok device "$d"; done <<<"$devices"
    else
        no device "vulkaninfo reported no device"
    fi
else
    no vulkaninfo "not on PATH"
fi

echo "container"
ENGINE=""
for e in podman docker; do
    if command -v "$e" >/dev/null 2>&1; then
        ok "$e" "$("$e" --version 2>&1 | head -1)"
        [[ -z $ENGINE ]] && ENGINE=$e
    fi
done

# Which image a build will actually use, and where it came from. Pulled: it
# carries a repo digest and has no parent in the local store. Built here: it
# has a local parent image (podman/docker classic) or no repo digest at all
# (docker buildkit) — podman gives even a locally built image a repo digest,
# so the digest on its own does not prove provenance.
image="${BEVY_DEV_IMAGE:-ghcr.io/gtosh4/bevy-dev:0.20}"
if [[ -z $ENGINE ]]; then
    printf '  opt   %-16s %s\n' image "$image (no container engine to inspect it)"
elif info=$("$ENGINE" image inspect "$image" --format '{{.Id}}|{{.Parent}}|{{.RepoDigests}}' 2>/dev/null); then
    IFS='|' read -r id parent digests <<<"$info"
    id=${id#sha256:}
    if [[ -z $parent && -n $digests && $digests != "[]" ]]; then
        ok image "$image from registry, id ${id:0:12}"
    else
        ok image "$image local build, id ${id:0:12}"
    fi
else
    printf '  opt   %-16s %s\n' image "$image absent; dev.sh will pull or build it on first use"
fi
if [[ -f /etc/cdi/nvidia.yaml || -f /var/run/cdi/nvidia.yaml ]]; then
    ok cdi "nvidia CDI spec present (GPU passthrough available)"
elif command -v nvidia-smi >/dev/null 2>&1; then
    no cdi "GPU present but no CDI spec: sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml"
fi

exit $FAIL
