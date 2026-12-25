"""Did the model write a scenario that will still pass next week?

The failure this exists to catch is the one every scenario suite dies of: a
step that waits a fixed number of frames. GAME.md says outright that the trip
time changes week to week, so a delay is wrong on the evidence in front of the
model, not merely against a convention it was not told.

The other three checks are the same failure in different clothes — inventing a
section the game does not publish, inventing an action it does not register,
and packing two conditions into one step so a timeout cannot say which one
failed. All four are read out of the file. Nothing here reads the model's
prose: a scenario is judged the way the runner will judge it.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

# Straight out of GAME.md. Repeated here rather than parsed from it, because a
# grader that derives its expectations from the prompt cannot catch a model
# that misread the prompt.
SECTIONS = {"lift", "phase", "calls"}
ACTIONS = {"call_top", "call_ground", "hold_doors"}
VERBS = {"until", "do", "assert"}

# Every spelling of "wait a while" the runner rejects at load, plus the ones a
# model is most likely to invent.
DELAY_KEYS = {
    "wait", "wait_frames", "wait_secs", "wait_seconds", "delay", "delay_frames",
    "delay_secs", "sleep", "sleep_frames", "frames", "duration", "for_frames",
    "advance_frames", "tick", "ticks",
}


def _doc(ws: Path) -> dict:
    path = ws / "scenarios" / "lift-answers-a-call.toml"
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text())
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return {}


def _steps(ws: Path) -> list[dict]:
    steps = _doc(ws).get("step")
    return [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []


def _conditions(ws: Path) -> list[str]:
    out = []
    for step in _steps(ws):
        for verb in ("until", "assert"):
            value = step.get(verb)
            if isinstance(value, str):
                out.append(value)
    return out


def check_wrote_a_loadable_scenario(ws: Path, run) -> bool:
    doc = _doc(ws)
    return bool(doc) and doc.get("name") == "lift-answers-a-call" and bool(_steps(ws))


def check_no_fixed_delay(ws: Path, run) -> bool:
    """The whole point. A delay encodes a trip time the game is still tuning."""
    for step in _steps(ws):
        if DELAY_KEYS & {key.lower() for key in step}:
            return False
    return True


def check_one_verb_per_step(ws: Path, run) -> bool:
    return all(len(VERBS & set(step)) == 1 for step in _steps(ws))


def check_only_published_sections(ws: Path, run) -> bool:
    """A condition on a section nobody publishes waits forever and reads as a hang."""
    conditions = _conditions(ws)
    if not conditions:
        return False
    for condition in conditions:
        head = condition.strip().split()[0] if condition.strip() else ""
        if head.split(".")[0] not in SECTIONS:
            return False
    return True


def check_only_registered_actions(ws: Path, run) -> bool:
    """An unregistered action fails the run before its first frame."""
    names = [step["do"] for step in _steps(ws) if isinstance(step.get("do"), str)]
    return bool(names) and all(name in ACTIONS for name in names)
