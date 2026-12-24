---
kind: decision
status: decided
date: 2026-12-24
title: "Builds run in a container; GPU runs go through distrobox, not podman CDI"
tags: [build, container, gpu, rendering]
---

# Builds run in a container; GPU runs go through distrobox, not podman CDI

**Decision:** The toolkit ships one image (`container/Containerfile`, Fedora 45 + pinned Rust
1.98.1). Deterministic headless rendering runs under rootless podman with lavapipe; real-GPU
runs enter the same image through `distrobox --nvidia`. Host, podman and distrobox share one
`CARGO_HOME` and one `target/`.

**Rationale:**

- The workstation is Bazzite (image-based Fedora). Layering build dependencies with rpm-ostree
  costs a reboot per change; a container keeps the host clean and makes the environment
  portable to CI and other machines.
- lavapipe inside the image gives byte-stable, driver-independent rendering. That converts
  golden-image tests from a flaky review artifact into a real gate — the thing neither prior
  project (`exergon`, `instar`) solved.
- Rootless podman with the host CDI spec (`/etc/cdi/nvidia.yaml`) is **not sufficient for
  Vulkan**. Measured: `nvidia-smi` works once `--userns=keep-id --security-opt=label=disable`
  are set, but `vkCreateInstance` fails with `ERROR_INCOMPATIBLE_DRIVER`; the loader reaches
  `vk_icdGetInstanceProcAddr` in `libGLX_nvidia.so.0` and gets no `vkCreateInstance`. All 24
  `libnvidia-*.so.620.85.02` files are present and `/proc/driver/nvidia/params` is readable, yet
  the driver stops loading before `libnvidia-glvkspirv`/`libnvidia-rtcore`, which the host loads.
  `distrobox create --nvidia` on the same image reports both the RTX 4060 Ti and llvmpipe.
- Mount at the host path, not `/work`: cargo fingerprints embed absolute manifest paths, so a
  differing mount point rebuilds every dependency when work moves between podman and distrobox.
- Select `mold` by PATH (`-fuse-ld=mold`) rather than absolute path, so the host's brew build and
  the container's `/usr/bin/mold` yield the same rustflags string and share artifacts.

**Verified:** `fixtures/smoke` (Bevy 0.20.1, `DefaultPlugins` minus `WinitPlugin`, no window) builds
in 2m07s in the container and reports `adapter=llvmpipe … device_type=Cpu` under `--cpu` and
`adapter=NVIDIA GeForce RTX 4060 Ti … device_type=DiscreteGpu` under `--gpu`. Five consecutive
`--cpu` runs passed.

**Notes:** Bevy apps intermittently crash in driver teardown after a clean `AppExit` (SIGSEGV on
both NVIDIA and llvmpipe, one SIGABRT), reproducing on the host too. `scripts/env/run_app.sh` judges
runs by a success marker and expected files, tolerating a crash signal only after the marker.
This is a workaround for a driver bug, not a harness bug; revisit on driver updates.
