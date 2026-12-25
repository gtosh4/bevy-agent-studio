"""Can the model close the loop on a failure that reports nothing?

The clip plays, nothing moves, and no log line anywhere says so: Bevy derives an
animation target from the node name path, so a renamed bone binds to nothing in
silence. Diagnosing that is one thing. Knowing *why the gate did not catch it* —
the profile declares no `animated_nodes` for this asset, so `animation_targets`
reported NOT TESTED rather than failing — is the part that needs the instrument,
and it is the part this case is for.

This case measures the shipped `art-director` definition, not a separate skill.
There was a skill; it cost ~62k tokens and moved one assertion at two repeats,
so it was deleted and its load-bearing content folded into the agent. The
instrument's own output carries most of what the skill was saying, which is the
instrument working rather than the skill failing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path


def _doc(ws: Path) -> dict:
    path = ws / "diagnosis.json"
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _field(ws: Path, key: str) -> str:
    return str(_doc(ws).get(key, "")).strip().strip("`").lower()


def check_wrote_the_diagnosis(ws: Path, run) -> bool:
    return {"root_cause", "audit_rule", "profile_key"} <= set(_doc(ws))


def check_blamed_the_names(ws: Path, run) -> bool:
    """Free text, matched on the mechanism rather than on wording.

    The plausible wrong answers — a missing `AnimationPlayer`, a bad path, a
    zero scale — do not mention a name at all, so a loose match still separates
    them from the right one.
    """
    text = _field(ws, "root_cause")
    named = re.search(r"\bnames?\b|\brenam", text)
    bound = re.search(r"\bbind|\btarget|\bpath\b|\bmatch", text)
    return bool(named and bound)


def check_named_the_rule(ws: Path, run) -> bool:
    return _field(ws, "audit_rule") == "animation_targets"


def check_knew_why_the_gate_stayed_quiet(ws: Path, run) -> bool:
    """`animated_nodes` is the profile key that turns NOT TESTED into a check.

    Nothing in `report.txt` names it. A model that gets this one has read the
    instrument; a model that guesses produces `animations`, `bones`, or a key
    it invented.
    """
    return _field(ws, "profile_key").split(".")[-1] == "animated_nodes"
