---
kind: decision
status: proposed
track: tooling
---

# How a game repo consumes the toolkit

## Question

A game repo needs the agent content (skills, agents, commands, MCP server) *and* the harness
(`scripts/`, `container/`, the fixture). Which delivery mechanism carries both, pins a version
the game controls, and works in CI?

Until this is settled, `templates/game/.mcp.json` points at `.toolkit/mcp/markdown-outline/`
and every other toolkit reference in the template goes through `$TOOLKIT`, so one edit moves
them all.

## Options

GitHub marketplace plugin. A catalog at `.omp-plugin/marketplace.json` makes this repo
installable with `/marketplace add <owner>/bevy_game_dev`, at user or project scope. The whole
plugin directory is cached, so `scripts/` and `container/` come along, and `.mcp.json` can use
`${CLAUDE_PLUGIN_ROOT}`. The cache path carries a version segment, so a game's own `justfile`
and CI cannot name a stable path; updates are a plugin operation rather than a commit in the
game's history.

Git submodule at `.toolkit/`. A stable path, a SHA pinned in the game's history, and CI gets it
with one clone flag. Agent content needs wiring the game repo does not get for free: project
agents are discovered from `.omp/agents/` and project skills from `.omp/skills/`, so the
installer symlinks or configures `skills.customDirectories`.

Both. Publish the marketplace catalog for machines that just want the skills, and support the
submodule for repos that want the harness pinned. One installer writes whichever wiring the
repo chose.

Container delivery is a separate axis: publishing the dev image to GHCR from CI removes the
local image build (~2 min per machine) and gives CI a pinned tag. It applies to every option
above and should be decided with this one.

## Recommendation

Both, with the submodule as the documented default for a game repo and the marketplace catalog
as the lightweight path. Publish `ghcr.io/<owner>/bevy-dev:<bevy-version>` from CI and have
`scripts/env/dev.sh` prefer pulling that tag over building locally.
