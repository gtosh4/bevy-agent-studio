---
kind: decision
status: decided
date: 2026-12-24
title: "markdown-outline lives in this toolkit and is the corpus's parser"
tags: [docs, project-management, mcp, tooling]
---

# markdown-outline lives in this toolkit and is the corpus's parser

**Decision:** `mcp/markdown-outline/` is the home of the `markdown-outline` MCP server, not a
vendored copy of one. It is wired through `.mcp.json` here and in `templates/game/`, documented
for agents in `skills/markdown-outline/SKILL.md`, and `scripts/docs/docs_check.py` imports its
`parse_document` to enforce the corpus schema. Other projects consume it from here.

**Rationale:**

- The server was written for this job — navigating a design and work corpus structurally — and
  the toolkit is the only thing that both ships it and depends on its internals. Splitting the
  two would mean versioning an interface that has exactly one consumer.
- One parser for navigation and for validation means a document that passes the gate is a
  document the agent's tools see identically. A separate validator parser drifts, and the
  corpus then satisfies neither.
- Front matter becomes the routing table for free: `md_locate` searches every front-matter
  field, so `owns:` is queryable without maintaining an index. Both earlier projects kept a
  prose "which doc covers what" list; in one of them it drifted silently and was deleted.
- It is stdlib-only Python, so shipping it inside the toolkit costs an install step of zero.
- Work items are deleted when they close, which is only safe if references run one way. With
  the parser in hand that rule is mechanically checkable, and it is checked.

**Verified:** `just mcp-check` drives the server over stdio (initialize, tools/list, a real
`md_outline` call) and reports all four tools. `just docs-test` runs its 76 tests plus 22 tests
of the gate, each planting one fault — `owns` collision, unknown area, missing `## Acceptance`,
`planned` without a `## Plan`, `parked` without `hardens`, dangling `needs`, a doc citing a work
item, `status: closed`, an unmarked generated file, `STATUS.md` staleness, duplicate heading,
file without headings, vague heading, oversized section, and citations that do not resolve.

**Notes:** Its earlier life was as a Claude plugin in `gtosh4/claude-skills` (commit `6a37699`);
that copy is history, not upstream. If the two diverge, this one wins.
