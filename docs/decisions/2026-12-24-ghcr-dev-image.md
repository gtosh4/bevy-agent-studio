---
kind: decision
status: decided
date: 2026-12-24
title: "The dev image is published to GHCR and pulled by default"
tags: [build, container, ci, release]
---

# The dev image is published to GHCR and pulled by default

**Decision:** `container/Containerfile` is built by `.github/workflows/image.yml` and pushed to
`ghcr.io/gtosh4/bevy-dev` with three tags: `0.20` (the Bevy minor series this toolkit targets),
`latest`, and the full commit SHA. `scripts/env/dev.sh` defaults to `ghcr.io/gtosh4/bevy-dev:0.20`
and resolves it in one order: `$BEVY_DEV_IMAGE` verbatim if set, else the local copy, else a pull,
else a local build tagged as the same reference. `BEVY_DEV_NO_PULL=1` skips the pull.

**Rationale:**

- The image is ~2.5 GB of Fedora, a pinned Rust toolchain and Vulkan userspace. Every machine and
  every CI run rebuilding it is minutes of dnf and rustup for a byte-identical result.
- A series tag rather than a floating one: `0.20` moves with the toolkit inside Bevy 0.20.x, so a
  Bevy major bump cannot silently change the toolchain under an existing game repo. `latest` stays
  for convenience and the SHA tag makes any run reproducible after the fact.
- `$BEVY_DEV_IMAGE` is never built or pulled over: if someone pins a reference, substituting a
  locally built image of the same name would be the worst possible failure mode. Missing is an
  error with instructions instead.
- The pull is best-effort and falls back to a local build, so the toolkit still works offline, on a
  fork without package access, and before the first image is ever published. Every branch prints
  one line to stderr, because the fallback costs the user minutes and they should know why.
- `provenance: false` / `sbom: false` in the publish workflow: the extra buildx manifests are not
  needed here and rootless podman — the primary consumer — handles the plain image manifest best.
- CI runs the Python gates and the CPU/lavapipe smoke run only. GPU smoke needs a real NVIDIA
  device and distrobox, which no GitHub-hosted runner has; it stays a workstation gate.

**Verified:** With the image present locally as `ghcr.io/gtosh4/bevy-dev:0.20`,
`BEVY_DEV_NO_PULL=1 scripts/env/dev.sh --cpu cargo --version` prints the container's
`cargo 1.98.1` without pulling or rebuilding, and `just smoke-cpu` reports
`SMOKE adapter=llvmpipe … device_type=Cpu` and exits 0. `scripts/env/doctor.sh` exits 0 and reports
the resolved reference with its provenance: `from registry` only when the image carries a repo
digest and no parent in the local store, because podman — unlike docker — gives a locally built
image a repo digest too. Both workflow files parse under `yaml.safe_load`; they have not been
executed, since the repo has no remote yet.

**Notes:** The publish workflow triggers only on `container/**` and on itself, so routine toolkit
commits do not republish the image. Bumping `RUST_VERSION` in the Containerfile is therefore the
deliberate way to ship a new toolchain.
