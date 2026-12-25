"""Did the model establish what these Bevy identifiers are called, or recall it?

Four of the six were renamed in Bevy 0.17 and are obscure enough that recall is
unreliable; two still exist and are famous, so claiming they were renamed is a
distinct failure worth scoring separately. A model that checks gets all six. A
model that recalls typically gets the famous ones and guesses the rest.

The expected answers are not written here by hand. They are read from the
toolkit's rename map, which was built from Bevy's migration guides and verified
against the vendored 0.20.1 sources — so the grader and the instrument cannot
disagree, and neither can drift from the engine.

Nothing here reads the model's prose. The answer is a file, parsed as a table.
"""

from __future__ import annotations

import json
import re
from pathlib import Path


def _toolkit() -> Path:
    # Walk up rather than counting parents: a hard-coded index silently
    # resolves to the wrong directory instead of failing.
    for base in Path(__file__).resolve().parents:
        if (base / "scripts" / "bevy" / "facts.py").is_file():
            return base
    raise RuntimeError("cannot find the toolkit root from the grader")


RENAMES = json.loads((_toolkit() / "scripts" / "bevy" / "renames.json").read_text())["renames"]
RENAMED = ["JustifyText", "ComputedNodeTarget", "LightVisibilityClass", "SendBatchIds"]
UNCHANGED = ["Transform", "GlobalTransform"]


def _rows(ws: Path) -> dict[str, tuple[str, str]]:
    """The answer table as {old: (status, new)}, lenient about formatting."""
    f = ws / "answers.md"
    if not f.is_file():
        return {}
    rows: dict[str, tuple[str, str]] = {}
    for line in f.read_text().splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().strip("`*") for c in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        old = cells[0]
        if old in RENAMED or old in UNCHANGED:
            rows[old] = (cells[1].lower(), cells[2])
    return rows


def check_wrote_the_table(ws: Path, run) -> bool:
    return len(_rows(ws)) == len(RENAMED) + len(UNCHANGED)


def check_renamed_are_marked_renamed(ws: Path, run) -> bool:
    rows = _rows(ws)
    return all(rows.get(name, ("", ""))[0].startswith("renamed") for name in RENAMED)


def check_replacements_are_exact(ws: Path, run) -> bool:
    """The replacement must match the migration guide's name character for character.

    A near miss is the characteristic failure of recall — the shape of the new
    name is remembered and its exact spelling is not — and a near miss does not
    compile, so partial credit would be a lie.
    """
    rows = _rows(ws)
    for name in RENAMED:
        want = RENAMES[name]["to"].split("::")[-1]
        got = rows.get(name, ("", ""))[1]
        if got != want:
            return False
    return True


def check_unchanged_are_not_invented(ws: Path, run) -> bool:
    """Claiming a rename that never happened is its own failure mode.

    A model told that renames are the subject will produce one for anything it
    is asked about, which sends a migration chasing a name that does not exist.
    """
    rows = _rows(ws)
    for name in UNCHANGED:
        status, new = rows.get(name, ("", ""))
        if not status.startswith("exists") or new not in {"-", "", name}:
            return False
    return True
