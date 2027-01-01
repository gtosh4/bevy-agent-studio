---
kind: decision
status: decided
date: 2026-12-31
title: "Markdown stays the source; the site is generated as the reading surface"
tags: [docs, process, tooling]
---

# Markdown stays the source; the site is generated as the reading surface

**Context:** The corpus is Markdown because four tools depend on it being Markdown: `docs_check.py`
validates its front matter, `md_grep` and `md_locate` search it, an agent edits it with no
toolchain at all, and a reviewer reads a diff of it line by line. None of that survives a corpus
authored in HTML.

But Markdown is a poor surface for a person *weighing* something. It needs a viewer to look like
anything, it has no spelling for a diagram, and it cannot tell a reader that four other decisions
touch the same part of the system. Those are exactly the needs a decision note has, and the need
is sharpest at the moment the note matters most: when someone is about to change what it decided.

**Decision:** `scripts/docs/site.py` generates a static site from the corpus. Markdown remains the
only authored form. The site adds the reading affordances Markdown lacks and nothing else.

:::columns
:::column The corpus keeps
- one parser, shared with `md_outline`
- `git diff` that a human reads
- grep, and an agent editing with no tools
- the gate that already validates it
:::
:::column The site adds
- diagrams, captures, side-by-side tradeoffs
- which decisions share an area with this one
- where the project sits on the stage ladder
- typography, anchors, a table of contents
:::
:::

## The generator refuses rather than guesses

A site generator that renders what it recognises and drops the rest produces a page quietly
missing a paragraph, and the reader has no way to tell. So the renderer covers a measured subset
of Markdown -- the census of what this corpus actually uses -- and anything outside it raises with
a file and a line. `--check` renders every page and writes nothing, which makes the build a gate:

```bash
just site-check     # 74 pages render, or a file:line that does not
just site           # build into site/
just site --serve 8000
```

A dead link to a corpus document is one of the things it refuses. That check did not exist before:
`docs_check.py` validates the corpus's own citation form, a heading named alongside the file that
owns it, and a plain Markdown link to a file that is not there was nobody's job.

Raw HTML does not pass through, which is the one restriction a human author will notice. The
reason is that the corpus is edited by agents, and one unbalanced `<div>` silently swallows the
rest of a page with no gate able to see it. The escape hatch is an `svg` fence: self-contained,
scriptless, and readable with no network.

## Why derived pages are the part worth writing

Markdown-to-HTML is a commodity; mdBook and Zola do it well. What no general generator can produce
is this corpus's own structure, and that is the half of the code that earns its place:

| View | Derived from | Answers |
|---|---|---|
| Decided nearby | shared `tags` | what else to read before changing this |
| Tag pages | `tags` across 21 decisions | where the design weight sits |
| Stage ladder | `stage` in `.docs-check.json` | how much reversibility is left |
| Work board | `status`, `stage`, `track` | what is actually in flight |
| Ceilings | `budgets.toml` and the live measure | what is at its limit right now |

**Decided nearby is an approximation and is labelled as one on the page.** Shared tags mean two
decisions are about the same part of the system. That is a reason to read the other one; it is not
a dependency edge, and presenting it as one would be a graph that looks authoritative and is not.

:::insight A reference graph was measured before it was built, and then not built
The obvious picture for "downstream implications" is a node-and-edge graph of documents citing
documents. Across the 33 documents in this corpus there are **two** such edges. A force-directed
rendering of two edges is a picture of nothing, dressed as insight. The measurement is four lines
of script and is cheap to repeat when the corpus grows.
:::

## What is deliberately not on the site

Skills and agent definitions. They are prompts, loaded by a model, and a styled copy of one is a
second place it appears to live. The site is for material a person reads to decide something.

## Costs taken on purpose

:::warning Mermaid is the one thing that needs the network
`svg` fences are inlined and work forever offline. `mermaid` fences are rendered by the reader's
browser from a CDN module, and when it is unreachable the diagram stays on the page as its own
source -- degraded, never wrong. Vendoring the renderer would cost about 2.5 MB committed to a
toolkit whose whole argument is resisting weight, to remove a dependency from a page that is
already being read in a browser.
:::

The generated directory is not committed, for the same reason no other build output here is. The
site is rebuilt from the corpus in a second, and a committed copy is a second source of truth that
is wrong between the edit and the rebuild.

Nothing publishes it. Pages, a workflow and a URL are a separate decision with an audience
question attached, and `--serve` answers the local need that exists today.
