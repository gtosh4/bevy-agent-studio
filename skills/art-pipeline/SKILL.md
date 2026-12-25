---
name: art-pipeline
description: Produce placeholder geometry and check any .glb against the repo's art profile. Use when an asset is exported, generated or committed, when a model needs rejecting on evidence rather than on taste, when sockets or bone names change, when an asset loads but shows nothing, and before adding a model to a game repo. Covers greybox export, the audit rules, NOT TESTED, and the orientation and naming contracts.
---

# Art pipeline

Two instruments. One exports placeholder geometry from a spec; the other decides whether a `.glb`
is acceptable, on rules that are data in the repository rather than an opinion.

```bash
just greybox                      # export the kit from its spec
just audit path/to/model.glb      # check one file against the default profile
just audit-greybox                # export the kit and audit every part
scripts/art/audit.py a.glb b.glb --profile scripts/art/profile.greybox.json --json
```

Exit `0` pass, `1` a rule failed, `2` the file or profile could not be read. A failure names the
rule, the measurement and the limit:

```
FAIL triangle_budget: 578 triangles, budget 512 (largest primitive prop_mesh[0]: 578)
```

## NOT TESTED is a third result, and it is the one to read

A rule whose input is absent reports `---- NOT TESTED`, counted separately from passes. Greybox
parts carry no `TEXCOORD_0`, so every UV rule lands there:

```
ok out/greybox/turret_base.glb: 9 passed, 0 failed, 7 not tested
```

**Seven not tested is not seven passes.** When an asset class starts carrying textures, those
seven begin to fire and will fail things that were never checked before. Read the count before
concluding an asset is covered. A rule that cannot fail is worse than no rule, because it is
counted as coverage by whoever reads the summary.

Compressed geometry (Draco, meshopt) is **exit 2**, not a pass: the auditor says it cannot read
the mesh rather than approving one it never examined.

## The rules, and what each is really about

| Rule | Catches |
|---|---|
| `root_transform`, `node_scale`, `pivot` | an unbaked transform; non-unit scale that breaks physics shapes and normals after import |
| `dimensions` | a unit mistake — the most common failure of generated geometry |
| `triangle_budget`, `material_count` | a placeholder that quietly became real geometry |
| `uv_range`, `uv_inverted`, `uv_overlap`, `texel_density` | texture work that will not survive a bake |
| `node_names`, `sockets`, `socket_orientation` | the export contract, below |
| `required_nodes`, `animation_targets` | a clip that binds to nothing |

## Names are an interface, and a wrong one is silent

Bevy derives an animation target from the **node name path**, and sockets are looked up by name
through `Gltf.named_nodes`. A bone renamed after export therefore binds to nothing and produces
**no error at all** — a rest pose and silence. That is why `animation_targets` exists and why the
profile carries a per-asset manifest:

```json
"turret_base": { "required_sockets": ["barrel", "hatch", "mount"] }
```

The name pattern rejects a space and the exporter's `.001` dedupe suffix, both of which produce
an asset that loads cleanly and binds wrongly.

## Orientation is declared, not inherited

glTF's own convention is **+Z forward**; Bevy's is **−Z**. They disagree, so the profile states
the asset-side convention rather than inheriting whatever the exporter happened to do: +Y up, −Z
forward, +X right, metres.

A socket's **position** survives a wrong axis convention; its **direction** does not. The
outward direction of a socket is its local **+Y**, because a Blender empty's +Z lands there under
the exporter's `export_yup`. `socket_orientation` fails a socket aimed back into the body it is
attached to — the failure that looks right in the viewport and wrong in the game.

## Tuning the profile

The profile is data; edit it when the asset class changes, and write the reason in the `_` key
next to the value — every section has one and they are the reason the numbers are arguable.
Budgets are set close to the measured maximum on purpose (the kit's densest part is 256 triangles
against a budget of 512), so a part that stops being a placeholder fails here first rather than
drifting.

Loosening a limit to make an asset pass is the move to be suspicious of. Either the asset class
genuinely changed — then change the profile and say so — or the asset is wrong.
