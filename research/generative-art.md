# Research slice: generative and procedural pipelines for game art and audio

Prepared 2026-12-24. Research only; nothing here is a design proposal.

Grounding facts used throughout: local ComfyUI **0.45.0** at `/var/mnt/mercury/ComfyUI`, RTX 4060 Ti
**16 GB**, only `flux1-schnell-fp8.safetensors` installed (per `skill://comfyui-local`); deterministic
headless Blender greybox exporter with `Socket_<name>` empties read via `Gltf.named_nodes`
(`docs/decisions/2026-12-24-blender-greybox-assets.md`), which explicitly leaves materials, animation
and rig retargeting out of scope.

**Source hygiene note.** Searching this topic in late 2026 returns a large volume of SEO blogspam —
`starterloot.com`, `assetfurnace.com`, `hunyuan3d.dev`, `gamedevaitools.com`, `vfxrendering.com`,
`biegao.ai`, dozens of "we tested 8 models" sites — which are themselves obviously machine-written,
cite each other, and report "benchmarks" with no method. I have treated all of those as *unverified*
and leaned on repo READMEs, model cards, licence texts, papers and first-party docs instead. Items I
could not verify from a primary source are marked **[UNVERIFIED]**.

---

## Part A — Pre-LLM / non-generative prior art

The through-line of this half: **the industry's answer to "many consistent assets" was never a
generator, it was a parameterised authoring graph plus a mechanical acceptance gate.** That is the
part that transfers most cleanly to an agent harness, because both halves are machine-checkable.

### A1. Procedural material authoring — Substance Designer

- Arkane's *Deathloop* pipeline is the clearest published account: a hierarchy of **"master
  materials"** rooted in a `CORE` node holding only tileable, mostly grayscale base information, from
  which subcategory materials derive. Changing CORE propagates to every derived surface.
  https://substance3d.adobe.com/magazine/deathloops-award-winning-art-pipeline-with-substance
- Designer's production model is explicitly pipeline-oriented: hierarchical **project files** that
  configure the app per-project (resource paths, default resolutions, export presets) so that
  everyone cooks identically. https://helpx.adobe.com/substance-3d-designer/pipeline-and-project-configuration.html
- Graph hygiene is a *documented, enforced* convention, not taste: left-to-right flow, Frames around
  functional groups, named exposed parameters.
  https://experienceleague.adobe.com/en/docs/substance-3d-designer/using/learning-tutorials/essentials/best-practices/graph-creation-etiquette

**Transferable mechanism.** Art style should be a *root artifact with exposed parameters*, not a
prose style guide: one checked-in "core" spec (palette, roughness ranges, texel density, silhouette
rules) that every asset spec references, so a style change is one edit, not N regenerations. The
`.sbsar`+`sbsrender` CLI shape — a parameterised, headlessly cookable material — is the exact shape
our greybox `kit.json` already has for geometry, and it is the shape a texture spec should take.

### A2. Procedural modelling — Houdini / Houdini Engine

- *Far Cry 5*: Ubisoft's tech art team built Houdini Digital Assets for rivers, cliffs, roads, power
  lines, fog density, biome scattering, and ran them through Houdini Engine inside the Dunia editor;
  artists hand-authored **curves and paint layers**, the recipes produced the geometry.
  https://blog.playstation.com/2018/03/22/the-procedural-world-generation-of-far-cry-5 ·
  GDC 2018 talk: https://www.gdcvault.com/play/1025215 · https://www.sidefx.com/community/far-cry-5
- Detailed public notes on the same talk: https://tools.engineer/gdc2018-procedural-world-generation-of-far-cry-5

**Transferable mechanism.** The split that made this work is *human authors the low-dimensional
input (a curve, a mask, a kit spec); the tool deterministically generates the high-dimensional
output*. An agent is cheapest and safest in the "author the low-dimensional input" seat, and the
generator must stay deterministic so the input is the only thing under review. Our greybox exporter
is already on the right side of this line; a texture or audio generator must be pushed onto it with
seeds and pinned models.

### A3. Modular kits, grids and metrics

- The Level Design Book's *Modular kit design* chapter is the best free consolidated treatment:
  decide the grid first, pick power-of-two cell sizes, design pieces to the grid, keep a pivot
  convention. https://book.leveldesignbook.com/process/blockout/metrics/modular
- Epic's long-standing modular environment doc (UDK-era, still the canonical argument): "the more we
  work on the grid, the more solid and reliable our designs."
  https://docs.unrealengine.com/udk/Three/ModularEnvironmentCreation.html
- Modern restatement with concrete numbers (4 m cells, corridor widths):
  https://dev.epicgames.com/community/learning/tutorials/qzdY5/

**Transferable mechanism.** A grid constant + pivot convention + socket naming is a *machine-checkable
contract*: every exported part's bounding box must be a multiple of the grid, pivot at a declared
corner/centre, sockets present by name. That is three assertions in the existing smoke test, and it
catches the single most common failure of generated 3D (arbitrary scale, arbitrary pivot).

### A4. Naming, LOD and *mechanical* style enforcement

- Epic's official recommendation: `[AssetTypePrefix]_[AssetName]_[Descriptor]_[OptionalVariant]`.
  https://dev.epicgames.com/documentation/unreal-engine/recommended-asset-naming-conventions-in-unreal-engine-projects
- Allar's `ue5-style-guide` is the community standard and — importantly — ships with a **linter**:
  rules are data, violations are reported, not argued about.
  https://github.com/Allar/ue5-style-guide
- **Khronos glTF Asset Auditor** (Apache-2.0, TypeScript, CLI + web) is the strongest find in this
  section. It checks a `.glb`/`.gltf` against a **machine-readable JSON "Audit Profile"** and emits
  Pass/Fail/Not-Tested per check. Checks include: file size, triangle count, material/node/mesh/
  primitive counts, **clean root node transform (origin 0,0,0 / rot 0 / scale 1)**, dimensions and
  dimensional tolerance, PBR safe colours, texture resolution (and power-of-two / square), **texel
  density**, **0–1 UV space**, **inverted UVs**, **UV overlaps**, **UV gutter width**, manifold and
  beveled edges. Defaults come from the Khronos 3D Commerce Asset Creation Guidelines; `-1`/`false`
  disables a check. Known limits: Draco-compressed files are broken (issue #2), and the UV/edge
  checks are O(n log n) and can take over a minute on dense meshes.
  https://github.com/KhronosGroup/gltf-asset-auditor · https://www.khronos.org/blog/khronos-gltf-asset-auditor
- Blender-side equivalents exist as prior art for the same idea (naming regex, transform, scale):
  https://github.com/HugoMontanes/Blender_Asset_Validator

**Transferable mechanism (highest value in this slice).** An **audit profile per asset class**,
checked in next to the kit spec, run in CI on every exported `.glb`. This is structurally identical
to `scripts/docs/docs_check.py` — schema as data, mechanical gate, no taste required — and it is the
only way an agent-produced asset can be *rejected objectively* rather than by vibes. Our greybox
decision note already says materials/anim are out of scope; an auditor is how you keep them out of
scope safely.

### A5. Blender → engine glTF conventions (and why animation retargeting breaks)

This is the part most likely to silently burn days, so it is worth being precise.

- **Axis disagreement is real and is not Blender's fault.** Both Bevy and glTF are right-handed
  Y-up, but glTF defines forward `+Z` / right `-X` while Bevy uses forward `-Z` / right `+X`. Bevy
  ignored this for most of its history, so imported models faced "backwards".
  https://github.com/bevyengine/bevy/issues/5670 and the follow-up to make correct conversion the
  default: https://github.com/bevyengine/bevy/issues/19686
  → Practical consequence: a `Socket_muzzle` empty's *orientation* means different things depending
  on whether coordinate conversion is on. Position survives; forward vector does not. Any socket
  that implies a direction needs an explicit convention written down and asserted in the smoke test.
- **Bevy animation binds by node *name*, not by index.** `AnimationTargetId` is computed from the
  `Name` components the glTF loader sets from node names; renaming a bone after export silently
  breaks the clip. https://bevy-cheatbook.github.io/3d/gltf.html — and a worked reference:
  https://github.com/KikiProjecto/xingchi-codex/blob/main/skills/bevy-animation/references/gltf-import.md
  (third-party, but the mechanism matches the cheatbook and Bevy's loader behaviour).
  → **This is the real reason retargeting breaks**: skeletons that differ in bone *names*, hierarchy
  depth, rest pose, or bone roll produce clips that bind to nothing or bind wrong. Nothing in glTF
  carries a retargeting map.
- **Blender exporter specifics that change bytes/semantics**: animation names come from the action
  name and are overridden by renaming the NLA track; `+Y up` conversion is a toggle; `add_leaf_bones`
  and `primary_bone_axis` change the exported skeleton.
  https://docs.blender.org/manual/en/latest/addons/scene_gltf2.html ·
  https://docs.blender.org/api/current/bpy.ops.export_scene.html
- Normal-map convention: glTF normal textures are OpenGL-style (green up). Generators that emit
  DirectX-style normals need a green-channel flip (see B2 — Comfy Tatami's own announcement
  describes its normal output as "DirectX convention", so this flip must be verified, not assumed).

**Transferable mechanism.** A written, asserted **export contract**: `--factory-startup` (already
done), fixed `+Y up` setting, fixed bone axis flags, bone names drawn from a checked-in skeleton
manifest, and a test that loads the `.glb` and asserts the exact expected `named_nodes` set — which
`just smoke-assets` already does for sockets and should do for bones the day animation lands.

### A6. Sprite/atlas pipelines

Pre-LLM sprite pipelines are a solved, boring, *deterministic* problem: a packer (TexturePacker,
free-tex-packer) consumes loose frames and emits an atlas image plus a JSON frame table; the engine
reads the table. Bevy's equivalent is `TextureAtlasLayout` with grid or explicit rects.

**Transferable mechanism.** Never let a generator produce "a sprite sheet" as one image. Generate
*loose frames*, pack them deterministically, emit the frame table as data. A sheet produced directly
by a diffusion model has no exact frame grid (see B4) and cannot be indexed reliably.

### A7. Procedural audio and middleware parameterisation

- Andy Farnell's framing — "sound is a process, not data" — is the root of the field.
  https://designingsound.org/2012/01/procedural-audio-interview-with-andy-farnell
- Honest state-of-the-art survey (AES): procedural audio is real-time synthesis under programmatic
  rules and live input; adoption in shipping games remains limited and mostly confined to specific
  classes (wind, engines, impacts). https://aes.org/publications/elibrary-page/22346.pdf
- The *actually universal* mechanism is middleware parameterisation: Wwise **RTPCs** map a game
  variable (speed, health, depth) to any audio property; FMOD uses the same concept.
  https://www.audiokinetic.com/en/library/edge?id=concept_rtpc.html
- Interactive music is layering/re-sequencing driven by game syncs — vertical layers, horizontal
  re-sequencing, transition segments.
  http://gamesounddesign.com/making-interactive-music-for-games-part-one.html

**Transferable mechanism.** The valuable artifact is **the parameter map, not the audio file**:
"footstep = f(surface, speed, weight)", declared as data with the set of required variants. A
generator then has a *finite, enumerable* list of clips to fill, each with acceptance criteria
(length, loudness, loop-point requirement). This is the audio analogue of the kit spec, and it also
means the slot list is reviewable before a single sample is generated.

### A8. The non-generative baseline that keeps winning: CC0 kits

Kenney-style CC0 asset kits plus a greybox exporter cover the entire placeholder phase at zero
legal, reproducibility or disclosure risk. Any generative proposal has to beat this baseline, and
for *placeholder* work it usually does not.

---

## Part B — LLM / diffusion-based prior art

### B1. Seamless / tileable textures

- The classic trick is **swapping every `Conv2d` to circular padding** so the model's receptive field
  wraps. Community implementations: model-agnostic ComfyUI nodes
  (https://github.com/OliverCrosby/ComfyUI-Universal-Seamless-Tiles) and per-axis control
  (https://github.com/tjm35/asymmetric-tiling-sd-webui), which matters because walls tile on X only.
- **As of ComfyUI 0.49.0 this is built in.** Comfy ships native `Seamless Tiling` (wraps attention
  around image edges), `Seamless Tiling (VAE)` (wraps the VAE encode/decode) and `Offset Image` (a
  verification utility that rolls the image so you can *see* the seam). Both tiling nodes must be
  connected — the VAE one alone is not enough. Supported backbones explicitly include **Flux.1**.
  https://blog.comfy.org/p/comfy-tatami-open-weight-pbr-material
  → Direct consequence for us: **our install is 0.45.0; these nodes require 0.49.0.**
- Honest negative result on *tilesets* (distinct interlocking tiles, not one wrapping texture):
  BorisTheBrave's "Non-Manifold Diffusion" generates all 16 marching-squares tiles in parallel,
  blending per-tile masks (MultiDiffusion-style) and patching **GroupNorm to share mean/stddev
  across tiles** (Tiled-VAE trick) to stop per-tile brightness drift. His own verdict: visible
  transition lines remain, latent-space agreement does not guarantee RGB agreement after VAE decode,
  base models aren't designed for textures, and "quality is pretty poor once you inspect the detail".
  https://www.boristhebrave.com/2025/02/04/generating-tilesets-with-stable-diffusion/

**Transferable mechanism.** Tiling is cheap and verifiable: generate with wrapped conv/attention +
wrapped VAE, then run an **offset-by-half test** and reject on a seam metric (e.g. gradient energy
along the wrapped seam vs. image mean). That is a one-number acceptance gate an agent cannot talk
its way past. Interlocking *tilesets*, by contrast, are a research project — treat as out of scope.

### B2. PBR map extraction from a generated albedo

Three models define this space; only one is both open-weight and shippable:

| Model | Origin | Weights | Licence | Runs locally |
|---|---|---|---|---|
| **CHORD** | Ubisoft La Forge, SIGGRAPH Asia 2025 | open | **research-only** | yes (SD2.1 backbone, 1K) |
| **Patina** | fal | none | hosted API only | no (ComfyUI *partner* node → calls fal) |
| **Comfy Tatami** | Comfy Org, 2026-12-16 | open | **Apache-2.0** | yes |

- Tatami = five LoRAs finetuned from Marigold V2 (itself Qwen-Image-Edit-2509 based) on 3,543 free
  Quixel Megascans + 2,869 MatSynth materials; outputs **base colour, normal, height, roughness, AO**.
  https://blog.comfy.org/p/comfy-tatami-open-weight-pbr-material · weights
  https://huggingface.co/Comfy-Org/Comfy-Tatami
- Stated limitations, from the authors: **no metalness** (absent from Megascans, and it is a
  segmentation-like problem not a dense-regression one); trained on flat top-down renders so it
  expects flat textures, not scene photos; best at 2K; **height is normalised per sample**, so
  cobblestone and linen come back with the same range and absolute depth is meaningless.
- Practical caveats from the comment thread: one commenter reports **~73.65 GB of model downloads**
  for the full stack. **[UNVERIFIED]** but plausible given a Qwen-Image-Edit backbone, and directly
  relevant to a 16 GB card and a shared disk.
- Note the ecosystem trap: `PatinaMaterialNode` looks like a built-in (it is documented on
  docs.comfy.org with a `seed` input and `tiling_mode`) but has a `safety_checker` that "runs the
  **provider's** content safety check" — it is a hosted call.
  https://docs.comfy.org/built-in-nodes/PatinaMaterialNode

**Transferable mechanism.** Albedo → map-set is the single most *production-shaped* generative step
available: the input is one image, the output is a fixed set of named maps, and correctness is
checkable (normal map must be unit-length-ish and in the right green convention; roughness in [0,1];
basecolor must have no baked lighting). Metalness and absolute height must be authored by hand, as
constants in the material spec.

### B3. Character and style consistency across many assets

Ordered by how much evidence supports them:

1. **LoRA on an approved reference set** — the only approach with real consistency. The sane recipe
   is: approve one neutral frontal master, record its seed and every parameter, build the dataset
   from that anchor, then train. https://github.com/mikeabakumoff/sdxl-character-lora-guide
   **[UNVERIFIED as production evidence — it's a guide repo, not a shipped postmortem.]**
2. **Template/pose-conditioned reference swap** — reframe "make a sprite sheet" as "replace the
   character in this existing sheet, keeping all poses". Academic version: *Sprite Sheet Diffusion*
   (ReferenceNet + Pose Guider, two-stage: pose-to-image then pose-to-sprite).
   https://arxiv.org/html/2412.03685
3. **IP-Adapter / reference conditioning** — weakest, and the authors say so: "it can only generate
   images that **resemble** the reference images in content and style … it cannot synthesize images
   that are highly consistent with the subject of a given image."
   https://arxiv.org/html/2308.06721 — a limitation independently reproduced by users combining it
   with ControlNet on Flux: https://github.com/Shakker-Labs/ComfyUI-IPAdapter-Flux/issues/89
4. **Adapter shortcut leakage** — identity adapters demonstrably copy pose, expression, lighting and
   background along with identity. https://proceedings.neurips.cc/paper_files/paper/2025/file/9323ea05f1764f94143392e9e4fb88ab-Paper-Conference.pdf

Licensing lands squarely on this choice: **FLUX.1 [dev]** (and Kontext [dev], FLUX.2 [dev]) are under
the **FLUX Non-Commercial License** — outputs are explicitly *not* Derivatives, but the *model* may
only be used for non-commercial purposes, which excludes revenue-generating activity without a paid
self-hosted licence. https://bfl.ai/legal/non-commercial-license-terms ·
https://help.bfl.ai/articles/9272590838-self-serve-dev-license-overview-pricing
**FLUX.1 [schnell]** — what we have installed — is **Apache-2.0** and explicitly cleared for
commercial use. https://huggingface.co/black-forest-labs/FLUX.1-schnell
→ Every "consistent character" tutorial on the internet reaches for Kontext [dev]. For a game you
intend to sell, that is the wrong branch of the fork.

**Transferable mechanism.** A **style lock record**: checkpoint hash + VAE + sampler + scheduler +
steps + resolution + prompt template + negative + LoRA(s) and strengths, stored as data and reused
verbatim for every asset in a set. Vary only the subject clause and the seed. Treat "approved
reference sheet" as a first-class checked-in artifact that new assets are diffed against.

### B4. Pixel art

Diffusion models produce *pictures of pixel art*, not pixel art: cells drift off-grid, cell widths
are uneven, edges are anti-aliased, palettes are unbounded.

- Recent paper stating the failure precisely: generated pixel art "fails to meet the basic
  requirements for grid alignment" https://arxiv.org/pdf/2611.40102 (and an evaluation harness,
  PixelBench: https://arxiv.org/html/2611.20628).
- Earlier AAAI/AIIDE work on GAN sprite generation already proposed **palette representation + a
  histogram loss** as the fix. https://ojs.aaai.org/index.php/AIIDE/article/download/21951/21720/26003
- Aliasing-aware, cell-controllable pixelization (SMU): https://ink.library.smu.edu.sg/cgi/viewcontent.cgi?article=8875&context=sis_research
- The practical, boring fix is a **deterministic post-process**: detect the true cell size, snap to
  the grid, quantise to a fixed palette, downsample to true resolution.
  https://github.com/KennethJAllen/proper-pixel-art · https://github.com/Retro-Diffusion/pixel-art-fixer

**Transferable mechanism.** If a project is pixel-art, the generator is a *concept* tool and the
authoritative asset is the output of a deterministic snap+quantise pass against a checked-in palette.
Acceptance check: image, upscaled from its true resolution by an integer factor, must be
byte-identical to the delivered file, and its colour count must be ≤ palette size. Both are trivial
to assert and neither can be faked.

### B5. Alpha / cutouts

- **LayerDiffuse** ("latent transparency") is the principled answer — native RGBA generation, ACM
  TOG. https://arxiv.org/abs/2402.17113 · https://dl.acm.org/doi/10.1145/3658150 ·
  diffusers port: https://github.com/rootonchair/diffuser_layerdiffuse
- In practice most asset pipelines still generate RGB on a flat background and **matte it out**
  (BiRefNet and similar) then normalise. A documented 300+-asset production run did exactly this —
  generate → cull candidates → BiRefNet cutout → normalise → place.
  https://bugattialpha.com/guide/archipelago-saga-build-5-ai-assets **[UNVERIFIED — personal devlog,
  but the stage breakdown is consistent with every other account.]**

**Transferable mechanism.** Alpha is a *pipeline stage with its own acceptance test*, not a prompt
instruction: assert the alpha channel exists, is not all-opaque, has no semi-transparent halo above a
threshold outside the mask boundary, and that the opaque bounding box matches the declared sprite
footprint.

### B6. 3D generation — can it ship?

**VRAM, from primary sources (this is the decisive constraint for a 16 GB card):**

- **Hunyuan3D 2.1** (Tencent): "It takes **10 GB VRAM for shape generation, 21 GB for texture
  generation and 29 GB for shape and texture** in total." Two models: Shape 3.3B, Paint(PBR) 2B.
  Takes **one** reference image per object — multi-view is not enabled by renaming a directory. The
  paint stage needs a CUDA toolkit, a C++ compiler, a custom rasterizer build, Real-ESRGAN weights
  and a pinned `bpy` 4.0.0 wheel for OBJ→GLB. https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1
  (licence is "Other"; third-party sources claim territorial exclusions (EU/UK/KR) — **[UNVERIFIED]**,
  read `LICENSE` before any use.)
  → **Shape fits in 16 GB. Texture does not.**
- **TRELLIS** (Microsoft, CVPR'25 spotlight, **MIT**): "An NVIDIA GPU with at least **16 GB** of
  memory is necessary", verified on A100/A6000, Linux only, needs CUDA toolkit to compile submodules
  (flash-attn, spconv, nvdiffrast, kaolin, diffoctreerast). Outputs Gaussians / radiance fields /
  meshes; `to_glb` applies **95 % triangle simplification** and bakes a 1024 texture.
  https://github.com/microsoft/TRELLIS · https://arxiv.org/abs/2412.01506
  → Right at our ceiling, with a heavy compiled-dependency install that would not survive the
  reproducible-container discipline this repo already has.

**Topology/riggability — the honest answer.** Neither project documents quad topology, a sensible UV
layout, real-world scale, or rigging; the READMEs simply don't claim it. Auto-retopology
(QuadriFlow, Instant Meshes, Quad Remesher) produces an even quad grid but has no concept of an
elbow, so edge loops do not land where deformation needs them. Auto-rigging exists — **UniRig**
(SIGGRAPH 2025, predicts skeleton *and* skinning weights, ~8 GB inference)
https://github.com/VAST-AI-Research/UniRig · https://dl.acm.org/doi/10.1145/3730930 — and its own
limitations section ties quality to training-data coverage. Mixamo's auto-rigger remains **bipedal
humanoids only**. https://helpx.adobe.com/creative-cloud/faq/mixamo-faq.html

**Verdict for this project:** image-to-3D is a **concept/greybox** tool, not a final-asset tool. It
cannot clear a Khronos-style audit profile on triangle count, UV layout, scale or pivot without a
manual retopo+UV pass, and it produces no usable skeleton for a named-bone Bevy clip. The existing
deterministic Blender greybox exporter is *better* for its job: it is byte-stable, it costs seconds,
and it already carries sockets.

### B7. Audio

- **Stable Audio Open 1.0** — gated weights, **Stability AI Community License**: free commercial use
  for organisations under **$1 M annual revenue**, enterprise licence above that.
  https://huggingface.co/stabilityai/stable-audio-open-1.0 · https://stability.ai/community-license-agreement
  The model card's own caveats: better at **sound effects and field recordings than music**, and
  "it is sometimes difficult to assess what types of text descriptions provide the best generations."
- Stability's own explainer states plainly that text-to-audio **generates no audio to picture** —
  no timecode, no video conditioning, output is a standalone file unrelated to any edit.
  https://stability.ai/explainers/ai-sound-effects-for-games-film-apps-guide
- Academic expressive-range study shows what actually varies run to run (e.g. thunderclap count and
  timing drift across five samples at the same prompt).
  https://arxiv.org/html/2510.27102
- **AudioCraft (MusicGen / AudioGen)**: code MIT, **weights CC-BY-NC 4.0**. Not shippable in a
  commercial game. https://github.com/facebookresearch/audiocraft
- Hit rate, from a hands-on production writeup of 30 generations with Stable Audio 3 Small-SFX:
  ~33 % usable as-is, ~37 % usable after processing, ~30 % rejected.
  https://note.com/ai_creative_log/n/n7d5d472f482e **[UNVERIFIED — single-author note, but it is the
  only quantified hit-rate I found that describes its method.]**

**Transferable mechanism.** Generative SFX fits the *slot-filling* role defined in A7 and nothing
else: for each declared slot, generate N candidates, auto-reject on measurable criteria (duration
window, peak/LUFS, silence head/tail, mono/stereo, sample rate), present survivors for a one-keystroke
human pick, record the winner's seed+prompt. Music and anything needing seamless loop points or
sync-to-action stays out: these models emit neither loop points nor timecode.

### B8. Provenance and reproducibility — the single most under-appreciated area

- ComfyUI embeds two JSON fields in output PNGs: `workflow` (full graph with layout) and `prompt`
  (the executed API prompt). https://docs.comfy.org/development/api-development/workflow-metadata
  **Crucially, the metadata does not include the model files, input assets, or custom-node packages**,
  so an embedded workflow is *not* a guarantee of reproducibility.
- And seeds do not survive upgrades. Comfy's maintainer, on an issue titled "Every update changes old
  image seeds": "even if ComfyUI itself hasn't changed at all, just a change in a dependency package
  like PyTorch can alter the results. To some extent, we need to accept this."
  https://github.com/comfyanonymous/ComfyUI/issues/3920
- Upstream confirmation: "Completely reproducible results are not guaranteed across PyTorch releases,
  individual commits, or different platforms." https://docs.pytorch.org/docs/stable/notes/randomness.html

**Transferable mechanism.** Treat a generated asset like a **build artifact with a lockfile, and
commit the artifact**. Sidecar record per asset: model file **sha256**, ComfyUI version, custom-node
set + commits, torch/CUDA versions, full API prompt JSON, seed, and the sha256 of the output. Then
assert the *intent* ("this file is what was approved") rather than the *process* ("re-running gives
this file"). This is the exact inverse of the greybox decision, where determinism justified excluding
output from git — and the contrast is itself the finding: **greybox geometry is regenerable so it is
gitignored; generated art is not reliably regenerable so it must be committed.**

### B9. Licensing, disclosure and player reaction

- **Steam** (primary text, Steamworks Content Survey §3): efficiency tooling is explicitly *not* the
  focus; what must be disclosed is AI used to create **content that ships and is consumed by players
  — artwork, sound, narrative, localization**. Two categories: **Pre-Generated** (reviewed like any
  other content, against the promise of no infringing content and consistency with marketing) and
  **Live-Generated** (same, plus you must describe your guardrails). Some survey answers cannot be
  edited post-approval without contacting Steam Support.
  https://partner.steamgames.com/doc/gettingstarted/contentsurvey
  Valve rewrote and relaxed this guidance in early 2026 to draw the tool/content line more clearly:
  https://www.gamedeveloper.com/business/valve-tweaks-and-clarifies-ai-disclosure-rules-for-steam
  Scale: ~20 % of 2025 Steam releases disclosed generative AI, an ~800 % year-on-year rise.
  https://www.videogameschronicle.com/news/steam-games-disclosing-generative-ai-use-are-up-800-this-year
- **US Copyright Office, Part 2: Copyrightability** (Jan 2025): purely machine-generated material is
  not protected; human-authored contributions, creative selection/arrangement and creative
  modification of AI output *are*.
  https://www.copyright.gov/ai/Copyright-and-Artificial-Intelligence-Part-2-Copyrightability-Report.pdf ·
  https://blogs.loc.gov/copyright/2025/02/inside-the-copyright-offices-report-copyright-and-artificial-intelligence-part-2-copyrightability
  → Practical reading for a solo dev: raw generated assets are likely unprotectable individually;
  the game as a compilation, and any asset you meaningfully reworked, are protectable. That argues
  for a recorded **human-edit step** per shipped asset, not just a prompt.
- **Player reaction is measurable, not anecdotal.** Peer-reviewed Steam review analysis identifying
  themes including a "Perceived Quality Deficit": https://dl.acm.org/doi/10.1145/3831347
  Concrete incidents: Pearl Abyss admitted AI art in *Crimson Desert* and promised replacement
  (https://www.polygon.com/crimson-desert-ai-art ·
  https://www.engadget.com/gaming/crimson-desert-developer-apologizes-and-promises-to-replace-ai-generated-art-183716439.html);
  *The Roottrees are Dead* **replaced** its AI art with a human illustrator for the commercial
  release and succeeded (https://www.theverge.com/ai-artificial-intelligence/686651/roottrees-ai-original-illustrator-replacement).

---

## What failed / what to avoid

1. **Interlocking tilesets from diffusion.** Boris's parallel-denoise + shared-GroupNorm approach is
   the most sophisticated public attempt and still shows seams and degraded detail; latent-space
   consistency does not survive VAE decode. Don't build on it.
   https://www.boristhebrave.com/2025/02/04/generating-tilesets-with-stable-diffusion/
2. **IP-Adapter as a consistency mechanism.** The paper itself says it cannot hold subject identity;
   users report it fights ControlNet and leaks pose/lighting/background. It is a mood tool.
3. **"Pixel art" prompts.** Output is never on a grid and never palette-bounded. Without a
   deterministic snap+quantise stage you are shipping fake pixel art that falls apart at native res.
4. **Trusting an embedded ComfyUI workflow as a reproducibility record.** It omits model files, input
   assets and custom nodes, and a torch bump changes pixels anyway (ComfyUI #3920, PyTorch docs).
5. **Image-to-3D as final assets.** No quads, no UV plan, no scale, no rig — and on our card
   Hunyuan3D's texture stage (21 GB) simply does not fit; TRELLIS sits exactly at 16 GB with a heavy
   compiled-CUDA install.
6. **FLUX [dev] / Kontext [dev] for a game you will sell.** Non-commercial model licence. Nearly every
   consistency tutorial online uses it. schnell (Apache-2.0) is the correct branch, and it is what is
   already installed.
7. **MusicGen / AudioGen weights in a shipped game.** CC-BY-NC 4.0.
8. **Generative music, and SFX that must sync or loop.** No timecode, no loop points; Stability says
   so in its own explainer.
9. **Assuming generated art is invisible to players.** It is not; there is peer-reviewed evidence of
   detection and negative-review clustering, and multiple studios have reversed course after release.
10. **Hosted nodes masquerading as built-ins.** `PatinaMaterialNode` is documented on docs.comfy.org
    like a core node but calls a provider. On this machine, `--allow-spend`/cloud is already
    forbidden by skill policy — the generic failure mode is a workflow that silently bills.
11. **Prose style guides for agents.** The pre-LLM industry solved style consistency with master
    materials, grids, naming schemas and *linters*. A paragraph telling an agent "keep the style
    consistent" has no enforcement surface and will not survive twenty assets.

---

## Ranked: highest-value items for THIS project

1. **Audit-profile gate for every exported `.glb`** (Khronos glTF Asset Auditor, Apache-2.0, JSON
   profile, CLI). Mirrors `docs_check.py` exactly: schema as data, mechanical pass/fail. Checks scale,
   clean root transform, triangle budget, texel density, UV 0–1, inverted/overlapping UVs. This is the
   single mechanism that makes agent-produced art reviewable at all.
2. **Written, asserted glTF export + naming contract**, extending the existing socket test: axis
   convention (Bevy #5670/#19686), grid multiples, pivot rule, bone names from a checked-in manifest
   because Bevy binds animation by node *name*.
3. **Provenance sidecar + commit the artifact.** Model sha256, ComfyUI version, node-pack commits,
   torch/CUDA, API prompt JSON, seed, output sha256. Generated art is *not* reliably regenerable
   (ComfyUI #3920), so unlike greybox output it must be committed, and the decision note should say
   why the two differ.
4. **Tileable texture path on what we already own**: ComfyUI native `Seamless Tiling` +
   `Seamless Tiling (VAE)` (Flux.1 supported) with an **`Offset Image` seam check as an automated
   acceptance metric**. Blocked on upgrading ComfyUI 0.45.0 → ≥ 0.49.0.
5. **Comfy Tatami for albedo → PBR maps** — the only open-weight, Apache-2.0, commercially shippable
   material estimator. Budget for a large download; expect to hand-author metalness; verify the
   normal-map green-channel convention against glTF; height is per-sample normalised so absolute
   depth must be a material-spec constant.
6. **Style-lock record as a first-class artifact**: checkpoint + VAE + sampler + scheduler + steps +
   resolution + prompt template + LoRA set, reused verbatim across an asset set, with only the subject
   clause and seed varying. This is the Substance "master material" idea in diffusion clothing.
7. **Licence policy fixed up front**: schnell (Apache-2.0) only for shipped imagery; Stable Audio Open
   only under the $1 M Community-License threshold; no AudioCraft weights; no FLUX [dev]/Kontext; no
   research-only CHORD. Record the licence per asset in the same sidecar as the seed.
8. **Audio as declared slots, not prompts** (A7 + B7): a parameter map and a finite variant list with
   per-slot acceptance criteria (duration, loudness, head/tail silence), N candidates auto-filtered,
   human picks one. No music, no loops, no sync.
9. **Image-to-3D scoped to concept/greybox only**, documented as a decision with the VRAM numbers
   (Hunyuan3D 10/21/29 GB; TRELLIS ≥ 16 GB) so it is not relitigated every month.
10. **Steam disclosure + a recorded human-edit step** per shipped generated asset — required by the
    Content Survey, and the thing the Copyright Office report says converts unprotectable output into
    protectable work.

---

## For other slices

- **AgentArchitecture / GameVerification**: the Khronos auditor's *Audit Profile* pattern (JSON
  schema → pass/fail/not-tested report) is a general-purpose shape for any agent-produced artifact,
  not just meshes; it is the same idea as `docs_check.py` and as a RON scenario `RunReport`.
- **LlmGameDev**: the peer-reviewed Steam-review study (https://dl.acm.org/doi/10.1145/3831347) and
  the Steam Content Survey text are project-level policy inputs, not just art-slice ones.
- **GameProduction**: Far Cry 5's "human authors the curve, the tool generates the world" division of
  labour is a production-methodology finding as much as an art one.
