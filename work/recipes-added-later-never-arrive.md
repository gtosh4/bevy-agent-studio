---
kind: task
status: proposed
track: tooling
stage: prototype
---

# A recipe added to the toolkit never reaches a game scaffolded before it

## Goal

`just site` was added to both templates and to the toolkit in one commit. The first real project
scaffolded from those templates did not get it, and nothing said so: the justfile is copied once
at scaffold time and is then the game's own file, while `install.py` only maintains the `.omp/`
links and `.mcp.json`. The recipe had to be pasted in by hand, and the only reason it was noticed
is that somebody tried to use it.

This is not specific to `site`. Every recipe the toolkit adds from now on has the same shape, and
a game that silently lacks one loses an instrument without ever learning it existed.

## What makes it awkward

The justfile is *meant* to be the game's: a project renames recipes, adds its own, deletes the
greybox ones it does not use. Overwriting it on install would destroy that, and a three-way merge
of a justfile is a patch tool nobody wants to own.

So the honest options are to report rather than to fix, or to change what the template ships:

- `install.py --check` compares the game's recipe names against the template's for its kind, and
  names the ones that are missing. It cannot tell a deliberate deletion from a stale scaffold —
  an ignore list in the game's own config would, at the cost of a file nobody maintains.
- The toolkit's wrapper recipes move into a file the game imports rather than owns, leaving the
  game's justfile for recipes it actually wrote. `just` supports importing, so the mechanism
  exists; the cost is that a project can no longer delete a recipe it has no use for, only shadow
  it, and the one-file index stops being one file.

Neither is obviously right, which is why this is proposed rather than planned.

## Acceptance

A scaffolded game that is missing a recipe the toolkit has added says so, in a check that already
runs, without overwriting a file the game owns. Proven by scaffolding, deleting a recipe, and
seeing the check name it — and by a project that deliberately removed one not being nagged forever.

A decision note recording why the other option was rejected closes this just as well, if the
answer turns out to be that a game owning its justfile is worth the drift.
