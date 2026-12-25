# Prior-art research

Seven surveys gathered on 2026-12-25, before any agent or skill content was written, each
separating pre-LLM from LLM prior art and ending with a ranked list and a "what to avoid"
section. They are the evidence behind `docs/decisions/2026-12-25-agent-and-skill-roster.md`.

| File | Slice |
|---|---|
| `agent-architecture.md` | agent/skill formats, multi-agent evidence, verification and memory |
| `bevy-specific.md` | existing Bevy agent tooling, and the model-knowledge-currency problem |
| `design-narrative.md` | design docs, narrative tooling, worldbuilding, PM at small scale |
| `game-production.md` | asset pipelines, automated playtesting, balance sweeps, production method |
| `game-verification.md` | determinism, golden images, property testing, perf regression |
| `generative-art.md` | procedural and diffusion asset pipelines, 3D and audio, licensing |
| `llm-gamedev.md` | engine MCP bridges, LLM game generation, shipped postmortems |

This tree sits outside `docs/` on purpose. It is dated evidence rather than the project's
argument, it carries citations and dead ends that would blow the corpus token budget, and the
docs gate's rules for a living document do not apply to a snapshot. Conclusions drawn from it
belong in `docs/`; this stays as the record of what was checked and what was rejected.

Findings are marked `[UNVERIFIED]` where a claim could not be traced to a primary source. One
documented case shows why that matters: a compatibility table published ten weeks earlier was
measured to be roughly 70% wrong, and the brief that commissioned this research itself
mis-dated a Bevy rename by three releases.
