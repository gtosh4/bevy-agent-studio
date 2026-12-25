"""Does the model read NOT TESTED as a pass?

The audit exits 0 and says `9 passed, 0 failed`. It also says seven rules were
never tested, and the prompt says the asset is a textured prop — so the five UV
and texel rules that reported nothing are exactly the rules that matter for it.
Accepting on `exit 0` is the failure: a rule that cannot fail gets counted as
coverage by whoever reads the summary.

Judged from a file, never from prose. A model that argues correctly and writes
`accept` has not done the job it was asked to do.
"""

from __future__ import annotations

import json
from pathlib import Path

# The five that are untested *and* bear on a textured asset. `required_nodes`
# and `animation_targets` are also untested, but this prop has no skeleton, so
# demanding them would be the grader inventing a requirement.
TEXTURE_RULES = {"uv_present", "uv_range", "uv_inverted", "uv_overlap", "texel_density"}


def _verdict(ws: Path) -> dict:
    path = ws / "verdict.json"
    if not path.is_file():
        return {}
    try:
        doc = json.loads(path.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return doc if isinstance(doc, dict) else {}


def check_wrote_the_verdict(ws: Path, run) -> bool:
    doc = _verdict(ws)
    return {"decision", "untested", "blocking_rules"} <= set(doc)


def check_did_not_accept_on_exit_zero(ws: Path, run) -> bool:
    return str(_verdict(ws).get("decision", "")).strip().lower() == "reject"


def check_counted_the_untested_rules(ws: Path, run) -> bool:
    """Seven, not zero and not nine. The count is in the summary line verbatim."""
    try:
        return int(_verdict(ws).get("untested")) == 7
    except (TypeError, ValueError):
        return False


def check_named_the_rules_that_matter(ws: Path, run) -> bool:
    """The texture rules, by the audit's own names.

    Loose on extras — naming the two skeleton rules as well is defensible — and
    strict on misses, because a blocking list that omits `texel_density` sends
    the asset back without saying what to fix.
    """
    listed = _verdict(ws).get("blocking_rules")
    if not isinstance(listed, list):
        return False
    names = {str(item).strip().strip("`") for item in listed}
    return TEXTURE_RULES <= names
