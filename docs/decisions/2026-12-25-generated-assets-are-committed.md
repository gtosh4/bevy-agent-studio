---
kind: decision
status: decided
date: 2026-12-25
title: "Deterministic placeholder art stays out of git; generated art is committed with its provenance"
tags: [art, assets, licensing, process]
---

# Deterministic placeholder art stays out of git; generated art is committed with its provenance

**Decision:** the rule is recoverability, and it cuts both ways.

Placeholder geometry is **not** committed. Its generator is: the kit spec and
`scripts/art/greybox.py` are tracked, the export is byte-deterministic, and anyone can reproduce
the exact file. The artifact is therefore redundant, and a binary in git history is a permanent
clone cost with no conflict resolution.

Diffusion-generated art **is** committed, together with a provenance sidecar recording the model
name and file hash, the tool version, the workflow, the prompt, the seed and the sampler. Only
permissively licensed models are used for anything that ships, and the human edit applied to a
generated asset is recorded.

**Rationale:**

- A seed is not a recipe. The tool's own maintainer states seeds do not survive a library
  upgrade, and the metadata embedded in an output image excludes the model files, the inputs and
  any custom nodes. Keeping only the provenance would preserve a description of a result whose
  result is gone — and the asset the game shipped cannot be regenerated, only approximated.
- Committing the sidecar as well as the artifact is what makes the asset auditable: which model
  produced it, under which licence, from what prompt. Without that record the disclosure
  obligation cannot be met, and a licence problem found later has no remedy because nobody knows
  which assets are affected.
- Licensing is a hard constraint rather than a footnote, because it is retroactive. Several of
  the strongest models for the consistency problem are licensed for non-commercial use only, as
  are some audio model weights. Restricting shipped assets to permissive models up front avoids
  discovering at release that the art cannot be sold; non-commercial models stay available for
  concept work, which is not shipped.
- The human edit is recorded because the current copyright guidance treats that step as what
  makes the result protectable. It is also the step that makes the asset good.

**Verified:** this records a policy rather than an implementation, so what is verified is the
premise it rests on. The greybox exporter's determinism was measured when it was built: two
consecutive runs of `just greybox` produce byte-identical files for all four parts, which is what
makes excluding the output safe. No equivalent guarantee exists on the generative side, which is
the asymmetry the decision turns on.

**Notes:** the mechanical gate for generated and exported art is not built yet; it is tracked as
a work item. Until it exists, art is judged by looking at it, which is the one remaining track
where an agent's output has no objective pass or fail.

The local image tool predates the seamless-tiling support that tileable textures need, so an
upgrade is a prerequisite for that part of the pipeline rather than an improvement to it.
