#!/usr/bin/env bash
# Run a Bevy app and judge it by what it produced, not by exit status alone.
#
#   scripts/env/run_app.sh --expect <marker> [--expect-file <path>] -- <command...>
#
# Why this exists: a Bevy app that shuts down cleanly via AppExit intermittently
# dies in graphics-driver teardown anyway — observed as SIGSEGV (139) on NVIDIA
# 620.85-open, and also on llvmpipe, plus one SIGABRT (134). It reproduces on
# the host as well as in containers, so it is a driver/teardown bug rather than
# a harness bug. Treating it as failure makes runs randomly red; ignoring exit
# status entirely hides real crashes. So: success requires the marker (and any
# expected file), and a crash *after* the marker is reported loudly but not
# failed. Everything the app does that matters has already happened by then.
set -uo pipefail

MARKER=""
EXPECT_FILE=""
while [[ $# -gt 0 ]]; do
    case $1 in
        --expect) MARKER=$2; shift 2 ;;
        --expect-file) EXPECT_FILE=$2; shift 2 ;;
        --) shift; break ;;
        *) echo "run_app.sh: unexpected argument '$1'" >&2; exit 2 ;;
    esac
done
[[ -n $MARKER || -n $EXPECT_FILE ]] || { echo "run_app.sh: need --expect or --expect-file" >&2; exit 2; }
[[ $# -gt 0 ]] || { echo "run_app.sh: no command" >&2; exit 2; }

log=$(mktemp); trap 'rm -f "$log"' EXIT
"$@" 2>&1 | tee "$log"
code=${PIPESTATUS[0]}

fail=0
if [[ -n $MARKER ]] && ! grep -qF -- "$MARKER" "$log"; then
    echo "run_app.sh: marker '$MARKER' not in output" >&2
    fail=1
fi
if [[ -n $EXPECT_FILE && ! -s $EXPECT_FILE ]]; then
    echo "run_app.sh: expected file '$EXPECT_FILE' missing or empty" >&2
    fail=1
fi
(( fail )) && exit 1

case $code in
    0) ;;
    134|139) echo "run_app.sh: exit $code after success marker — known driver teardown crash, ignored" >&2 ;;
    *) echo "run_app.sh: command exited $code after producing its output" >&2; exit "$code" ;;
esac
