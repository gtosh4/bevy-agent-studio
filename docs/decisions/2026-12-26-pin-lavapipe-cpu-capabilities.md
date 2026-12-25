---
kind: decision
status: decided
date: 2026-12-26
title: "Pin lavapipe's CPU capabilities and shader cache; a visual check asserts a hash only within one pin"
tags: [rendering, determinism, container, testing]
---

# Pin lavapipe's CPU capabilities and shader cache

**Decision:** `scripts/env/dev.sh --cpu` pins `GALLIUM_OVERRIDE_CPU_CAPS=sse4.1`,
`LP_NATIVE_VECTOR_WIDTH=256` and `MESA_SHADER_CACHE_DIR=target/mesa-cache/<caps>-<width>`
alongside the existing lavapipe ICD pin. `fixtures/render` renders one fixed scene headlessly
and `scripts/env/determinism.py` measures stability; both the pin and its absence are measured
rather than argued.

The pin lives in `dev.sh`, not in `container/Containerfile`, because it is a property of the
deterministic *mode* rather than of the image: `--gpu` enters the same image through distrobox
and must not inherit a software-rasteriser setting, and changing the pin must not require
rebuilding and republishing a tagged image.

## Why

lavapipe JIT-compiles shaders with LLVM tuned to the CPU it detects, so the image alone does not
fix the output; Mesa documents `GALLIUM_OVERRIDE_CPU_CAPS` (envvars.html) and
`LP_NATIVE_VECTOR_WIDTH` (drivers/llvmpipe.html) for exactly this. The shader cache is not keyed
on those CPU features (Red Hat KB 6998839), so a cache that moves between machines can hand back
code compiled for a different CPU. Mesa's own CI reduces a replayed trace to one checksum per
(trace, device) precisely because the device is pinned; ours was not. The N-runs-and-diff method
is Bevy's own qualification for a screenshot baseline (bevyengine/bevy#16488). Sources are in
`research/game-verification.md`, *Visual / golden-image regression*.

`sse4.1` is the widest capability level every x86-64-v2 machine has, so a CI runner and this
workstation compile the same code. The 256-bit vector width is not a CPU requirement: it is the
logical vector width LLVM targets, and SSE4.1 codegen runs it on a machine with no AVX at all.

## Verified

Host: AMD Ryzen 9 5950X (Zen 3: AVX2, no AVX-512), 32 threads. Image `ghcr.io/gtosh4/bevy-dev:0.20`
(Fedora 45), Mesa 26.3.2, LLVM 23.1.6, Bevy 0.20.1, wgpu 30.0.2, lavapipe via
`lvp_icd.x86_64.json`. `scripts/env/determinism.py --runs 5`, 640x360, 12 renders in 42s:

```
  pinned run 1/5  5f42bf973446a250  distinct=65
  ... runs 2-5 identical ...
  contrast run 1/5  eed914506c500262  distinct=65
  ... runs 2-5 identical ...

pinned: RENDER ok path=.../pinned-5.png size=640x360 caps=sse4.1 vector_width=256 distinct=65
pinned: sha256 5f42bf973446a250c37d64862758996ea271b8ad95c626b9961239a333e96672
contrast: RENDER ok path=.../contrast-5.png size=640x360 caps=avx vector_width=256 distinct=65
contrast: sha256 eed914506c500262a2703d1a7c2055867782ad33067a03fa195fd34c17370820
pin is load-bearing: yes, hashes differ
shared cache, pinned read: sha256 5f42bf973446a250c37d64862758996ea271b8ad95c626b9961239a333e96672
shared cache: no stale reuse observed; the pinned pixels came back
```

- **Byte-stable under one pin: yes.** 5/5 identical under `sse4.1`, 5/5 identical under `avx`.
- **The pin changes the pixels: yes.** The two series differ. Decoded and compared pixel by
  pixel: **7640 of 230400 pixels differ (3.32%), and every differing channel differs by exactly
  1/255.** Rounding in shader arithmetic, not a different image.
- **The override reaches the driver.** `GALLIUM_DUMP_CPU=1` inside the container reports
  `has_sse4_1 = 1, has_avx = 0, has_avx2 = 0, has_f16c = 0` under the pin, against
  `has_avx = 1, has_avx2 = 1, has_f16c = 1` with the variable unset.
- **Cache state does not change the output here.** Deleting `target/mesa-cache/sse4.1-256` and
  re-running gave the same digest as the warm run, `5f42bf97…`.
- **Blank frames cannot pass.** `--warmup 0` captures before the pipelines exist and the fixture
  prints `RENDER FAILED blank frame caps=sse4.1 vector_width=256`; `run_app.sh` then reports
  `marker 'RENDER ok' not in output`. `determinism.py` additionally fails a series whose frames
  hold fewer than 16 distinct pixel values, and `tests/test_determinism.py` holds that verdict.

## Where it does not hold

- **`LP_NATIVE_VECTOR_WIDTH=128` does not render at all.** At 128 bits lavapipe still advertises
  `VK_KHR_cooperative_matrix` but reports `cooperativeMatrix = false` (and `subgroupSize = 4`
  against 8 at 256); wgpu 30.0.2 requests the feature whenever the extension is present, and
  `vkCreateDevice` fails before the first frame: *wgpu-hal invariant was violated (usage error):
  Requested feature is not available on this device*, panicking in `Adapter::open`. The narrowest
  pin is therefore not the safest one, and 128 is not available as a fallback.
- **`GALLIUM_OVERRIDE_CPU_CAPS=avx` is not a clamp to AVX1.** Under it the dump still shows
  `has_avx2 = 1` and `has_f16c = 1` — on this host it reproduces the inherited capabilities
  exactly, which is what makes it the right contrast series but means "avx" names a floor-ish
  level, not a ceiling. Only `sse4.1` and below were observed to actually disable features.
- **The documented stale-cache hazard did not reproduce.** Rendering under the pin into a cache
  warmed by the contrast pin returned the *pinned* digest, not the contrast one, so Mesa 26.3.2
  did not hand back the other pin's code. The per-pin `MESA_SHADER_CACHE_DIR` is therefore
  insurance against a documented hazard this configuration does not exhibit, not a fix for an
  observed one. It costs nothing but a recompile when the pin changes, and it is what makes the
  cache location an explicit fact rather than wherever `HOME` happened to point.
- **Nothing here is evidence about another CPU.** Every number above comes from one Zen 3 host.
  The pin is the mechanism by which a second machine *could* agree; that it does is unmeasured
  until a second machine runs the same command.

## What a visual check may assert

- **May:** an exact digest, compared only against a baseline captured under the same pin, the
  same image tag and the same Mesa/LLVM version. The pin is part of the baseline's identity;
  record `caps`, `vector_width` and the Mesa/LLVM strings with it, and reject a comparison across
  differing metadata instead of reporting a diff nobody can explain.
- **May:** repetition. Within one pin the same scene is byte-identical, so a flake is a real
  change, and a single run is enough — no retry budget is needed for the renderer itself.
- **May not:** an exact digest across pins, hosts or image tags. A capability change that no code
  review would notice moved 3.3% of the pixels.
- **May not:** "the frames matched" as proof the renderer drew anything. Identical blank frames
  match perfectly; a check that does not also assert content asserts nothing.
- **Consequence for golden images:** cross-pin comparison has to be perceptual, and the observed
  cross-pin error — 1/255 on 3.3% of pixels — sits far below the 0.01–0.1 mean-error thresholds
  wgpu's own harness suggests. A perceptual gate survives a pin change; an exact-hash gate does
  not, and that is the trade the pin is buying down.

## Reproducing

```
scripts/env/determinism.py --runs 5          # pinned series, contrast series, shared cache
scripts/env/determinism.py --runs 5 --no-contrast --caps sse2   # any other pin
python3 tests/test_determinism.py -q         # the verdict, without a renderer
```

`fixtures/render` writes `tmp/determinism/*.png`; frames are regenerable and not committed.
