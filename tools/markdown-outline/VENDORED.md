# Vendored: markdown-outline

`server.py` and `tests/` are a copy of `plugins/markdown-outline` from
<https://github.com/gtosh4/claude-skills>, at commit `6a37699` ("markdown-outline: fix
table-cell links and locate front matter; add md_grep and mention backlinks"), version 1.0.0.
`UPSTREAM-SKILL.md` is that plugin's own `SKILL.md`, kept for its usage guidance.

## Why a copy and not a dependency

The toolkit installs into game repos that must not require a particular Claude plugin
marketplace to be configured, and the docs/work conventions here are **enforced by the same
parser the agent navigates with** (`scripts/docs_check.py` imports `parse_document`). A copy
makes that one parser, one version, with no install step: the server is stdlib-only Python.

## Keeping it current

`just sync-markdown-outline` diffs this copy against the upstream checkout if it is present at
`~/claude-skills/plugins/markdown-outline`. Re-run the vendored tests after any sync:
`just docs-test`. A change to `parse_document`'s return shape breaks `scripts/docs_check.py`,
which is exactly why the tests ship with the copy.
