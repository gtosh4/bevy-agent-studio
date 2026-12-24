#!/usr/bin/env bash
# Run a Python script inside headless Blender.
#
#   scripts/art/blender.sh [--require <marker>] <script.py> [-- args...]
#
#   --require <marker>  fail unless <marker> appears in the run's output.
#
# The script is handed $BLENDER_WRAPPER_CWD, the caller's working directory, and
# is expected to chdir to it before resolving relative paths (see below).
#
# Blender is OPTIONAL for this toolkit: nothing but the asset generators needs
# it, and every other path must work on a host without it.
#
# Resolution order: $BLENDER (word-split, so it may be a full command line) ->
# a native `blender` on PATH -> the Flathub flatpak.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FLATPAK_ID="org.blender.Blender"

die() { printf 'blender.sh: %s\n' "$*" >&2; exit 1; }

usage() {
  sed -n '2,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

require=""
while [[ ${1:-} == -* ]]; do
  case $1 in
    --require) [[ $# -ge 2 ]] || die "--require needs a marker"; require=$2; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
done

[[ $# -ge 1 ]] || { usage >&2; exit 2; }
script=$1; shift
[[ -f $script ]] || die "no such script: $script"
# Blender's cwd inside the flatpak sandbox is not guaranteed to be the caller's,
# so the script is always handed over as an absolute path.
script="$(cd "$(dirname "$script")" && pwd)/$(basename "$script")"
[[ ${1:-} == -- ]] && shift

cmd=()
if [[ -n ${BLENDER:-} ]]; then
  read -r -a cmd <<<"$BLENDER"
  export BLENDER_WRAPPER_CWD="$PWD"
elif command -v blender >/dev/null 2>&1; then
  cmd=(blender)
  export BLENDER_WRAPPER_CWD="$PWD"
elif command -v flatpak >/dev/null 2>&1 && flatpak info "$FLATPAK_ID" >/dev/null 2>&1; then
  # The sandbox always gets a PRIVATE /tmp, even for a flatpak whose manifest
  # already grants `filesystems=host` — measured on org.blender.Blender 5.3:
  # with no extra grant, opening /tmp/<script>.py fails with ENOENT while
  # /var/mnt/... is readable. So /tmp is granted explicitly, alongside the repo
  # and the caller's cwd, which is where specs and output dirs actually live.
  # These are narrower than --filesystem=host; extend with
  # BLENDER_FLATPAK_FILESYSTEMS=/path/one:/path/two for output outside them.
  grants=("$REPO_ROOT" "$PWD" /tmp)
  IFS=':' read -r -a extra <<<"${BLENDER_FLATPAK_FILESYSTEMS:-}"
  grants+=("${extra[@]}")
  # The flatpak's launcher chdirs to /app/blender and ignores `flatpak run
  # --cwd`, so relative --spec/--out paths would resolve inside the sandbox
  # prefix. Scripts restore the caller's directory from $BLENDER_WRAPPER_CWD.
  cmd=(flatpak run "--env=BLENDER_WRAPPER_CWD=$PWD")
  seen=""
  for g in "${grants[@]}"; do
    [[ -n $g && $seen != *"|$g|"* ]] || continue
    seen="$seen|$g|"
    cmd+=("--filesystem=$g")
  done
  cmd+=("$FLATPAK_ID")
else
  die "Blender not found. Install it with:
    flatpak install --user flathub $FLATPAK_ID
  or put a native \`blender\` on PATH, or set \$BLENDER to the command to run."
fi

# --factory-startup: user add-ons and preferences change exporter defaults, so a
#   generated asset would otherwise depend on whose machine ran it.
# --python-exit-code 1: measured on 5.3 — an unhandled exception in the script
#   still exits 0 without this flag (an explicit sys.exit(1) does propagate).
cmd+=(--background --factory-startup --python-exit-code 1 --python "$script" -- "$@")

if [[ -z $require ]]; then
  exec "${cmd[@]}"
fi

log="$(mktemp)"
trap 'rm -f "$log"' EXIT
# Blender writes progress to stdout and tracebacks to stderr; both are merged so
# the marker check sees one stream. PIPESTATUS keeps Blender's own status.
"${cmd[@]}" 2>&1 | tee "$log"
status=${PIPESTATUS[0]}
[[ $status -eq 0 ]] || exit "$status"
grep -qF -- "$require" "$log" || die "script exited 0 but never printed: $require"
