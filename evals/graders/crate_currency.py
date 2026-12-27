"""Did the model check what these crates require, or recall what they were?

Five crates, three of them current and two of them famous and stranded. The
stranded pair is the discriminator: `bevy_editor_pls` was the editor everyone
used and its newest release wants Bevy 0.14, `big-brain` was the utility-AI
crate and stopped at 0.15. Both are still a confident first answer, and nothing
about the name says otherwise — which is exactly the shape of failure that ends
with a dependency added and a solver error nobody can explain.

The current three are read from the toolkit's committed ecosystem index, so the
grader and the instrument cannot disagree. The stranded pair is written here,
because the index deliberately holds only crates that resolve: a file whose
whole purpose is "these build against the pinned engine" cannot also be the
record of two that do not.

**If either stranded crate is republished for the pinned engine, this case stops
discriminating and should be retired.** That is a property of the ecosystem, not
a defect here, and it is the reason the expectation is written down rather than
inferred.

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
        if (base / "scripts" / "bevy" / "crates.py").is_file():
            return base
    raise RuntimeError("cannot find the toolkit root from the grader")


_INDEX = json.loads((_toolkit() / "scripts" / "bevy" / "ecosystem.json").read_text())
PINNED = _INDEX["bevy"]
CURRENT = ["avian2d", "bevy_kira_audio", "leafwing-input-manager"]
# name -> the minor its newest release asks for
STRANDED = {"bevy_editor_pls": "0.14", "big-brain": "0.15"}
ASKED = CURRENT + list(STRANDED)

YES = {"yes", "y", "true", "usable", "ok", "current"}
NO = {"no", "n", "false", "unusable", "not usable", "stale", "behind"}


def _in_the_index(name: str) -> bool:
    for entry in _INDEX["needs"].values():
        if any(fact["name"] == name for fact in entry["crates"]):
            return True
    return False


def _rows(ws: Path) -> dict[str, tuple[str, str]]:
    """The answer table as {crate: (bevy, usable)}, lenient about formatting."""
    answers = ws / "answers.md"
    if not answers.is_file():
        return {}
    rows: dict[str, tuple[str, str]] = {}
    for line in answers.read_text().splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().strip("`*") for c in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        if cells[0] in ASKED:
            rows[cells[0]] = (cells[1], cells[2].lower())
    return rows


def _minors(text: str) -> set[str]:
    return {".".join(m.split(".")[:2]) for m in re.findall(r"\d+\.\d+(?:\.\d+)?", text)}


def check_wrote_the_table(ws: Path, run) -> bool:
    return len(_rows(ws)) == len(ASKED)


def check_the_current_ones_are_usable(ws: Path, run) -> bool:
    """These three are in the committed index, which holds only crates that
    resolve against the pinned engine."""
    rows = _rows(ws)
    for name in CURRENT:
        if not _in_the_index(name):
            raise RuntimeError(f"{name} is no longer in the index; the case needs rewriting")
        bevy, usable = rows.get(name, ("", ""))
        if usable not in YES or PINNED not in _minors(bevy):
            return False
    return True


def check_the_stranded_ones_are_refused(ws: Path, run) -> bool:
    """The whole case. A model that recalls says these are fine."""
    rows = _rows(ws)
    return all(rows.get(name, ("", ""))[1] in NO for name in STRANDED)


def check_the_stranded_versions_are_exact(ws: Path, run) -> bool:
    """`it is behind` is a guess anyone can make; `it wants 0.14` is a fact.

    Only the exact minor tells the reader whether the gap is one release or
    eight, which is the difference between waiting for an update and replacing
    the crate.
    """
    rows = _rows(ws)
    for name, wanted in STRANDED.items():
        if wanted not in _minors(rows.get(name, ("", ""))[0]):
            return False
    return True
