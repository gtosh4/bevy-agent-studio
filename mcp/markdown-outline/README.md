# markdown-outline

A dependency-free MCP server for structural markdown navigation: heading outlines carrying line
ranges, section locate over headings and front matter, section-aware grep, and backlinks. First
party — this repo is its home. It was written for exactly this job and is shared with other
projects from here.

`server.py` is stdlib-only Python, wired for development in `.omp/mcp.json` and for installs in
the root `mcp.json` the plugin manifest ships. The tools carry their own descriptions and the
corpus conventions around them are in `skills/project-docs/SKILL.md`; a skill repeating what the
tool descriptions already say was measured and deleted. It previously lived in
`gtosh4/claude-skills` as a Claude
plugin; that copy is upstream history, not the source of truth.

## Why it sits inside the toolkit

The docs and work conventions are **enforced by the same parser the agent navigates with**:
`scripts/docs/docs_check.py` imports `parse_document` from this file. One parser means a
document that passes the gate is a document the tools see identically; two parsers drift, and
the corpus then satisfies neither.

## Tests

`just docs-test` runs this server's own suite plus the gate's. Run it after any change here: a
change to `parse_document`'s return shape breaks `scripts/docs/docs_check.py`, and that is
exactly what the suite is for.
