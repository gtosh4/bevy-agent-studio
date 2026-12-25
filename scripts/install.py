#!/usr/bin/env python3
"""Wire the bevy-agent-studio toolkit into a game repository.

    scripts/install.py [TARGET] [--url URL] [--ref REF] [--link PATH] [--check]

The toolkit arrives as a git submodule at `.toolkit/`, which is what pins it: the
game repo's own history records the toolkit SHA it builds against, and CI gets
that exact tree with `git clone --recurse-submodules`. Agent content is then
exposed to the harness through `.omp/` symlinks into that checkout, so skills and
agents track the submodule instead of being copied and going stale.

Re-running is safe and is how a repo picks up new skills after bumping the
submodule: existing wiring is reconciled, never duplicated. A file the user wrote
is left alone and reported rather than overwritten.

`--check` verifies the wiring and changes nothing, which is what a game repo's CI
runs to catch a half-finished install.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_URL = "https://github.com/gtosh4/bevy-agent-studio.git"
TOOLKIT_DIR = ".toolkit"
MCP_SERVER = "markdown-outline"
# Marks files this script generated, so a later run may rewrite them while a
# file the user took ownership of is left untouched.
GENERATED_KEY = "x-generated-by"
GENERATED_VAL = "bevy-agent-studio scripts/install.py"


class Problem(Exception):
    """A condition the user has to resolve; reported without a traceback."""


def run(args: list[str], cwd: Path, capture: bool = False) -> str:
    proc = subprocess.run(
        args, cwd=cwd, text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or "").strip() if capture else ""
        raise Problem(f"`{' '.join(args)}` failed in {cwd}" + (f": {detail}" if detail else ""))
    return (proc.stdout or "") if capture else ""


def git_root(target: Path) -> Path:
    try:
        out = run(["git", "rev-parse", "--show-toplevel"], target, capture=True)
    except Problem:
        raise Problem(
            f"{target} is not a git repository. The toolkit is pinned by a submodule, so the "
            f"game repo needs a git history first: `git init && git commit --allow-empty -m init`."
        )
    return Path(out.strip())


def ensure_toolkit(repo: Path, url: str, ref: str | None, link: Path | None,
                   report: list[str]) -> None:
    """Put a toolkit checkout at repo/.toolkit, as a symlink or a submodule."""
    dest = repo / TOOLKIT_DIR

    if dest.is_symlink() and link is None:
        # Already a local checkout. Re-running must not silently convert it into
        # a submodule: the link is how someone develops the toolkit and a game
        # together, and replacing it would discard their uncommitted toolkit work.
        report.append(f"  = {TOOLKIT_DIR} -> {dest.resolve()} (symlink, left as is)")
        return

    if link is not None:
        # A local checkout, for developing the toolkit and a game side by side.
        # Deliberately not a submodule: this points at a working tree whose SHA
        # is not meaningful to pin, and it must never be committed as one.
        resolved = link.resolve()
        if not (resolved / "scripts" / "env" / "dev.sh").is_file():
            raise Problem(f"{resolved} does not look like a toolkit checkout (no scripts/env/dev.sh)")
        if dest.is_symlink():
            if dest.resolve() == resolved:
                report.append(f"  = {TOOLKIT_DIR} -> {resolved} (already linked)")
                return
            dest.unlink()
        elif dest.exists():
            raise Problem(f"{dest} exists and is not a symlink; remove it or drop --link")
        dest.symlink_to(resolved)
        report.append(f"  + {TOOLKIT_DIR} -> {resolved} (symlink, not committed)")
        return

    if (dest / ".git").exists() or (dest / "scripts").is_dir():
        run(["git", "submodule", "update", "--init", "--recursive", TOOLKIT_DIR], repo)
        if ref:
            run(["git", "fetch", "origin", ref], dest)
            run(["git", "checkout", "--detach", "FETCH_HEAD"], dest)
            report.append(f"  = {TOOLKIT_DIR} updated to {ref}")
        else:
            report.append(f"  = {TOOLKIT_DIR} submodule already present, updated")
        return

    if dest.exists() and any(dest.iterdir()):
        raise Problem(f"{dest} exists and is not empty, but is not a submodule either")

    cmd = ["git", "submodule", "add"]
    if ref:
        cmd += ["-b", ref]
    cmd += ["--name", "toolkit", "--", url, TOOLKIT_DIR]
    run(cmd, repo)
    report.append(f"  + {TOOLKIT_DIR} submodule from {url}" + (f" @ {ref}" if ref else ""))


def write_mcp_json(repo: Path, report: list[str]) -> None:
    """Point the repo's MCP config at the toolkit's markdown-outline server.

    The path is relative to the repo root because that is the working directory
    an MCP client launches a stdio server from, and a relative path keeps the
    file identical on every machine and inside the container.
    """
    path = repo / ".mcp.json"
    entry = {
        "type": "stdio",
        "command": "python3",
        "args": [f"{TOOLKIT_DIR}/mcp/{MCP_SERVER}/server.py"],
    }

    if path.exists():
        try:
            doc = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            raise Problem(f".mcp.json is not valid JSON ({exc}); fix or remove it and re-run")
        servers = doc.setdefault("mcpServers", {})
        if servers.get(MCP_SERVER) == entry:
            report.append("  = .mcp.json already points at the toolkit server")
            return
        if MCP_SERVER in servers and doc.get(GENERATED_KEY) != GENERATED_VAL:
            report.append(f"  ! .mcp.json defines '{MCP_SERVER}' differently; left as is")
            return
        servers[MCP_SERVER] = entry
        verb = "updated"
    else:
        doc = {GENERATED_KEY: GENERATED_VAL, "mcpServers": {MCP_SERVER: entry}}
        verb = "wrote"

    path.write_text(json.dumps(doc, indent=2) + "\n")
    report.append(f"  + .mcp.json {verb} ({MCP_SERVER})")


def link_agent_content(repo: Path, report: list[str]) -> None:
    """Expose the toolkit's skills and agents through the repo's own `.omp/`.

    Discovery is not recursive and does not follow a configured search path, so
    each skill directory and agent file gets its own symlink. Symlinks rather
    than copies mean bumping the submodule updates the content, and a game's own
    skills sit alongside without collision.
    """
    for kind, pattern, is_dir in (("skills", "*/SKILL.md", True), ("agents", "*.md", False)):
        src_root = repo / TOOLKIT_DIR / kind
        if not src_root.is_dir():
            continue
        sources = sorted(
            (p.parent if is_dir else p) for p in src_root.glob(pattern)
        )
        if not sources:
            continue
        dst_root = repo / ".omp" / kind
        dst_root.mkdir(parents=True, exist_ok=True)

        for src in sources:
            dst = dst_root / src.name
            # Relative so the link survives the repo being moved or cloned
            # somewhere else, and so it resolves identically inside the container.
            rel = Path(os.path.relpath(src, dst_root))
            if dst.is_symlink():
                if Path(os.readlink(dst)) == rel:
                    continue
                dst.unlink()
            elif dst.exists():
                report.append(f"  ! .omp/{kind}/{src.name} exists and is not a link; left as is")
                continue
            dst.symlink_to(rel, target_is_directory=is_dir)
            report.append(f"  + .omp/{kind}/{src.name}")


def install_bevy_hook(repo: Path, report: list[str]) -> None:
    """Reject Bevy identifiers that the engine has renamed away, at commit time.

    A rename is what a compiler handles worst: it reports an unknown name and
    says nothing about the replacement. The hook names it, which is the whole
    value, so it is wired up as part of installing rather than left as a step
    someone has to find.
    """
    facts_py = repo / TOOLKIT_DIR / "scripts" / "bevy" / "facts.py"
    if not facts_py.is_file():
        return
    # The instrument installs its own hook, so the chaining rules live in one
    # place: `git init` copies the user's hook template, so finding an
    # unrelated pre-commit hook here is normal rather than exceptional.
    spec = importlib.util.spec_from_file_location("bevy_facts", facts_py)
    facts = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = facts
    spec.loader.exec_module(facts)
    try:
        _, how = facts.install_hook(repo, f"{TOOLKIT_DIR}/scripts/bevy/facts.py")
    except facts.Problem as exc:
        report.append(f"  ! pre-commit hook not installed: {exc}")
        return
    report.append(f"  + .git/hooks/pre-commit {how} (bevy rename check)")


def check(repo: Path) -> tuple[list[str], list[str]]:
    """Problems that make the wiring incomplete, and notes that do not.

    The split exists because "the repo has its own copy of this agent" is a
    supported state, not a fault: the install reports it and leaves the file
    alone, so the check must not then call the install unfinished.
    """
    bad: list[str] = []
    notes: list[str] = []
    toolkit = repo / TOOLKIT_DIR

    if not (toolkit / "scripts" / "env" / "dev.sh").is_file():
        bad.append(
            f"{TOOLKIT_DIR}/scripts/env/dev.sh is missing — the submodule is not checked out "
            f"(`git submodule update --init`)"
        )
        return bad, notes  # Everything below is about content inside that checkout.

    mcp = repo / ".mcp.json"
    want = [f"{TOOLKIT_DIR}/mcp/{MCP_SERVER}/server.py"]
    if not mcp.is_file():
        bad.append(".mcp.json is missing")
    else:
        try:
            doc = json.loads(mcp.read_text())
        except json.JSONDecodeError as exc:
            bad.append(f".mcp.json is not valid JSON: {exc}")
            doc = {}
        entry = doc.get("mcpServers", {}).get(MCP_SERVER)
        if entry is None:
            bad.append(f".mcp.json does not define the '{MCP_SERVER}' server")
        elif entry.get("args") != want:
            bad.append(f".mcp.json '{MCP_SERVER}' args are {entry.get('args')!r}, expected {want!r}")

    for kind, pattern, is_dir in (("skills", "*/SKILL.md", True), ("agents", "*.md", False)):
        src_root = toolkit / kind
        if not src_root.is_dir():
            continue
        for p in sorted(src_root.glob(pattern)):
            src = p.parent if is_dir else p
            dst = repo / ".omp" / kind / src.name
            if not dst.exists():
                bad.append(f".omp/{kind}/{src.name} is missing (re-run scripts/install.py)")
            elif not dst.is_symlink():
                # The install reports this one and leaves it alone, so failing
                # the check on it would make a correctly installed repo
                # permanently red for a file the user owns and meant to keep.
                # A game overriding a toolkit agent is a supported outcome.
                notes.append(f".omp/{kind}/{src.name} is the repo's own file, shadowing the toolkit's")
            elif dst.resolve() != src.resolve():
                bad.append(f".omp/{kind}/{src.name} points at {dst.resolve()}, expected {src}")
    return bad, notes


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?", default=".", help="game repository (default: cwd)")
    ap.add_argument("--url", default=DEFAULT_URL, help="toolkit repository URL")
    ap.add_argument("--ref", help="branch or tag to pin the submodule to")
    ap.add_argument("--link", type=Path,
                    help="symlink a local toolkit checkout instead of adding a submodule")
    ap.add_argument("--check", action="store_true",
                    help="verify the wiring and exit non-zero if it is incomplete")
    args = ap.parse_args(argv)

    target = Path(args.target).resolve()
    if not target.is_dir():
        raise Problem(f"{target} does not exist")

    if args.check:
        repo = target if (target / TOOLKIT_DIR).exists() else git_root(target)
        problems, notes = check(repo)
        for note in notes:
            print(f"install: {note}")
        for p in problems:
            print(f"install: {p}", file=sys.stderr)
        if problems:
            return 1
        print(f"install: {repo} is wired to the toolkit")
        return 0

    repo = git_root(target)
    report: list[str] = []
    ensure_toolkit(repo, args.url, args.ref, args.link, report)
    write_mcp_json(repo, report)
    link_agent_content(repo, report)
    install_bevy_hook(repo, report)

    print(f"install: wired {repo}")
    for line in report:
        print(line)
    if (repo / TOOLKIT_DIR).is_symlink():
        # There is no pin to commit in this mode, and saying so matters: the
        # advice to commit a submodule would send someone looking for one.
        print(
            f"install: {TOOLKIT_DIR} is a local symlink, so nothing pins it — ignore the path and "
            "commit .mcp.json; re-run without --link for a clone-able submodule"
        )
    else:
        print("install: commit the submodule and .mcp.json; `.omp/` links are regenerated by re-running")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as exc:
        print(f"install: {exc}", file=sys.stderr)
        sys.exit(2)
