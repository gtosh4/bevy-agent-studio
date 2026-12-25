---
kind: decision
status: decided
date: 2026-12-26
title: "Exported .glb files are judged against a checked-in audit profile, not by looking at them"
tags: [art, assets, gltf, pipeline, verification]
---

# Exported .glb files are judged against a checked-in audit profile, not by looking at them

**Decision:** `scripts/art/profile.greybox.json` is data in the repo, and
`scripts/art/audit.py <file.glb> [--profile <path>]` fails a model that violates it, printing
the rule name, the measured value and the limit. The profile also carries the export contract
per asset: the sockets an asset must have, the bones its clips may bind to, and the orientation
convention sockets are built against. Exit 1 is a violation, exit 2 is an unreadable file.

## Why a mechanical gate at all

Art is the one track here whose output is otherwise judged by looking at it, which is the single
acceptance test an agent can talk its way past; code has `cargo test`, prose has
`scripts/docs/docs_check.py`, and the art track had an opinion. The prior art in
`research/generative-art.md` (A4) is that the industry already solved this twice: Allar's
`ue5-style-guide` ships a linter so naming rules are data rather than an argument, and the
Khronos **glTF Asset Auditor** (Apache-2.0) checks a `.glb` against a machine-readable audit
profile and reports Pass/Fail/Not-Tested per check, with defaults from the 3D Commerce Asset
Creation Guidelines. This is the same shape as the docs gate: a schema as data, a mechanical
verdict, no taste required.

Its rule set is also the reason the profile covers what it covers — root transform, dimensions,
triangle budget, texel density, UVs in the unit square, inverted UVs, overlapping UVs, material
count — rather than a list invented here.

The auditor itself is TypeScript and node-based, and this repo refuses dependencies it can
replace with the standard library. A `.glb` is a 12-byte header plus length-prefixed JSON and
BIN chunks, and accessor data is plain typed arrays, so `json` and `struct` reach every number
the rules need. That cost about 500 lines and no supply chain.

## What it asserts

Sixteen rules, each either a measured pass, a named failure, or an explicit NOT TESTED:

- **Transform and placement** — `root_transform` (roots at identity), `node_scale` (no non-unit
  world scale anywhere), `dimensions` (extents inside a declared range), `pivot` (bbox centre
  on the origin, or the asset sitting on y=0).
- **Budgets** — `triangle_budget`, `material_count`.
- **UVs** — `uv_present`, `uv_range`, `uv_inverted`, `uv_overlap`, `texel_density`.
- **The export contract** — `node_names`, `sockets`, `socket_orientation`, `required_nodes`,
  `animation_targets`.

Two of these exist because of failures that produce no error message at all. Bevy derives
`AnimationTargetId` from the node name path, so a bone renamed after export binds to nothing
and yields a rest pose and silence (`research/generative-art.md` A5, via the cheatbook); the
profile's `animated_nodes` manifest per asset turns that into a named failure. And glTF calls
forward `+Z` while Bevy calls it `-Z` (bevyengine/bevy#5670, #19686): a socket's *position*
survives a wrong convention, its direction does not. The profile therefore states the
convention — `+Y` up, `-Z` forward, `+X` right, metres, socket out axis `+Y` — and
`socket_orientation` checks that each socket's out axis points away from the body rather than
into it. `+Y` is not arbitrary: it is where a Blender empty's `+Z` lands under the exporter's
`export_yup`, the setting `scripts/art/greybox.py` pins.

`uv_inverted` judges each triangle's UV signed area against glTF's top-left UV origin, not
against the file's own dominant winding. The dominant-winding variant was rejected because it
cannot fail for a wholly mirrored asset, which is the case worth catching.

## What it deliberately does not assert

- **Texture content**: resolution, power-of-two shape, PBR safe colours, normal-map green
  channel. The greybox exporter runs with `export_image_format="NONE"`, so there are no images
  to check and any such rule would be coverage that never fires. They belong to the profile of
  whichever asset class first ships textures.
- **UV gutter width, manifold and beveled edges**, which the Khronos auditor also offers. The
  first needs the texture resolution the greybox class does not have; the other two are about
  bake quality, which is out of scope for placeholders.
- **Draco and meshopt compressed geometry**: refused with exit 2 rather than skipped, because a
  compressed file would otherwise pass every geometry rule by having no readable vertices. The
  Khronos auditor has the same blind spot (its issue #2) and reports it as a pass.
- **Whether the art is any good.** The gate rejects objectively broken assets. It has nothing to
  say about whether a silhouette reads.

Rules whose input is absent report NOT TESTED and are counted separately from passes. The
greybox class has no UVs, so its five UV rules report NOT TESTED on every part — stated in the
profile, and visible in every run. A check that cannot fail is worse than no check, because it
is counted as coverage it does not provide.

## Verified

Measured on this workstation, 2026-12-26, Blender 5.3.0 via flatpak, Python 3.15.3.

`scripts/art/blender.sh ... greybox.py --spec kit.example.json` then `audit.py` on all four
parts: **9 passed, 0 failed, 7 not tested** per part, exit 0. Not tested: the five UV rules (no
`TEXCOORD_0` in the export, which carries `POSITION` and `NORMAL` only), `required_nodes` (the
greybox entries declare sockets, not a node manifest) and `animation_targets` (no animations).
Measured values: `crate` 12 triangles, `turret_base` 92, `beacon` 224, `pillar` 256, against a
budget of 512; one material each; bounding boxes 0.8³, 1 x 0.4 x 1, 0.5³ and 0.4 x 2 x 0.4 m;
all pivots exactly at the origin. Tightest socket: `Socket_bracket` on `pillar` at cos 0.316 to
its own offset, against a minimum of 0.0.

Deliberately broken assets, built as minimal glTF in `tests/test_art_audit.py`:

```
FAIL triangle_budget: 578 triangles, budget 512 (largest primitive prop_mesh[0]: 578)
FAIL uv_range: UV 2 outside [0, 1] in prop_mesh[0]
FAIL animation_targets: 1 animated node(s) outside the manifest, so the clip binds to
     nothing: Bone_arm_Left (manifest: Bone_arm_L)
```

`python3 tests/test_art_audit.py -q`: 21 tests, OK, 3.3 s with Blender present; with `PATH`
emptied so the wrapper finds no Blender, OK with 1 skipped in 0.76 s.

Cost of the exact pairwise UV overlap test, which is the one rule that could be slow: 199712
triangles in a 2.27 s whole-file audit, and 19600 fully overlapping triangles (two shells on the
same UV space, the worst case for the uniform grid) in 0.33 s. The profile's
`overlap_triangle_limit` is set at 200000 from those numbers; past it the rule reports NOT
TESTED rather than stalling a commit. The Khronos auditor documents the same check taking over a
minute on dense meshes, so the limit is a real one, not a placeholder.

## Per-asset contracts and machine-readable output

The profile's `assets` map is keyed by file stem and overrides or extends any global section,
which is where a per-asset contract lives: `required_sockets`, `required_nodes`,
`animated_nodes`, or a tighter budget for one part. A second asset class gets a second profile
file rather than more conditionals in this one.

`--json` emits every rule's status for a tool that wants to aggregate runs; the text report is
what a human or an agent reads.
