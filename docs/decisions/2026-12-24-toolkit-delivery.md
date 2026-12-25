---
kind: decision
status: decided
date: 2026-12-24
title: "A game repo gets the toolkit as a submodule, agent content as a plugin, and the image from GHCR"
tags: [tooling, distribution, install, container]
---

# A game repo gets the toolkit as a submodule, agent content as a plugin, and the image from GHCR

**Decision:** three delivery channels, each carrying what it is good at.

The build harness ships as a **git submodule at `.toolkit/`** of `gtosh4/bevy-agent-studio`.
`scripts/install.py` adds it and
writes the wiring; `scripts/new_game.py` scaffolds a repo from `templates/game` and calls the
installer. Agent content ships as a **marketplace plugin** published from this same repository.
The dev container ships as a **GHCR image**, pulled by `scripts/env/dev.sh` instead of built on
every machine.

**Rationale:**

- A game must be able to rebuild an old commit exactly. A submodule records the toolkit SHA in
  the game's own history, so `git clone --recurse-submodules` at any commit gets the harness
  that commit was built with. No other channel does that: a plugin install is per-machine state
  outside the game's history, and its cache path carries a version segment, so a `justfile` or
  a CI job cannot name a stable path.
- Equally, a plugin is the right shape for skills and agents. They are machine-level context,
  they are useful before a game repo exists, and they are what someone wants when they are not
  adopting the harness at all.
- The channels do not overlap: nothing in the plugin is needed to build, and nothing in the
  submodule is needed to think. Shipping both from one repository is what keeps them in step.
- Building the image locally costs about two minutes per machine and makes CI's environment
  merely similar to a developer's. A registry tag makes them the same artifact.

**Verified:** `tests/test_template.sh` runs the whole path end to end and passes in ~4 s:
scaffold a repo, wire it, assert `install.py --check` is clean, re-run the installer and assert
the repo is byte-identical, resolve both skills through their links, launch the MCP server from
the game repo's own `.mcp.json` and confirm it exposes `md_outline`, `md_locate`, `md_grep` and
`md_backlinks`, run the docs gate and the status check, `cargo test --workspace` (3 passed), and
check that every `{{toolkit}}`/`$TOOLKIT` path the template names resolves inside the checkout.

It found three real defects, which is the argument for the test existing: the template shipped a
`.mcp.json` pointing at a path only valid inside the toolkit, re-running the installer over a
linked checkout tried to convert it into a submodule, and the scaffolder's output interleaved
with its child's.

**Notes:** `.mcp.json` is written by the installer, not shipped in the template, so there is one
owner of that file. The installer is idempotent and refuses to overwrite anything it did not
write, reporting it instead. `--link` points `.toolkit` at a local checkout for developing the
toolkit and a game together; re-running never converts that link into a submodule.

Not verified: a real `git submodule add` against the published remote, because nothing is pushed
yet. The submodule path is exercised only through `--link`, which shares every step after the
checkout appears.
