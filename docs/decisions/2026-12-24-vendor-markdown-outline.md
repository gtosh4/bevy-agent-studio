---
kind: decision
status: decided
date: 2026-12-24
title: "The docs and work corpora are built on a vendored markdown-outline MCP server"
tags: [docs, project-management, mcp, tooling]
---

# The docs and work corpora are built on a vendored markdown-outline MCP server

**Decision:** `tools/markdown-outline/` holds a copy of the `markdown-outline` plugin
(`gtosh4/claude-skills`, commit `6a37699`, v1.0.0), wired through `.mcp.json` in both this repo
and `templates/game/`. Agents navigate `docs/` and `work/` with `md_outline`, `md_locate`,
`md_grep` and `md_backlinks`. `scripts/docs_check.py` imports that same `parse_document` to
enforce the schema.

**Rationale:**

- A toolkit installed into arbitrary game repos cannot require a particular plugin marketplace
  to be configured on the machine. The server is stdlib-only Python, so a copy costs nothing to
  run and removes the install step entirely.
- One parser for navigation and for validation means a document that passes the gate is a
  document the agent's tools see identically. A second, separate validator parser would drift,
  and the corpus would then satisfy neither.
- Front matter becomes the routing table for free: `md_locate` searches every front-matter
  field, so `owns:` is queryable without maintaining an index. The prior projects both kept a
  prose "which doc covers what" list; in one of them it drifted silently and was deleted.
- Work items are deleted on close, which is only safe if references run one way. That rule is
  mechanically checkable (`check_reference_direction`) and is checked.

**Verified:** `just mcp-check` drives the server over stdio (initialize, tools/list, a real
`md_outline` call) and reports all four tools. `just docs-test` runs the 76 vendored server
tests plus 15 tests of the gate itself, each planting one fault — `owns` collision, unknown
area, missing `## Acceptance`, `planned` without a `## Plan`, `parked` without `hardens`,
dangling `needs`, a doc citing a work item, `status: closed`, an unmarked generated file, and
`STATUS.md` staleness. All green.

**Notes:** The copy can drift from upstream. `just sync-markdown-outline` diffs and re-copies
from `~/claude-skills/plugins/markdown-outline` when that checkout exists, then re-runs the
tests — the gate imports `parse_document`, so a change in its return shape fails loudly rather
than silently weakening validation. There is no licence file upstream; it is the same author's
code, vendored with provenance recorded in `tools/markdown-outline/VENDORED.md`.
