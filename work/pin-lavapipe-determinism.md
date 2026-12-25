---
kind: task
status: proposed
track: testing
docs:
  - "*Builds run in a container; GPU runs go through distrobox, not podman CDI* in `decisions/2026-12-24-build-environments.md`"
---

# Prove the software-render path is byte-stable instead of assuming it

## Goal

The container's deterministic rendering path is the foundation under every visual check, and its
determinism was assumed rather than measured. Software Vulkan compiles shaders against host CPU
features and its shader cache is not invalidated when those features differ, so byte-stability
is a property of the image, the CPU capabilities and the cache state together — not of the image
alone. A false assumption here produces checks that pass on one machine and fail in CI for
reasons nobody can see.

## Acceptance

CPU capabilities are pinned explicitly in the container environment rather than inherited, and
the shader cache location is stated. Stability is demonstrated the way the engine's own project
demonstrates it: the same scene rendered N times, with the outputs compared byte for byte, and
the same comparison across a differing CPU-capability setting to show the pin is what makes it
hold. The result is recorded with its numbers, including any case where stability does not hold,
because the cases where it fails determine what a visual check may assert.
