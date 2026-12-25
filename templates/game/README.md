# <game name>

One sentence: what the player does. Replace this line first — a README nobody
rewrote is the first sign a repo is generated and unowned.

A 3D Bevy 0.20 game. `crates/game` is the whole thing; the build harness, docs
gate and art pipeline come from the `bevy-agent-studio` toolkit, checked out at
`$TOOLKIT` (default `.toolkit`).

```bash
just run             # play it, host GPU, windowed
just test            # headless tests
just run-headless    # software-Vulkan run, judged by output
```

`just --list` has the rest. The design lives in `docs/design.md`, the open work
in `work/`, and the conventions in `AGENTS.md`.
