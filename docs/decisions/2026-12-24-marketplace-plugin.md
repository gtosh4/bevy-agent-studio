---
kind: decision
status: decided
date: 2026-12-24
title: "The toolkit publishes its agent content as a portable Agent Plugins package"
tags: [tooling, mcp, docs, process, distribution]
---

# The toolkit publishes its agent content as a portable Agent Plugins package

**Decision:** This repository is simultaneously a marketplace and the single plugin it lists.
A root `plugin.json` declares Agent Plugins 1.0.0 (`bevy-agent-studio`, version `0.1.0`) and a root
`mcp.json` launches `mcp/markdown-outline/server.py` as `${PLUGIN_ROOT}/mcp/markdown-outline/server.py`.
`.claude-plugin/plugin.json` carries the same metadata for Claude Code and points its
`mcpServers` at `.claude-plugin/mcp-claude.json`, which spells the same path with
`${CLAUDE_PLUGIN_ROOT}`. The catalog is published byte-identically at
`.omp-plugin/marketplace.json` and `.claude-plugin/marketplace.json` under marketplace name
`gtosh4-plugins`, with the one plugin entry sourced as `"./"`.

**Rationale:**

- The plugin carries only what is portable: skills and the MCP server. The build harness
  (`scripts/`, `container/`, `fixtures/`) is pinned per game as a `.toolkit/` submodule because a
  game must reproduce *its* build, SHA by SHA, while agent guidance should float forward with the
  machine. A plugin cache keyed by version cannot be a submodule, and a submodule cannot be
  installed into every project on a machine; the two halves have opposite update rules.
- Two catalog paths, one file: omp reads `.omp-plugin/marketplace.json` first and falls back to
  `.claude-plugin/marketplace.json`, which is also where Claude Code looks. Publishing both means
  one `owner/repo` string works in either client. The catalog format is identical, so the copies
  carry no divergence risk.
- The portable manifest is used rather than the legacy Claude-only layout because it is the only
  form whose skill and MCP locations are fixed (`skills/<name>/SKILL.md`, root `mcp.json`) and
  whose paths are required to resolve inside the package root. omp routes such packages through
  its `agent-plugins` provider; the legacy `.claude-plugin` manifest stays as the Claude Code
  compatibility shim rather than the primary definition.
- Source `"./"` is correct here because the plugin *is* the repository: a `./plugins/bevy-agent-studio`
  subdirectory would mean a second copy of `skills/` and `mcp/`. The documented hazard of `"./"` is
  that a manifest-declared skill path *replaces* the default `skills/` instead of adding to it, so
  neither manifest declares one and the default `skills/` discovery is what runs.
- `${PLUGIN_ROOT}` and `${CLAUDE_PLUGIN_ROOT}` name the same directory but are expanded by
  different clients, and a portable package expands only `${PLUGIN_ROOT}` and `${PLUGIN_DATA}` —
  so the two cannot share one file. Root `mcp.json` is therefore install-only, and dev-time wiring
  for agents working *on* the toolkit moved to `.omp/mcp.json`, the native-provider file that
  outranks the root fallback. The root `.mcp.json` that held it is gone: one file per job.

**Verified:** All six JSON files parse under `python3 -m json.tool`. A throwaway validator checked:
marketplace and plugin names against the naming rules (ASCII alphanumerics, hyphens, dots, start
and end alphanumeric, ≤64 chars, no `--`/`..`, lowercase for the portable manifest); required
fields (`name`, `owner.name`, `plugins`; `$schema`, `name`); the closed Agent Plugins manifest
field set and `author` sub-fields; `mcp.json` restricted to `$schema` + `mcpServers` with the
closed stdio variant; the `"./"` source resolving to a real directory inside the repo; every
manifest-referenced path existing inside the package root; and both `skills/*/SKILL.md`
frontmatter sets against strict Agent Skills validation — `name` present and equal to the
directory name, `description` present, no extra fields. Both skills passed unchanged.
`just docs-check` passes with this note in the corpus.

**Notes:** The install path itself is unverified — there is no git remote and no omp CLI here, so
`/marketplace add gtosh4/bevy-agent-studio` has never been run. Publishing is what tests it. The
interaction that forced the split: omp's root-fallback MCP provider reads root `mcp.json` ahead of
root `.mcp.json`, so a dev-time config at the latter would be shadowed inside this checkout by a
portable file whose `${PLUGIN_ROOT}` nothing expands there. Moving dev wiring up to the native
provider removes the overlap instead of papering over it. The cwd-relative alternative — a bare
`mcp/markdown-outline/server.py` argument, leaning on the subprocess working directory defaulting
to the plugin root — was rejected: it is unverifiable without a real install, and a wrong guess
breaks every installed copy silently. The package is `MIT OR Apache-2.0`, declared in both
manifests and both catalogs and backed by `LICENSE-MIT` and `LICENSE-APACHE`: a public plugin
with no license grants nobody the right to install it, which would defeat publishing it.
