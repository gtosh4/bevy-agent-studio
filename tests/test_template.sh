#!/usr/bin/env bash
# Prove the scaffold produces a repo that actually works.
#
# A template nobody instantiates is a template that is already broken: a path
# that only resolves inside the toolkit, a manifest member that does not exist,
# a docs file the gate rejects. This instantiates it for real and uses it.
#
# The toolkit is wired in with --link rather than a submodule because the
# submodule path needs a reachable remote; `--link` exercises the same installer
# and the same `.omp/` and `.mcp.json` wiring, and `install.py --check` then
# judges the result the same way either way.
set -euo pipefail

TOOLKIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

GAME="$WORK/game"

# Share the toolkit's build cache: this test is about the scaffold's shape, and
# compiling Bevy from scratch to learn that would make it too slow to run.
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$TOOLKIT/target}"
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=clang
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS=-Clink-arg=-fuse-ld=mold
# git refuses to commit without an identity, and a CI runner has none.
export GIT_AUTHOR_NAME=toolkit GIT_AUTHOR_EMAIL=toolkit@invalid
export GIT_COMMITTER_NAME=toolkit GIT_COMMITTER_EMAIL=toolkit@invalid

step() { printf '\n== %s\n' "$1" >&2; }

step "scaffold"
"$TOOLKIT/scripts/new_game.py" "$GAME" --link

step "wiring is complete"
"$TOOLKIT/scripts/install.py" "$GAME" --check

step "installer is idempotent"
before="$(cd "$GAME" && git status --porcelain; find .omp -type l | sort)"
"$TOOLKIT/scripts/install.py" "$GAME" >/dev/null
after="$(cd "$GAME" && git status --porcelain; find .omp -type l | sort)"
[[ $before == "$after" ]] || { echo "second install changed the repo" >&2; exit 1; }

step "skills resolve through the links"
test -r "$GAME/.omp/skills/project-docs/SKILL.md"

step "the scaffold is inside its own budgets"
"$TOOLKIT/scripts/budget.py" "$GAME" >/dev/null

# The one check that runs the scaffolded game rather than typechecking it. Every
# other step here proves the files are in the right places; this proves the
# wiring works — the game publishes a snapshot, the runner drives it, the
# conditions resolve against sections the game actually writes, and the hash is
# the same twice. It is also the step that found that the template shipped no
# `scenarios` recipe at all.
step "the scaffold's own scenario runs, blesses and then passes"
(
    cd "$GAME"
    cargo build --features scenario --quiet
    "$TOOLKIT/scripts/test/scenarios.py" --dir scenarios --bless -- \
        "$CARGO_TARGET_DIR/debug/game" >/dev/null
    "$TOOLKIT/scripts/test/scenarios.py" --dir scenarios -- \
        "$CARGO_TARGET_DIR/debug/game" | tail -2
)

step "the MCP server starts from the game repo's own config"
python3 - "$GAME" <<'PY'
import json, pathlib, subprocess, sys
repo = pathlib.Path(sys.argv[1])
cfg = json.loads((repo / ".mcp.json").read_text())["mcpServers"]["markdown-outline"]
req = (
    '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05",'
    '"capabilities":{},"clientInfo":{"name":"t","version":"0"}}}\n'
    '{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n'
)
# cwd is the game repo, exactly as an MCP client launches a stdio server.
out = subprocess.run([cfg["command"], *cfg["args"]], cwd=repo, input=req,
                     capture_output=True, text=True, timeout=60).stdout
names = set()
for line in out.splitlines():
    try:
        msg = json.loads(line)
    except json.JSONDecodeError:
        continue
    for tool in msg.get("result", {}).get("tools", []):
        names.add(tool["name"])
missing = {"md_outline", "md_locate", "md_grep", "md_backlinks"} - names
if missing:
    sys.exit(f"MCP server did not expose {sorted(missing)}; got {sorted(names)}")
print("  tools:", " ".join(sorted(names)))
PY

step "docs gate passes on the scaffolded corpus"
"$TOOLKIT/scripts/docs/docs_check.py" "$GAME"
"$TOOLKIT/scripts/docs/work_status.py" "$GAME" --check

step "it compiles and its tests pass"
(cd "$GAME" && cargo test --workspace --quiet)

step "the development features compile, together and apart"
# Off by default, so the normal build never touches them. A feature nobody
# builds is a feature that is already broken, and their path dependencies reach
# through the toolkit checkout, which is exactly the wiring this test proves.
# Both at once as well as each alone: they share the snapshot plugin, and adding
# a Bevy plugin twice panics.
(cd "$GAME" && cargo check --workspace --features agent --quiet)
(cd "$GAME" && cargo check --workspace --features scenario --quiet)
(cd "$GAME" && cargo check --workspace --features "agent scenario" --quiet)

step "every toolkit path the template names exists"
python3 - "$GAME" <<'PY'
import pathlib, re, sys
repo = pathlib.Path(sys.argv[1])
bad = []
# The template refers to the toolkit through {{toolkit}} in the justfile and
# $TOOLKIT in prose; both resolve to .toolkit. Check the real ones resolve.
for path in list(repo.rglob("justfile")) + list(repo.rglob("*.md")):
    if ".toolkit" in path.parts or "target" in path.parts:
        continue
    for ref in re.findall(r"(?:\{\{toolkit\}\}|\$TOOLKIT)/([\w./-]+)", path.read_text()):
        if not (repo / ".toolkit" / ref).exists():
            bad.append(f"{path.relative_to(repo)} -> .toolkit/{ref}")
if bad:
    sys.exit("template references missing toolkit paths:\n  " + "\n  ".join(bad))
print("  all toolkit references resolve")
PY

printf '\nTEMPLATE ok\n' >&2
