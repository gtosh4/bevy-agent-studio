---
kind: task
status: proposed
track: tooling
docs:
  - "*What the research changed* in `decisions/2026-12-25-agent-and-skill-roster.md`"
---

# Give the agent a semantic view of the running game, not an ECS dump

## Goal

The hard part of agent-driven game development is seeing what the game is doing. A maintained
MCP server over the Bevy Remote Protocol already exists and tracks 0.20, so the work is not a
bridge. What is missing is the layer above it: three independent bridges converged on raw ECS
state being the wrong view — the DOM rather than the accessibility tree — and the one Bevy skill
collection with adoption has no protocol integration at all.

## Acceptance

The existing BRP MCP server is adopted as a dependency rather than reimplemented, and the
toolkit ships the in-process plugin that exposes a **semantic snapshot**: a small structured view
the game defines, plus a tree of labelled interface rects in screenshot pixel space, so the agent
reads rows instead of inferring text from an image. Raw ECS access remains reachable as an
explicit debug tier.

Input arrives as messages rather than resource writes, because Bevy clears input resources every
frame and a resource write is silently dropped; a test proves a synthetic press reaches a system
that reads it. A blank or geometry-free frame is a hard failure rather than a passing screenshot.
The game template gains the plugin wired off by default, and a headless run demonstrates snapshot,
interface tree and screenshot together.
