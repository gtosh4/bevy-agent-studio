# Slice: automated verification and testing for games

Research notes, 2026-12-24. Scope: making game behaviour mechanically checkable, with an eye on a
solo dev + agents driving a Bevy 0.20 project through a container harness (lavapipe CPU Vulkan,
marker-judged headless runs, scenario runner to be built).

Verification status is marked per item. "Read" = I fetched and read the primary source.
"Abstract only" = I read a search result / abstract but not the full paper.

---

## 0. The one-paragraph version

Nothing about this problem is new, and the pre-LLM answers are much better than the LLM ones. The
load-bearing techniques are: (1) make the simulation deterministic and check a **state hash**, not
pixels (Factorio has done exactly this since 2014); (2) write cheap *scenario* tests that spawn a
tiny world, tick it, and poll for a condition with a timeout (Sea of Thieves "actor tests", Minecraft
GameTest, Bevy's `MinimalPlugins` pattern); (3) treat screenshots as *change detection for humans*,
never as correctness, with per-platform baselines and a perceptual metric (wgpu/FLIP, Bevy/Pixel
Eagle, Mesa/tracie); (4) have an explicit flaky-test policy *before* you have flaky tests, because
the usual way a game test suite dies is retry → ignore → disable (Mesa and Rare both documented their
policies, and both are harsh); (5) measure performance with instruction counts, not wall time, on any
shared/virtualised runner.

---

## 1. Why testing games is hard — the real engineering writing

- **Bevy Book, "Testing Bevy Apps"** — https://bevy.org/learn/book/development-practices/testing/
  (read, full). The best single statement of the problem for our exact stack. It names the three
  blockers for game integration tests (needs graphics; needs input; failure conditions are subjective),
  and in "Testing Graphical Output" it enumerates exactly what breaks pixel comparison: animation,
  particles, physics, asset-load ordering, float differences across vendors. Its closing advice is the
  thesis of this whole slice: *"visual regression testing is for unexpected changes, not for
  correctness"* and *"can this be tested without looking at pixels?"*
- **"A Survey of Video Game Testing"** (Politowski, Petrillo, Guéhéneuc), arXiv 2103.06431 (abstract +
  TOC read). Academic survey of game-testing literature and GDC talks; useful mostly as a map of the
  field and evidence that the industry's own talks (not papers) are where the real practice lives.
- **Float determinism is the root cause behind a surprising share of "non-deterministic" game bugs.**
  Primary sources that are specific rather than hand-wavy:
  - Box2D, "Determinism" — https://box2d.org/posts/2024/08/determinism (read, skimmed). Distinguishes
    *same binary, same machine* determinism (achievable, what replays need) from *cross-platform*
    determinism (requires disabling FMA, avoiding libm, controlling compiler fast-math).
  - Osmos postmortem, "Osmos, Updates, and Floating-Point Determinism" —
    https://www.gamedeveloper.com/programming/osmos-updates-and-floating-point-determinism
    (search snippet only; the usable detail is the method: log a stream of numbers from each platform
    and bisect the first divergence).
  - "Cross-Platform Determinism", GDC 2024 slides —
    https://media.gdcvault.com/gdc2024/Slides/GDC+slide+presentations/Pollard_Bradley_CrossPlatformDeterminism+2024-03-26+09.34.19.pdf
    (snippet only; headline claim is "multiple platforms = multiple compilers", robustness over speed,
    fixed-point as the escape hatch).
  - "Minimizing the Pain of Lockstep Multiplayer" —
    https://www.gamedeveloper.com/programming/minimizing-the-pain-of-lockstep-multiplayer
    (snippet only; notable for the honest line that nobody claims float lockstep across architectures
    is an easy path).

  **Transferable mechanism:** single-machine, single-binary determinism is cheap and is all a replay/
  regression harness needs. Do not pay for cross-platform bit-determinism unless lockstep networking
  demands it — and if we ever do, the test is a logged number stream plus first-divergence bisect.

---

## 2. Pre-LLM / non-LLM prior art

### 2.1 Deterministic simulation + state hashing (highest value for us)

- **Factorio, FFF #60 "Tests all around" (2014)** — https://www.factorio.com/blog/post/fff-60 (read,
  full). The key paragraph, verbatim in substance: integration tests create a small map, place objects,
  run updates, assert conditions; and *"after every test (and sometimes in the process of it as well) a
  crc check is made against the set of presaved crc values (these are simply regenerated when the game
  logic changes). This means that if a bug is introduced that would break determinism ... we will find
  out just by running the test suite."* They also list a unit test whose entire job is "floating point
  operations give the same result on all our architectures".
  **Transferable mechanism:** every scenario step emits a CRC/hash of the simulation state; the
  expected hashes live in the scenario file and are regenerated deliberately when logic changes. This
  converts "did anything in the sim change?" into a single byte-comparison, and it is *free* once a
  scenario runner exists.
- **Factorio desync tooling, FFF #158 / #188 / #340** — https://www.factorio.com/blog/post/fff-158,
  /fff-188, /fff-340 (snippets read). The production practice: when a desync occurs, both peers dump
  full game state, the server diffs the two dumps and ships a *desync report* that a developer can open
  without reproducing anything. FFF #370 (Switch port) documents cross-platform determinism being held
  as a hard requirement across PC/Switch.
  **Transferable mechanism:** when a scenario's hash mismatches, don't just fail — dump both the
  expected-state digest tree and the actual one at increasing granularity (world → per-system → per
  component type) so the *first differing subsystem* is in the failure output. An agent can act on
  "ChunkLoader state diverged at tick 412"; it cannot act on "hash mismatch".
- **FoundationDB deterministic simulation testing** — https://apple.github.io/foundationdb/testing.html
  (read), CACM paper https://cacm.acm.org/research/foundationdb-a-distributed-key-value-store (read
  excerpt), Will Wilson's Strange Loop talk https://www.youtube.com/watch?v=4fFDFbi3toc (not watched;
  widely cited). The design rules that transfer: all code deterministic, no ambient concurrency, all
  I/O and time behind a shim, every run keyed by a seed so a failure is a *reproduction recipe*, and
  randomised fault injection via `BUGGIFY` (https://transactional.blog/simulation/buggify, read) —
  explicit, named, probabilistic "do the unhelpful-but-legal thing here" hooks sprinkled in production
  code paths and enabled only in simulation.
  **Transferable mechanism (two):** (a) a failing scenario is reported as `seed=…` + scenario id and
  nothing else is needed to reproduce it; (b) BUGGIFY-style hooks in our own systems — e.g. "asset
  loads one frame late", "input event arrives duplicated", "fixed-update runs twice this frame" — gated
  behind a devtools feature and driven by the scenario seed. This is the cheapest way to find the class
  of bug that only shows up on a slow machine.
- **`rr` record/replay debugging** (Mozilla) — https://rr-project.org/ (not re-read this session;
  well-established). Non-game analog of deterministic replay: record once, replay deterministically,
  reverse-execute. Relevant as the fallback when the bug is *outside* our deterministic sim (driver,
  allocator, threading).
- **Lockstep RTS determinism, general treatment** — Gaffer On Games, "Deterministic Lockstep"
  https://gafferongames.com/post/deterministic_lockstep/ (not re-read; canonical). Core idea we
  already half-have: the simulation is a pure function of (initial state, input stream), so an input
  stream *is* a test case and a replay file *is* a regression test.

### 2.2 Scenario / in-engine integration testing

- **"Automated Testing of Gameplay Features in Sea of Thieves", Robert Masella, GDC 2019** —
  slides+notes PDF: https://media.gdcvault.com/gdc2019/presentations/Masella_Robert_AutomatedTestingOf.pdf
  (read, full, 83 pages). This is the single richest source in the slice. Hard numbers and policies:
  - Test taxonomy and ratio: ~23,000 tests (100,000+ including asset audits). **70% "actor tests"**,
    ~5% integration tests (half of those networked), small numbers of performance, screenshot and
    bootflow tests. Actor:integration ratio about **12:1**.
  - Cost per test type: unit ≈ 0.1 s; map-based integration ≈ **20 s**. That ratio is why they invented
    actor tests — a unit test that may use engine object types (actors/components) and is *ticked
    manually* by the test, with no map load, no network, no asset pipeline.
  - **Golden-path rule:** integration tests cover only the success path of a feature; all failure and
    edge cases go to actor tests.
  - **Polling, not fixed delays:** their worked example shows a test breaking twice (deferred apply →
    one-frame delay; then an animation of unknown length) and concludes: remove fixed delays, poll each
    frame for the expected state with a generous timeout, because a fixed delay encodes an
    implementation detail and a long fixed delay wastes build-farm time.
  - **Flakiness policy:** auto-retry a failed test once; only a second failure turns the build red.
    Keep a weekly ranked list of top intermittent failures and staff the top of the list. A test that
    fails consistently is **quarantined** (still runs, cannot break the build, owner notified) and if
    not fixed within a time limit it is **automatically deleted** — "if engineers are unable to
    prioritise fixing a test, then what it's testing is probably not important enough".
  - **Screenshot tests** (from the speaker notes, which is the honest bit): "%age of pixels different
    and a manual test against last pinned for the non-deterministic visual tests. Often only every 1-2
    weeks between manual checks." Even a 200-person Microsoft studio only re-pins visual baselines by
    hand every week or two.
  - Lessons: automated testing is a *hindrance* while you're still finding the fun — they kept a
    separate prototype branch with no tests; they rarely wrote tests first; tests were written by the
    author of the change, after the change.
  **Transferable mechanisms:** the actor-test tier (in our terms: `World` + `run_system_once` +
  explicit tick, no `App`, no render, no asset server); golden-path-only for the expensive tier;
  poll-with-timeout instead of fixed frame counts; retry-once + quarantine + auto-delete.
- **Minecraft GameTest Framework** — Microsoft Learn
  https://learn.microsoft.com/en-us/minecraft/creator/documents/gametestgettingstarted and sample repo
  https://github.com/microsoft/minecraft-gametests (read listing/overview). A test = a *saved
  structure* (the physical environment and starting entities) + a script + a timeout + conditional
  success. Java Edition has since productised this as "test instance" blocks/definitions
  (https://minecraft.wiki/w/Test_instance_definition). NeoForge exposes the same to modders
  (https://docs.neoforged.net/docs/misc/gametest) and explicitly says the system is designed to run
  large numbers of tests in parallel.
  **Transferable mechanism:** the fixture should be *data*, not code — a serialised mini-scene (our
  RON scenario + a saved world snapshot) that a non-programmer (or an agent) can author and diff,
  with the assertion script separate from the fixture.
- **Bevy's own `bevy_ci_testing`** — config enum read at
  https://github.com/bevyengine/bevy/blob/main/crates/bevy_dev_tools/src/ci_testing/config.rs:
  `setup.fixed_frame_time` plus frame-indexed events `Screenshot`, `ScreenshotAndExit`,
  `NamedScreenshot(String)`, `AppExit`, `StartScreenRecording`, `StopScreenRecording`,
  `MoveCamera{translation,rotation}`, `Custom(String)` (delivered as a `CiTestingCustomEvent` message).
  **Transferable mechanism:** `Custom(String)` is the hook — our scenario runner can drive an existing
  Bevy binary from a RON file with zero bespoke plumbing, and the custom event string can carry a step
  name that game code interprets. `fixed_frame_time` is the officially blessed way to make frame N
  mean the same thing every run.

### 2.3 Visual / golden-image regression

- **wgpu** — docs https://github.com/gfx-rs/wgpu/blob/trunk/docs/testing.md (read) and the comparison
  implementation https://github.com/gfx-rs/wgpu/blob/trunk/tests/src/image.rs (read). Mechanics worth
  copying exactly:
  - Comparison is **perceptual** (`nv-flip`, NVIDIA's FLIP metric) producing a per-pixel error map,
    reduced through a weighted histogram pool; the assertion is `ComparisonType::Mean(f32)` or
    `Percentile{percentile, threshold}`. Their own doc comment: good starting thresholds are 0.01–0.1,
    and a high percentile (95/99%) is right for images that fail with large error in a small area.
  - Artifacts are named with the **backend + adapter name + driver string**
    (`{stem}-{backend}-{adapter}-{driver}-actual.png` / `-difference.png`), and the difference image is
    a magma-LUT false-colour error map. A missing reference file is *written*, not failed.
  - Zero checks configured = test fails (fail-closed against "someone removed the assertion").
  - Separately: `naga` snapshot tests and `wgpu-validation`/`noop`-backend tests do most of the actual
    coverage without touching a GPU — the GPU tier is deliberately thin.
- **Bevy's screenshot CI / Pixel Eagle** — workflow
  https://github.com/bevyengine/bevy/blob/main/.github/workflows/send-screenshots-to-pixeleagle.yml,
  case study https://pixel-eagle.com/blog/bevy-rendering-regressions-case-study (vendor blog — weak
  evidence, but the workflow file is primary), originating issue
  https://github.com/bevyengine/bevy/issues/15918. Model: screenshots are captured per commit **per
  OS/backend**, uploaded to an external service, compared against `main`'s run, and a bot comments on
  the PR with a link to the diff. Note what it is *not*: it does not fail the build on pixel diff; it
  reports a change for a human to classify.
  - Determinism prerequisites are visible in Bevy's own history: PR
    https://github.com/bevyengine/bevy/pull/16488 "Make some examples deterministic" — the fixes were
    **seeded RNG** and **fixed z-ordering** (i.e. unstable draw order between equal-depth sprites), and
    the verification method was literally running the same example 6× at `--fixed-frame-time 0.05
    --screenshot-frame 100` and `diff`ing the PNGs. That is a free technique: *prove* byte-stability by
    N repeat runs before you trust a baseline.
  - Testbeds (https://github.com/bevyengine/bevy/pull/17573) group many static scenes into one binary
    that steps through scenes and screenshots each — amortising process startup across many images.
- **Mesa CI "tracie"/piglit trace replay** — https://docs.mesa3d.org/ci/index.html (read),
  https://docs.mesa3d.org/ci/local-traces.html, trace lists e.g.
  https://github.com/mirror/mesa/blob/main/src/gallium/drivers/llvmpipe/ci/traces-llvmpipe.toml. This
  is the industrial version of our lavapipe assumption: an application trace is replayed and the
  rendered frame is reduced to **one checksum per (trace, device)**, stored in-tree. Not a threshold —
  an exact hash, because the device is pinned. Flake handling is explicit and documented policy:
  per-driver `*-flakes.txt` files, a Grafana "CI flakes" dashboard, automatic retry, and a stated
  budget — **"a given driver's test farm produces a spurious failure no more than once a week"**, with
  a 10–15 minute per-pipeline runtime budget and `DEQP_FRACTION` to subsample when over budget.
  **Transferable mechanisms:** (a) store a *checksum* per (scene, renderer) rather than a PNG when the
  renderer is pinned — diffs become one line and the repo stays small; keep the PNG only as a
  regenerable artifact; (b) adopt an explicit flake budget and a `flakes.txt` with an owner, rather
  than ad-hoc disabling; (c) a "only regressions fail" switch (Mesa's
  `allow_improvements_over_expectations`) so an unexpected *pass* doesn't block.
- **Where the byte-stable-lavapipe assumption actually breaks (important for us).** lavapipe/llvmpipe
  JIT-compile shaders with LLVM *tuned to the host CPU's feature set*, so output and even correctness
  can vary across machines with different vector ISAs. Evidence:
  - Mesa documents `GALLIUM_OVERRIDE_CPU_CAPS` (confirmed present in
    https://docs.mesa3d.org/envvars.html) and `LP_NATIVE_VECTOR_WIDTH`
    (https://docs.mesa3d.org/drivers/llvmpipe.html) precisely to pin/limit the CPU capabilities used.
  - Red Hat KB 6998839 (https://access.redhat.com/kb/6998839): the llvmpipe **shader cache is not
    invalidated** when a shared home directory moves between machines with different CPU features —
    i.e. stale JIT code silently reused. This is a real, documented cross-machine hazard, and our
    container harness mounting a cache dir could hit it.
  - Reported llvmpipe/lavapipe miscompiles tied to AVX-512 tuning on Zen4/5 with specific LLVM
    versions (https://github.com/NixOS/nixpkgs/issues/581063) — third-party issue report, treat as
    indicative not authoritative, but it matches the mechanism above.
  **Transferable mechanism:** pin determinism inputs in the container: set `GALLIUM_OVERRIDE_CPU_CAPS`
  (or `LP_NATIVE_VECTOR_WIDTH`) to a fixed baseline, give the Mesa shader cache a per-(mesa-version,
  cpu-caps) key or disable it (`MESA_SHADER_CACHE_DISABLE=true`), and record the mesa/LLVM versions +
  cpu-caps string in the baseline metadata so a baseline captured under different settings is rejected
  rather than silently compared. Prove byte-stability the Bevy way (N repeat runs, `diff`), on *the
  image we will actually gate on*, and re-prove it when the image tag changes.

### 2.4 Property-based, model-based and fuzz testing

- **Quviq QuickCheck, John Hughes, "Experiences with QuickCheck: Testing the Hard Stuff and Staying
  Sane"** — https://publications.lib.chalmers.se/records/fulltext/232550/local_232550.pdf (read
  excerpt), slides https://www.cse.chalmers.se/~rjmh/MGS2019/Day%201%20Lecture%20-%20Testing%20the%20Hard%20Stuff.pdf.
  The transferable idea is not "random inputs" — it's **stateful/model-based testing**: generate
  *sequences* of API calls, maintain a simplified model of the state, and check post-conditions of each
  call against the model. Hughes' AUTOSAR work found specification defects, not just code defects.
  **Transferable mechanism:** write a deliberately dumb model of a game subsystem (inventory,
  crafting queue, resource economy) in ~50 lines, generate random command sequences, and assert the
  real ECS systems agree with the model. Shrinking gives a minimal failing command sequence — which is
  exactly the artifact an agent can turn into a permanent scenario file.
- **proptest / quickcheck in Rust** — https://proptest-rs.github.io/proptest/ (not re-read;
  well-established) with `proptest-state-machine` for the model-based variant. Practical notes from
  general Rust practice: proptest persists failing seeds to a `.proptest-regressions` file, which is
  the same "failure = seed" idea as FDB. Serialization round-trip (`save → load → save` is a fixpoint)
  is the single highest-yield property for a game with saves.
- **Fuzzing save files / asset parsers** — `cargo-fuzz`/libFuzzer. Any format we load (RON scenario
  files, save games, kit specs for `greybox.py`) is an attack surface for *panics*, which in a Bevy app
  means a crash. Low effort, catches a real class of bug. (General practice; no game-specific primary
  source found worth citing.)
- **Soak testing**: the Mesa/Rare pattern of running the same suite continuously and tracking
  intermittents is the practical form. For a sim game the better form is the seed sweep we already have
  designed (`--seeds N`): run the same scenario across N seeds and fail on invariant violation or
  outlier pacing, not on exact values.

### 2.5 Automated playtesting bots (pre-LLM)

- **EA SEED, "Augmenting Automated Game Testing with Deep Reinforcement Learning"**, CoG 2020 —
  https://arxiv.org/abs/2103.15819, slides
  https://media.contentapi.ea.com/content/dam/ea/seed/presentations/seed-cog2020-augmenting-automated-game-testing.pdf
  (abstract + slides skimmed). Positioned explicitly as *augmenting* scripted bots: RL agents explore
  to find missing collision, stuck spots, and exploits — i.e. **coverage of state space**, not
  assertion of correctness. The slides quote ~10,000 env interactions/s vs ~10 actions/s for a human.
- **EA SEED, CoG 2023, "Technical Challenges of Deploying Reinforcement Learning Agents for Game
  Testing"** — https://www.ea.com/seed/news/cog23-challenges-deploying-rl-agents-game-testing
  (abstract only). The honest follow-up: it is about the cost of *deploying* RL into an existing
  scripted-bot pipeline. Treat "RL playtesting" as a large-studio capability, not a solo-dev one.
  **Transferable mechanism (small version):** a dumb random/scripted "monkey" that drives high-level
  *actions* (not pixels) for N seeded minutes and asserts only crash-freedom and invariants (nothing
  NaN, no entity below world floor, no unreachable state machine, frame time under budget). That is 2%
  of the work and most of the value of the bot literature for us.

### 2.6 Performance regression detection

- **Wall-clock benchmarking on shared runners is not gateable.** CodSpeed measured a **2.66%
  coefficient of variation between identical runs of the same benchmark on GitHub-hosted runners**
  (100 runs) — https://codspeed.io/docs/codspeed-or-in-house, and their walltime doc is explicit that
  it inherits neighbour-tenant noise (https://codspeed.io/docs/instruments/walltime). Vendor source,
  but the measurement is concrete and matches the independent write-up at
  https://pythonspeed.com/articles/consistent-benchmarking-in-ci, which shows instruction counts
  varying by single-digit *instructions* (2,270,492,391 vs 2,270,492,379) across runs where wall time
  varied ~1%.
- **Instruction counting is the noise-free substitute.** Valgrind Cachegrind/Callgrind
  (https://valgrind.org/docs/manual/cg-manual.html — "precise and reproducible", can diff runs);
  Rust-side wrappers `iai-callgrind`, `hotpath` (https://hotpath.rs/callgrind). Samsung's QA-Board
  writes the rule plainly: "count instructions instead of time ... shared cloud runners give the same
  count where their wall time differs" (https://samsung.github.io/qaboard/docs/benchmarking-in-ci).
  Caveat (from the same sources): instruction count is a *proxy* — it misses cache behaviour and
  allocation effects, and can move opposite to real time.
- **Industry framing:** Sea of Thieves had a small number of *performance tests* whose purpose was
  **trend detection** on load time, memory and framerate — not pass/fail thresholds (GDC 2019 PDF
  above). Rendering/engine lineage: `timedemo`-style fixed-input replays as both a determinism and a
  perf harness is as old as Quake.
  **Transferable mechanism:** two tiers. (a) In-CI gate: Cachegrind instruction counts on pure-sim
  benchmarks (criterion/divan harness run under callgrind, or iai-callgrind), gated with a few-percent
  threshold — deterministic even under lavapipe/podman. (b) Out-of-CI trend: run the deterministic
  scenario on the GPU box, record frame-time percentiles (p50/p95/p99 and *worst frame*, not mean) into
  a JSON `RunReport`, and plot over time; alert on trend, never fail the build.

### 2.7 Flakiness management as explicit policy (the thing that saves the suite)

Collected policies worth copying verbatim-ish, all from primary sources already cited:

| Policy | Source |
|---|---|
| Auto-retry once; only second failure is red | Sea of Thieves GDC 2019 |
| Weekly ranked list of top intermittent failures, staff the top | Sea of Thieves |
| Quarantine (runs, can't break build, owner pinged) → auto-delete if unfixed | Sea of Thieves |
| Per-driver `*-flakes.txt` in-tree + flake dashboard + "NEW flake" alerts | Mesa CI docs |
| Explicit budget: ≤1 spurious failure/week per farm; ≤10 min test runtime | Mesa CI docs |
| Subsample the suite (`DEQP_FRACTION=10`) rather than let it time out | Mesa CI docs |
| Improvements-over-expectations don't fail the job | Mesa CI docs |

---

## 3. Bevy-specific state of practice (2026)

- **Canonical unit/integration pattern:** `bevy/tests/how_to_test_apps.rs`
  (https://github.com/bevyengine/bevy/blob/main/tests/how_to_test_apps.rs, read in full) —
  `App::new()` + `MinimalPlugins`, manually insert `ButtonInput::<KeyCode>::default()`, spawn a fake
  `Window` entity, call `app.update()` once per frame, inject input by mutating the resource, assert on
  components. Note the explicit `clear()` step for `just_pressed` semantics — a real trap.
- **Tiers available (from the Bevy Book, in increasing cost):** plain methods on components (no ECS at
  all) → raw `World` + `World::get/query/write_message/trigger` → `World::run_system_once(_with)` →
  build a `Schedule` and `schedule.run(&mut world)` (needed to test ordering, `Local`s and change
  detection, which `run_system_once` silently breaks) → `App` + plugins + `app.update()` loop with an
  **iteration cap** ("run to completion with a cap", explicitly recommended).
- **Headless hygiene:** the Book's strongest structural advice — create the headless integration test
  *immediately* and keep it green, because removing an accidental render dependency a month later is
  much harder; use a `headless` feature that `.disable::<AudioPlugin>()`/`.disable::<UiRenderPlugin>()`
  rather than feature-gating compilation.
- **Known pain, from the issue tracker (all read as titles/bodies via search):**
  - "Provide a way to test Bevy App" — https://github.com/bevyengine/bevy/issues/2896 (2021, still the
    anchor issue).
  - "Automated end-to-end testing of Bevy apps" — https://github.com/bevyengine/bevy/issues/25894
    (opened ~3 months ago): proposes driving a running app over **BRP** (Bevy Remote Protocol) the way
    Playwright/Selenium drive a browser. This is the live direction and is *directly* relevant to an
    agent-driven harness — BRP gives an out-of-process agent a query/mutate handle on the live `World`.
  - "Support user interaction in `ci_testing`" — https://github.com/bevyengine/bevy/issues/13512 (CI
    runners have no keyboard/mouse; the `Custom` event exists partly for this).
  - "`ci integration-test` is not run in CI" — https://github.com/bevyengine/bevy/issues/19735: Bevy's
    own integration-test job isn't wired into CI. Evidence that even the engine struggles to keep this
    tier alive.
  - Third-party: `bitt` (Bevy Integration Testing Toolkit),
    https://github.com/haihala/Bevy-integration-testing-toolkit — record/playback input with an
    `Asserter::pass()` call from a game system. Small, unproven, but the *shape* (record a real play
    session, replay it as a test, game code signals pass) is right and matches our marker contract.
- **Bevy's own graphical CI** = example-showcase runner + `bevy_ci_testing` RON + lavapipe/xvfb on
  Linux, WARP on Windows, real Metal on macOS, screenshots to Pixel Eagle, bot comment on PR. Per the
  Book, treat `.github/workflows/` in bevyengine/bevy as the reference implementation.

---

## 4. LLM-based prior art

Honest summary first: **for *verification* specifically, the LLM literature is thin, young, and mostly
evaluated on toy or proprietary targets with no reproducible artifacts.** It is strongest as a
*generator of test cases and oracles-for-humans*, weakest as a *judge*. None of it replaces a hash.

- **"Towards LLM-Based Automatic Playtest"**, FSE 2025 — https://dl.acm.org/doi/10.1145/3696630.3728700
  (abstract only). States the blockers plainly: LLMs can't visually perceive game environments, and
  most approaches need game-specific instrumentation. Useful as a citation that the obvious approach
  doesn't work out of the box.
- **TITAN, "Leveraging LLM Agents for Automated Video Game Testing"** — https://arxiv.org/html/2509.22170
  (abstract/HTML skimmed). Claims 95% task completion and better bug detection on two commercial
  MMORPGs. **Weak evidence for us:** closed targets, no artifact, vendor-ish incentives, and the
  measured quantity is *task completion*, not defect-finding precision.
- **MIMIC** (personality-diverse LLM testers), ASE 2025 — https://arxiv.org/html/2510.01635 (abstract
  only). Reports comparable-to-human coverage on a *small* game and degradation on a larger one. The
  coverage framing (code-level + interaction-level) is the right metric; the honest reading is "works
  on small games".
- **SAGE** (semantic-aware gray-box regression testing, uses LLMs to prioritise tests against update
  logs) — https://arxiv.org/html/2512.00560v1 (abstract only). The *prioritisation* use is the most
  defensible LLM role in a test pipeline: it cannot produce a wrong verdict, only a wrong order.
- **BugCraft** (end-to-end crash bug reproduction for Minecraft from bug reports) —
  https://arxiv.org/html/2503.20036v2 (abstract read): **34.9% end-to-end reproduction with GPT-4.1**.
  Note the number: two thirds fail. As a *reproduction assistant* that is still useful; as an automated
  gate it is not.
- **"Automatic Bug Detection in LLM-Powered Text-Based Games Using LLMs"**, ACL Findings 2024 —
  https://aclanthology.org/2024.findings-acl.907.pdf (abstract only). Detects bugs from *player logs* —
  i.e. the LLM reads structured text output, not pixels. That is the shape that actually works.
- **The Bevy Book's own verdict on computer vision** (read, cited above) is the best skeptical source I
  found and it is engine-official: CV/VLM screenshot judging has high marginal cost, isn't trained on
  your art style, and **changes under you when the model version rolls** — which also silently
  invalidates every previously recorded verdict. Fine-tuning is "not for the faint of heart".

**Transferable mechanisms (narrow, defensible):**
1. LLM/agent **writes** scenarios and properties; the harness **judges** them deterministically. The
   model's output is checked-in data (RON scenario + expected hash), not a runtime verdict.
2. LLM **triages** a deterministic failure: given the first-divergence subsystem, the diff and the
   seed, propose a cause. Verdict still comes from the re-run.
3. LLM reads **structured run output** (RunReport JSON, event logs, invariant violations) rather than
   pixels — this is the one place the papers show real signal.
4. If a VLM ever judges a screenshot, it must be a **non-gating, recorded-with-model-version** advisory
   on a human-reviewed queue, exactly like Pixel Eagle's bot comment.

---

## 5. What failed / what to avoid

1. **Pixel-exact screenshot gating as a correctness check.** Universally retreated from: wgpu uses a
   perceptual metric with per-test thresholds; Bevy reports diffs to humans and doesn't fail the build;
   Rare manually re-pinned visual baselines every 1–2 weeks. If we gate on pixels, the first
   anti-aliasing or font change makes the whole suite red and someone disables it.
2. **Assuming a software renderer is a stable oracle across machines.** lavapipe JITs to host CPU
   features; the shader cache is not keyed by CPU features (Red Hat KB 6998839); vector-width tuning
   changes codegen. Byte-stability is a property of *(image, CPU caps, cache state)*, not of lavapipe.
   Pin it explicitly or the baseline rots silently on the next workstation.
3. **Fixed frame-count delays in behaviour tests.** The Sea of Thieves worked example breaks the same
   test twice this way. Poll-with-timeout or don't assert on timing at all.
4. **Map/App-level integration tests as the default tier.** 20 s vs 0.1 s, and they are the flakiest.
   Rare ended up with a 12:1 ratio in favour of the cheap tier and used the expensive tier for the
   golden path only. The Bevy Book independently reaches the same conclusion ("the best ECS is no ECS").
5. **Retry-until-green with no bookkeeping.** Retry is necessary (both Mesa and Rare do it), but only
   paired with flake tracking and a deletion/quarantine deadline. Retry alone is how a suite becomes
   decorative.
6. **Testing while you're still finding the fun.** Explicit Rare lesson: they kept an untested
   prototype branch. For us: scenario tests pin *mechanics that are decided*, and a design-churn agent
   must be allowed to delete scenarios wholesale, not "fix" them.
7. **RL/agent playtesting as a solo-dev QA strategy.** EA's own 2023 follow-up is about deployment
   cost. The cheap approximation (seeded action-level monkey + invariants) gets most of the value.
8. **LLM-as-judge for "does this look/feel right".** Non-reproducible verdicts, model-version drift,
   and per-run cost; the engine's own book says don't. Also: a judge that can be wrong in both
   directions cannot be a merge gate.
9. **Wall-clock perf gates in containers/CI.** ~2.7% CV on identical runs; a 5% regression is
   undetectable and a 3% "regression" is noise. Either count instructions or report trends off-gate.
10. **Letting `assert_eq!` on floats into sim tests.** Even single-machine determinism survives only if
    nothing re-orders accumulation (Bevy's own fix list: seeded RNG **and fixed z-ordering**); the
    stable assertion is a hash of quantised state or a tolerance-bounded invariant, not raw float
    equality across refactors.

---

## 6. Ranked: highest-value items for THIS project

1. **State-hash markers judged by the existing `--expect` contract.** Have the scenario runner print
   `SCENARIO <id> TICK <n> HASH <hex>` and a final `SCENARIO <id> OK HASH <hex>`. The existing marker
   contract already survives teardown SIGSEGV, so determinism regression testing costs us *nothing*
   new: the hash is just another marker to grep. (Factorio FFF-60; Mesa tracie checksums.)
2. **Seed-as-reproduction-recipe + BUGGIFY-style fault hooks.** Every scenario run is `(scenario, seed)`;
   failures report only that pair; a small set of named, seed-driven adversarial hooks (late asset load,
   duplicated input, double fixed-update) finds timing bugs a happy-path scenario never will.
   (FoundationDB.)
3. **Three explicit test tiers with a stated ratio, and the cheap one is the default.** Tier 1: plain
   functions / `World` + `run_system_once`. Tier 2: `Schedule`/`App` + `MinimalPlugins` ticked N times
   with an iteration cap. Tier 3: full binary under `run_app.sh` with a RON scenario + markers. Target
   something like Rare's 12:1 and write the ratio into the agent instructions, or agents will default to
   tier 3 because it reads as "more real".
4. **Poll-with-timeout as the only sanctioned way to wait**, mirroring the planned `advance_until`
   predicate. Ban fixed frame-count sleeps in scenario steps outright; make `advance_until(pred,
   max_ticks)` the primitive and have the failure message include the predicate's last observed value.
5. **A flake policy written down before the first flake**: retry once, in-tree `flakes.txt` with owner
   and date, quarantine → delete after a deadline, and a stated budget (e.g. ≤1 spurious failure per
   week). This is the single biggest determinant of whether the suite exists in six months. (Mesa +
   Rare, independently.)
6. **Pin the lavapipe determinism inputs and prove byte-stability the Bevy way.** Set
   `GALLIUM_OVERRIDE_CPU_CAPS`/`LP_NATIVE_VECTOR_WIDTH` and disable or CPU-caps-key the Mesa shader
   cache in `dev.sh`; record mesa/LLVM version + caps in baseline metadata; validate with N repeat runs
   + `diff` (Bevy PR #16488's exact method) rather than assuming.
7. **Screenshots as advisory change-detection, never as a gate.** Store a *checksum* per (scene,
   renderer-fingerprint) for the pinned lavapipe path; keep FLIP (`nv-flip`) with
   `Percentile{0.95, …}`-style thresholds for the GPU path; emit the magma difference image as an
   artifact; route the verdict to a human/agent review queue. (wgpu + Pixel Eagle.)
8. **Model-based property tests for one or two sim subsystems**, with failing seeds persisted as new
   scenario files. This is the mechanism that lets an agent *generate* tests whose correctness doesn't
   depend on the agent being right — the model is tiny and reviewable, and shrinking produces the
   minimal repro. (QuickCheck/Quviq; proptest-state-machine.)
9. **Instruction-count perf gate + off-gate frame-time trend.** Callgrind/iai-callgrind on sim
   benchmarks inside the deterministic container for the gate; `RunReport` frame-time percentiles
   (p95/p99/worst, never mean) from the GPU path for trend. (CodSpeed/QA-Board/Cachegrind; Rare's
   perf-as-trend.)
10. **Watch BRP-based end-to-end testing (bevy#25894).** If Bevy lands a Playwright-like remote
    protocol for apps, an out-of-process agent gets query/mutate access to the live `World` — which
    would be a better substrate for agent-driven scenario authoring than anything we'd build. Low cost
    to track; high cost to duplicate.

---

## For other slices

- **AgentArchitecture:** bevy#25894 (BRP as a Playwright-for-Bevy) plus our existing markdown-outline
  MCP suggests a natural second MCP server: a *live-app* MCP that queries/mutates a running game's
  `World` over BRP. That is an architecture decision, not a testing one.
- **GameProduction:** Sea of Thieves' process numbers are production evidence, not just test evidence —
  2 weeks → 1.5 days to verify a build, 50 → 17 testers, peak bug count 214 vs ~3000, and the
  submit-gate rule "no submits while the build is red; every change ships with its test".
  https://media.gdcvault.com/gdc2019/presentations/Masella_Robert_AutomatedTestingOf.pdf
- **GenerativeArt:** deterministic asset pipelines want the same treatment as sims — content-hash the
  exported `.glb` and store the hash, which is what `greybox.py` already achieves and should assert.
- **LlmGameDev:** the LLM-game-testing papers (TITAN, MIMIC, SAGE, BugCraft) are mostly evaluated on
  closed targets with non-reproducible artifacts; if that slice is tallying evidence quality, these are
  examples of "published but weak".
