---
kind: task
status: review
track: tooling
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

Every skill is measured by the eval harness and reports a pass-rate delta that justifies its token cost; any that does not
is deleted rather than kept. The bundled general-purpose research and review agents are reused
unchanged, and the write boundary of the work-item agent is proven by a case where it declines an
edit outside `work/`.

## Plan

Write the instruments first, then the skills that document them, then the agents that drive them.
The ordering is the whole point and is the one thing in here that cannot be reordered: a skill
written before its tool has nothing concrete to say, and an agent written before its skills
degrades into a role description.

Then measure. Every skill gets an eval case built around a failure the tool's own output does not
already report; a skill whose case moves no assertion is deleted and whatever in it was
load-bearing moves into the agent definition or the surviving skill that covers the same ground.

## Report

Three agent definitions in `agents/`: `playtester`, `art-director`, `project-manager`. None
describes a personality and none addresses another agent.

Three skills survive — `scenario-tests`, `agent-view`, `project-docs` — and **every one of them
now has a case that moves an assertion**, which is what the acceptance turned on. Two skills were
deleted on measurement rather than kept on intuition: `art-pipeline`, and `markdown-outline`. The
numbers and the reasoning are in
*What was measured* in `decisions/2026-12-26-a-skill-that-measures-nothing-is-deleted.md`.

Two of the cases written for this are worth naming because of what they rule out. `agent-view`
was previously recorded as unmeasurable for needing a running game; it is not, because the skill
teaches a procedure and a procedure can be written down without being run. And the first attempt
at a `project-docs` case had both arms passing everything — the unaided model copied the front
matter off the one example in the workspace, which is the corpus teaching its own schema and not
a case worth keeping. The case that replaced it measures a rule with no trace in the files:
`approved` is the user's call.

The harness gained one capability on the way: a case workspace may ship an `.mcp.json` with
`{{TOOLKIT}}` substituted for the checkout path, so a skill about MCP tools can be measured with
those tools actually present. It was built to give `markdown-outline` a fair test, and the test
is why its deletion is evidence rather than an assumption.
