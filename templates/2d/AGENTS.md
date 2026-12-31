# Agent notes

A Bevy 0.20 game (Rust 1.98, edition 2024, Linux/x86-64). `crates/game` is the only
member: `src/lib.rs` holds the states and the per-schedule `SystemSet` enums,
`src/main.rs` is the only place schedule order is decided, and each domain plugin
is a module under it.

**2D and menu-driven.** No camera controller, no world, no positioning in combat.
Every player action is a button press, which has two consequences worth stating
because neither is obvious from the code:

- Every interactive node carries a `Name`. `studio.click` addresses a control by
  name or by its visible text, and the name is the stable handle — a label is
  copy, and copy changes.
- A click writes a `Pressed` message and mutates nothing. The system that decides
  what a press *means* lives in `UpdateSet::Input`, so the same path is reachable
  from a scenario action with no pointer, no layout and no renderer. A button
  whose effect is only reachable by clicking it can only be tested at the
  expensive tier.

The toolkit's art pipeline is glTF greybox for 3D scenes and is not used here.

The **bevy-agent-studio toolkit** is checked out at `$TOOLKIT` (default `.toolkit`)
and holds the container harness, the docs gate, the art pipeline and the pinned
Bevy 0.20 knowledge. Nothing in this repo duplicates it.

Three commands carry the work:

```bash
just test            # headless plugin tests; no window, no GPU
just scenarios       # scripted sessions, judged by a state hash
just run-headless    # the game under software Vulkan, judged by its "GAME ready" marker
just docs-check      # the gate on docs/ and work/
```

`just run-headless` is how a change is observed without a human playing it; a run
that does not print its marker failed, whatever the exit status says.

Read the toolkit's skills before editing: `$TOOLKIT/skills/project-docs/SKILL.md`
for `docs/` and `work/`, and the rest of `$TOOLKIT/skills/` for the Bevy and
harness conventions. Bevy API facts come from the pinned knowledge there or from
the crate sources, never from recall — 0.20 renamed enough to make recall wrong.
