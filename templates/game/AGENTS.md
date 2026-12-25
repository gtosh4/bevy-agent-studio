# Agent notes

A Bevy 0.20 game (Rust 1.98, edition 2024, Linux/x86-64, 3D). `crates/game` is the
only member: `src/lib.rs` holds the states and the per-schedule `SystemSet` enums,
`src/main.rs` is the only place schedule order is decided, and each domain plugin
is a module under it.

The **bevy-agent-studio toolkit** is checked out at `$TOOLKIT` (default `.toolkit`)
and holds the container harness, the docs gate, the art pipeline and the pinned
Bevy 0.20 knowledge. Nothing in this repo duplicates it.

Three commands carry the work:

```bash
just test            # headless plugin tests; no window, no GPU
just run-headless    # the game under software Vulkan, judged by its "GAME ready" marker
just docs-check      # the gate on docs/ and work/
```

`just run-headless` is how a change is observed without a human playing it; a run
that does not print its marker failed, whatever the exit status says.

Read the toolkit's skills before editing: `$TOOLKIT/skills/project-docs/SKILL.md`
for `docs/` and `work/`, and the rest of `$TOOLKIT/skills/` for the Bevy and
harness conventions. Bevy API facts come from the pinned knowledge there or from
the crate sources, never from recall — 0.20 renamed enough to make recall wrong.
