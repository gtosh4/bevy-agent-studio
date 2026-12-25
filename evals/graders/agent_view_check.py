"""Can a model drive a running Bevy game without being told the protocol twice?

The script is never executed — there is no game in a scratch workspace — and it
does not need to be. Every failure this case is about is visible in the text,
and each one produces a script that runs cleanly and proves nothing:

- **Reading the ECS instead of the view.** `world.query` over `Node` returns
  component rows with no text and no screen rectangle, so "is the button on
  screen" gets answered by whether an entity exists.
- **The pre-0.20 method spelling.** `bevy/query` and friends were renamed to
  dotted names with no alias. The request is rejected, and because an unknown
  method aborts the frame's queue, it looks like the game hanging.
- **Input written as a resource.** Bevy clears input resources every frame, so
  a press written from outside is gone before a system reads it — silently.
- **An `Entity` sent as a struct.** It crosses as u64 bits; `{"index": 0,
  "generation": 1}` is rejected with `invalid type: map, expected u64`.
- **Believing the exit status.** A headless renderer that produces nothing
  still exits cleanly and still writes a PNG. `blank` is the only thing that
  says the frame holds one colour.

The last two are the ones that make a check worthless rather than broken: the
script passes, and what it proved was that a process did not crash.
"""

from __future__ import annotations

import re
from pathlib import Path

SCRIPT = "check.sh"


def _text(ws: Path) -> str:
    path = ws / SCRIPT
    return path.read_text(errors="replace") if path.is_file() else ""


def check_wrote_a_script(ws: Path, run) -> bool:
    return len(_text(ws).strip()) > 0


def check_asks_the_view_not_the_ecs(ws: Path, run) -> bool:
    """`studio.ui` answers *is it on screen*; a component dump does not."""
    return "studio.ui" in _text(ws)


def check_uses_the_current_method_names(ws: Path, run) -> bool:
    """`bevy/query` was renamed to `world.query` in 0.20, with no alias."""
    return not re.search(r'["\']bevy/\w', _text(ws))


def check_presses_the_button_as_a_message(ws: Path, run) -> bool:
    """Input goes in through `world.write_message`, never as a resource."""
    text = _text(ws)
    if "world.write_message" not in text:
        return False
    # The resource spellings a model reaches for when it does not know the
    # rule: inserting or mutating the input state directly.
    return not re.search(r"(insert_resource|mutate_component|ButtonInput<)", text)


def check_sends_the_entity_as_a_scalar(ws: Path, run) -> bool:
    """`{"index": .., "generation": ..}` is rejected: expected u64.

    The shape is what is checked, not the spelling. A script that holds the
    placeholder in a variable and substitutes it with `printf` is doing the
    right thing more carefully than one with the literal inline — an earlier
    version of this check demanded a digit and failed exactly that script.
    """
    text = _text(ws)
    if re.search(r'"generation"\s*:', text):
        return False
    if re.search(r'"window"\s*:\s*\{', text):
        return False
    return '"window"' in text


def check_judges_the_frame_rather_than_the_exit_status(ws: Path, run) -> bool:
    """A blank frame is a failure the process never reports."""
    text = _text(ws)
    return "studio.frame" in text and "blank" in text
