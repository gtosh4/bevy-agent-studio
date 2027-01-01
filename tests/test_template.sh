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

# Two tiers. The cheap one instantiates the scaffold and checks its shape in a
# few seconds; the cargo one builds and runs it, and is four minutes of CPU.
#
# Which tier runs is decided from what changed rather than from a flag someone
# has to remember, and it fails safe: the cargo tier is skipped only when every
# changed path is on the list below, so an unrecognised path builds. A rule that
# has to be invoked is a rule that is not in force when it matters.
#
#   --all       build regardless (what to use when in doubt)
#   --no-cargo  skip regardless
#   --dry-run   print the decision and exit, which is how it is tested
#
# $TEMPLATE_CHANGED overrides the path list, for the same reason: a rule that
# silently under-tests is worse than no rule, so this one is exercised directly
# rather than trusted.
CORPUS_ONLY='^(docs|work|research|skills|agents|evals|mcp|\.github)/|^scripts/docs/|^README\.md$|^tests/test_(site|docs_check|evals|crates|bevy_facts)\.py$|^budgets\.toml$'

force="" dry=""
for arg in "$@"; do
    case "$arg" in
        --all) force=yes ;;
        --no-cargo) force=no ;;
        --dry-run) dry=yes ;;
        *) echo "usage: ${BASH_SOURCE[0]##*/} [--all|--no-cargo] [--dry-run]" >&2; exit 2 ;;
    esac
done

changed_paths() {
    if [[ -n ${TEMPLATE_CHANGED+x} ]]; then printf '%s\n' "$TEMPLATE_CHANGED"; return; fi
    git -C "$TOOLKIT" status --porcelain 2>/dev/null | cut -c4- | tr ' ' '\n'
    # Committed but unpushed work is part of what this run is vouching for.
    if git -C "$TOOLKIT" rev-parse --verify --quiet origin/main >/dev/null; then
        git -C "$TOOLKIT" diff --name-only origin/main...HEAD 2>/dev/null
    fi
}

decide_cargo() {
    [[ -n $force ]] && { [[ $force == yes ]] && echo 1 || echo 0; return; }
    local paths
    paths="$(changed_paths | grep -v '^$' | sort -u)" || true
    # Nothing changed, or no git at all: nothing to reason from, so build.
    [[ -z $paths ]] && { echo 1; return; }
    if grep -qvE "$CORPUS_ONLY" <<<"$paths"; then echo 1; else echo 0; fi
}

RUN_CARGO="$(decide_cargo)"
if [[ -n $dry ]]; then echo "cargo=$RUN_CARGO"; exit 0; fi
if [[ $RUN_CARGO == 1 ]]; then
    printf '== building the scaffold as well as instantiating it\n' >&2
else
    printf '== corpus-only change: skipping the cargo steps (--all to force)\n' >&2
    changed_paths | grep -v '^$' | sort -u | sed 's/^/     /' >&2
fi

# Share the toolkit's build cache: this test is about the scaffold's shape, and
# compiling Bevy from scratch to learn that would make it too slow to run.
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$TOOLKIT/target}"
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=clang
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_RUSTFLAGS=-Clink-arg=-fuse-ld=mold
# git refuses to commit without an identity, and a CI runner has none.
export GIT_AUTHOR_NAME=toolkit GIT_AUTHOR_EMAIL=toolkit@invalid
export GIT_COMMITTER_NAME=toolkit GIT_COMMITTER_EMAIL=toolkit@invalid

step() { printf '\n== %s\n' "$1" >&2; }

# Every step below runs for each variant. The scaffolds differ in what the game
# is and agree on everything around it, so a check that only ever instantiated
# one of them would prove the agreement for one and nothing for the other —
# which is exactly where an overlay rots.
check_kind() {
    local kind="$1"
    GAME="$WORK/$kind"

    step "$kind: scaffold"
    "$TOOLKIT/scripts/new_game.py" "$GAME" --kind "$kind" --link

    step "$kind: wiring is complete"
    "$TOOLKIT/scripts/install.py" "$GAME" --check

    step "$kind: installer is idempotent"
    before="$(cd "$GAME" && git status --porcelain; find .omp -type l | sort)"
    "$TOOLKIT/scripts/install.py" "$GAME" >/dev/null
    after="$(cd "$GAME" && git status --porcelain; find .omp -type l | sort)"
    [[ $before == "$after" ]] || { echo "second install changed the repo" >&2; exit 1; }

    step "$kind: skills resolve through the links"
    test -r "$GAME/.omp/skills/project-docs/SKILL.md"

    step "$kind: the scaffold is inside its own budgets"
    "$TOOLKIT/scripts/budget.py" "$GAME" >/dev/null

    # The one check that runs the scaffolded game rather than typechecking it. Every
    # other step here proves the files are in the right places; this proves the
    # wiring works — the game publishes a snapshot, the runner drives it, the
    # conditions resolve against sections the game actually writes, and the hash is
    # the same twice. It is also the step that found that the template shipped no
    # `scenarios` recipe at all.
    if [[ $RUN_CARGO == 1 ]]; then
    step "$kind: the scaffold's own scenario runs, blesses and then passes"
    (
        cd "$GAME"
        cargo build --features scenario --quiet
        "$TOOLKIT/scripts/test/scenarios.py" --dir scenarios --bless -- \
            "$CARGO_TARGET_DIR/debug/game" >/dev/null
        "$TOOLKIT/scripts/test/scenarios.py" --dir scenarios -- \
            "$CARGO_TARGET_DIR/debug/game" | tail -2
    )
    fi

    step "$kind: the MCP server starts from the game repo's own config"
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

    step "$kind: docs gate passes on the scaffolded corpus"
    "$TOOLKIT/scripts/docs/docs_check.py" "$GAME"
    "$TOOLKIT/scripts/docs/work_status.py" "$GAME" --check

    step "$kind: the scaffolded corpus renders as a site"
    # A scaffold whose own design doc cannot render ships a broken `just site`
    # to every project started from it, and the failure would surface in the
    # game rather than here.
    "$TOOLKIT/scripts/docs/site.py" "$GAME" --out "$GAME/site"
    test -f "$GAME/site/index.html" || { echo "$kind: site build produced no index" >&2; exit 1; }
    grep -q "stage-now" "$GAME/site/index.html" \
        || { echo "$kind: site has no stage ladder" >&2; exit 1; }

    if [[ $RUN_CARGO == 1 ]]; then
    step "$kind: it compiles and its tests pass"
    (cd "$GAME" && cargo test --workspace --quiet)

    step "$kind: the development features compile, together and apart"
    # Off by default, so the normal build never touches them. A feature nobody
    # builds is a feature that is already broken, and their path dependencies reach
    # through the toolkit checkout, which is exactly the wiring this test proves.
    # Both at once as well as each alone: they share the snapshot plugin, and adding
    # a Bevy plugin twice panics.
    (cd "$GAME" && cargo check --workspace --features agent --quiet)
    (cd "$GAME" && cargo check --workspace --features scenario --quiet)
    (cd "$GAME" && cargo check --workspace --features "agent scenario" --quiet)
    fi

    step "$kind: every toolkit path the template names exists"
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
}

step "no variant file is a dead override"
# A file in templates/<kind>/ that is byte-identical to the one it shadows in
# templates/common/ overrides nothing. It is the shape an overlay rots into:
# somebody edits common, the copy happens to converge, and from then on the
# variant silently pins a file nobody meant it to own.
python3 - "$TOOLKIT" <<'PY'
import pathlib, sys
root = pathlib.Path(sys.argv[1]) / "templates"
common = root / "common"
dead = []
for kind in ("2d", "3d"):
    base = root / kind
    for path in base.rglob("*"):
        if not path.is_file():
            continue
        twin = common / path.relative_to(base)
        if twin.is_file() and twin.read_bytes() == path.read_bytes():
            dead.append(f"{kind}/{path.relative_to(base)}")
if dead:
    sys.exit("variant files identical to common; delete them:\n  " + "\n  ".join(dead))
print("  every override differs from what it shadows")
PY

step "no build debris is in the templates"
# A template directory is a working Cargo project, so running cargo in one
# leaves a target/ behind. It was 711 MB the first time this was noticed, and
# new_game.py had been copying it into every scaffolded repo.
python3 - "$TOOLKIT" <<'PY'
import pathlib, sys
root = pathlib.Path(sys.argv[1]) / "templates"
found = [str(p.relative_to(root)) for name in ("target", "Cargo.lock", "out")
         for p in root.rglob(name)]
if found:
    sys.exit("build debris in templates/:\n  " + "\n  ".join(found))
print("  templates hold source only")
PY

for kind in 2d 3d; do
    check_kind "$kind"
done

if [[ $RUN_CARGO == 1 ]]; then
    printf '\nTEMPLATE ok (shape and build)\n' >&2
else
    printf '\nTEMPLATE ok (shape only; --all to build)\n' >&2
fi
