#!/usr/bin/env bash
# Build the scenario fixture and run every scenario through the driver.
#
# One definition, two callers: `just scenarios` runs it on the host, where it is
# fast, and CI runs it inside the dev container, where there is no host rustc.
# If those two ran different commands, the one nobody runs locally would be the
# one that breaks.
#
# Arguments are passed to the driver, so `--bless` and `--only <name>` work.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

# Exported, not merely read below. `fixtures/scenario` is its own workspace, so
# without this cargo builds into `fixtures/scenario/target` while the driver
# runs the binary under `$ROOT/target` — a stale one, silently, and the suite
# then reports on code that is not the code under test. It did exactly that.
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$ROOT/target}"

# Release, because a scenario is a few hundred frames of simulation and a debug
# Bevy build spends longer starting up than the whole run should take.
cargo build --release --manifest-path fixtures/scenario/Cargo.toml

exec scripts/test/scenarios.py \
    --dir fixtures/scenario/scenarios \
    --flakes fixtures/scenario/flakes.toml \
    "$@" \
    -- "$CARGO_TARGET_DIR/release/scenario_smoke"
