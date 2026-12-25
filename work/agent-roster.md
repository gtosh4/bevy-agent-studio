---
kind: task
status: proposed
track: tooling
needs: [skill-eval-harness, scenario-runner, gltf-audit-profile]
docs:
  - "*Why three agents and not a studio* in `decisions/2026-12-25-agent-and-skill-roster.md`"
---

# Write the three agents and the skills that document their instruments

## Goal

The roster is settled and the reasoning is recorded; what remains is writing it, after the
instruments exist. The ordering is the point: an agent definition written before its tooling has
nothing concrete to say and degrades into a role description, which the evidence says makes
results worse rather than merely wasting tokens.

## Acceptance

Three agent definitions exist — one that runs scenarios and reports findings, one that drives
the art pipeline, one that maintains work items and rules on scope and may write nowhere else.
Each names the instruments it drives and the artefacts it produces. None describes a personality,
and none addresses another agent that the harness does not run.

Skills document instruments: commands, what each reply field means, exit codes, and the traps the
instrument exists to catch. Each stays inside the stated size budget with its triggers written
down, and keeps its gotchas in the body rather than a linked file an agent never learns to open.

Every skill is measured by the eval harness and reports a pass-rate delta that justifies its
token cost; any that does not is deleted rather than kept. The bundled general-purpose research
and review agents are reused unchanged, and the write boundary of the work-item agent is proven
by a case where it declines an edit outside `work/`.
