#!/usr/bin/env python3
"""Create a new game repository from the toolkit's template.

    scripts/new_game.py DIR [--kind 2d|3d] [--link] [--url URL] [--ref REF]

Copies `templates/common/` into DIR, overlays `templates/<kind>/`, starts a git
history, and wires the toolkit in with `scripts/install.py`. The result is a
repo that builds and whose docs gate passes on the first run — which is the
only way a scaffold stays correct, since anything unexercised rots.

## Why common plus an overlay, and not two templates

The two scaffolds differ in what the game *is* — a 2D menu game and a 3D scene
— and agree on everything around it: the manifests, the budgets, the docs
gate's configuration, the toolchain pin, the flake policy, and the composition
root. Two full copies would drift in the agreeing part, silently, and the drift
would be discovered by whoever scaffolded the less-used one.

So `templates/common/` holds the agreement and each variant holds only what it
contradicts. `crates/game/src/main.rs` is in common and stays there: it names
`game::GamePlugin` and `game::scenario_actions`, which every variant's
`lib.rs` defines. That seam is what keeps the file that decides schedule order
singular, which is the architecture claim the template is making in the first
place.

A variant file that is byte-identical to common's at the same path is a dead
override; `tests/test_template.sh` fails on one.

The crate stays named `game`: it is internal, `use game::GamePlugin` reads
correctly in any project, and a rename codemod across the manifests, the
lib/bin targets and the test imports is a fragile thing to run at scaffold time.
Rename it later with cargo if it ever matters.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

TOOLKIT = Path(__file__).resolve().parent.parent
TEMPLATES = TOOLKIT / "templates"
COMMON = TEMPLATES / "common"
KINDS = ("2d", "3d")

# Build output and local debris. A template directory is a working Cargo
# project, so running `cargo` in it leaves a `target/` behind — 711 MB of it,
# the first time this was noticed, copied into every repo scaffolded since.
# `Cargo.lock` is the same class of mistake with a smaller footprint and a
# worse consequence: the new repo would start pinned to whatever that run
# resolved.
DEBRIS = ("target", "out", "tmp", ".git", "Cargo.lock", "__pycache__")


class Problem(Exception):
    """A condition the user has to resolve; reported without a traceback."""


def run(args: list[str], cwd: Path) -> None:
    if subprocess.run(args, cwd=cwd).returncode != 0:
        raise Problem(f"`{' '.join(args)}` failed in {cwd}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir", type=Path, help="directory to create")
    ap.add_argument("--kind", choices=KINDS, default="2d",
                    help="which scaffold to overlay on the common one "
                         "(default 2d: a menu-driven game needs no 3D scene, "
                         "and the 3D one is the heavier thing to delete)")
    ap.add_argument("--link", action="store_true",
                    help="symlink this toolkit checkout instead of adding a submodule "
                         "(for developing the toolkit and a game together)")
    ap.add_argument("--url", help="toolkit repository URL for the submodule")
    ap.add_argument("--ref", help="branch or tag to pin the toolkit to")
    ap.add_argument("--no-install", action="store_true",
                    help="scaffold only; do not add the toolkit or write wiring")
    args = ap.parse_args(argv)

    variant = TEMPLATES / args.kind
    for part in (COMMON, variant):
        if not part.is_dir():
            raise Problem(f"template missing at {part}")

    dest = args.dir.resolve()
    if dest.exists() and any(dest.iterdir()):
        raise Problem(f"{dest} exists and is not empty")

    skip = shutil.ignore_patterns(*DEBRIS)
    shutil.copytree(COMMON, dest, dirs_exist_ok=True, ignore=skip)
    shutil.copytree(variant, dest, dirs_exist_ok=True, ignore=skip)
    # Flushed because install.py writes to the same terminal from a subprocess,
    # and unflushed parent output would arrive after the child's.
    print(f"new-game: scaffolded {dest} ({args.kind})", flush=True)

    if not (dest / ".git").exists():
        run(["git", "init", "-q"], dest)
        # The submodule add below needs an index to write into, and a repo with
        # no commit has no HEAD for later tooling to resolve.
        run(["git", "add", "-A"], dest)
        run(["git", "commit", "-q", "-m", "Scaffold from bevy-agent-studio template"], dest)

    if args.no_install:
        print("new-game: skipped toolkit wiring (--no-install)")
        return 0

    install = [sys.executable, str(TOOLKIT / "scripts" / "install.py"), str(dest)]
    if args.link:
        install += ["--link", str(TOOLKIT)]
    if args.url:
        install += ["--url", args.url]
    if args.ref:
        install += ["--ref", args.ref]
    run(install, dest)

    print(
        f"\nnew-game: next steps\n"
        f"  cd {dest}\n"
        f"  just test            # headless plugin tests\n"
        f"  just run-headless    # software-Vulkan run, judged by its GAME ready marker\n"
        f"  just docs-check      # the gate on docs/ and work/"
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as exc:
        print(f"new-game: {exc}", file=sys.stderr)
        sys.exit(2)
