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
if python3 "$(dirname "${BASH_SOURCE[0]}")/../scripts/mcp_check.py" >/dev/null 2>&1; then
    ok markdown-outline "vendored MCP server answers over stdio"
else
    no markdown-outline "scripts/mcp_check.py failed"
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
for e in podman docker; do
    command -v "$e" >/dev/null 2>&1 && ok "$e" "$("$e" --version 2>&1 | head -1)"
done
if [[ -f /etc/cdi/nvidia.yaml || -f /var/run/cdi/nvidia.yaml ]]; then
    ok cdi "nvidia CDI spec present (GPU passthrough available)"
elif command -v nvidia-smi >/dev/null 2>&1; then
    no cdi "GPU present but no CDI spec: sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml"
fi

exit $FAIL
