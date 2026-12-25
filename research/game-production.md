# Slice: pre-LLM game production tooling, pipelines and automated playtesting

Research notes for `bevy-agent-studio`. Gathered 2026-12-24. Every claim below is
sourced; where I could not verify something I say so explicitly.

The centrepiece is the automated-playtesting literature, because the repo already has
the two things that literature says you need and most teams lack: a **deterministic
headless harness** (`scripts/env/run_app.sh --expect`, lavapipe) and a **scenario-runner
design** (RON steps + `advance_until` predicates + `RunReport` + `--seeds N` sweep).
Most of the value in this slice is *which knobs to put on that harness*, not new infra.

---

# PART A — Pre-LLM / non-LLM prior art

## A1. Automated playtesting and QA bots

### A1.1 Walk Monster — *The Witness* (Casey Muratori, 2012 / 2018)

Sources:
- https://caseymuratori.com/blog_0005 (original write-up, 2012)
- https://caseymuratori.com/blog_0032 (BICFest 2018 lecture, "Killing the Walk Monster")

This is the single most transferable piece of prior art in the whole slice, and it is
pre-ML, single-programmer, and shipped.

What it is: an in-engine tool that answers "where can the player actually go?" by
driving the *real* movement code, not by analysing level data.

Mechanisms, each independently stealable:

1. **Test the code, not the data.** Muratori explicitly rejects the tempting approach of
   analysing collision volumes for small gaps: "this is testing the data, not the actual
   code. It's still easily possible to have bugs in the movement code that result in bad
   behavior even with sanitized data."
   *Transferable mechanism:* a reachability check must call the game's own movement/
   collision systems (our scenario runner stepping the real `App`), never a geometric
   analysis of the `.glb`/collider set.

2. **Two probe levels.** A high-fidelity probe that injects synthetic mouse/keyboard
   events through the real input path, and a cheaper `DriveTowardPoint(a, b)` that calls
   the collision system directly and returns *whether it arrived plus what it hit*. The
   cheap one runs over the whole world; the expensive one runs on isolated runs.
   *Transferable mechanism:* two tiers of harness API — "send input events" (slow, total
   fidelity) and "ask the movement system to traverse" (fast, used for sweeps). This maps
   directly onto a scenario-runner step vocabulary.

3. **Algorithm choice is a real finding, not a detail.** He started with RRT (Rapidly-
   exploring Random Trees) and found it *wrong for this job*: RRT is good at connecting
   two points in a high-dimensional space, bad at exhaustively covering a low-dimensional
   one. He moved to a 3D flood fill, hit "boundary echo" (new points generated at
   collisions are off-grid and re-seed already-covered open space), and solved it with
   **localized directional sampling**: for each point, bin existing neighbours by one of
   8 directions; walk in directions with no neighbour (adding a point wherever you stop),
   and in directions with a neighbour, *verify you can actually get there* and record an
   edge or a new collision point.
   *Transferable mechanism:* coverage sampling keyed on direction, not proximity. Also
   gives free traversability edges (a one-way path is immediately visible as an asymmetric
   edge — he found exactly that bug).

4. **Edge probing.** When two collision-origin points are joined by an edge, step to the
   edge midpoint and probe perpendicular; if you don't hit the boundary quickly, seed more
   sampling there. Concentrates samples on boundaries where holes live.

5. **State changes are cheap.** Because the structure is just points+edges, opening a
   door only requires planting one seed point on the far side and saying "continue".
   *Transferable mechanism:* persist the coverage point cloud as an artifact across runs
   and across world-state variants, rather than recomputing.

Bugs it found within days: walkable slopes that shouldn't be, a collision volume left
behind after its geometry was deleted, and rocks traversable in one direction only.

### A1.2 EA SEED: the three-paper arc (2020 → 2021 → 2023)

This is the most honest industrial RL-playtesting record available, precisely because
the third paper is a confession.

**(a) "Augmenting Automated Game Testing with Deep Reinforcement Learning", CoG 2020**
https://arxiv.org/abs/2103.15819 ·
https://media.contentapi.ea.com/content/dam/ea/seed/presentations/seed-augmenting-automated-game-testing-with-deep-reinforcement-learning.pdf

- Four purpose-built sandboxes, each seeded with a *known* bug class: `Exploit` (one wall
  has no collision mesh), `Stuck Player` (five sticky areas), `Navigation`, `Dynamic
  Navigation` (moving platforms).
- Observation = position relative to goal, velocity, world rotation (quaternion), goal
  distance, is-climbing, ground contact, jump cooldown, reset timer, 12 raycasts. All
  normalised to [-1,1]. Reward = incremental positive for closing distance to goal,
  equal-magnitude negative for opening it. PPO. Agents always start from the same
  position so that *random spawning is not doing the exploration*.
- **No navmesh.** Explicit argument: navmesh-constrained agents replicate the designer's
  intended paths and therefore cannot find navigation bugs, because stuck spots are
  precisely where the navmesh doesn't go. Heatmap of the scripted navmesh agent vs the
  trained RL agent makes the point visually.
- **Oracles used:** (i) agent walks through a wall → exploit; (ii) *position at episode
  timeout*, clustered → stuck spots; (iii) *distribution of visited states* (heatmap) →
  coverage; (iv) *number of training frames to reach X% of max reward* → difficulty proxy.
  Table I: Exploit 88.2M frames to 80% of max, Navigation 298.8M, Dynamic Nav 342.0M.
- Throughput claim: ~10,000 interactions/s with action-repeat 3 = 30,000 actions/s ≈
  3,000 human players, on 1 training machine + 4 client machines.

*Transferable mechanisms:*
- **Episode-timeout position clustering as a stuck-detector.** This is nearly free on our
  harness: every scenario run that fails its `advance_until` predicate records the agent's
  final transform; outliers in that distribution are stuck geometry. No ML required.
- **Seeded-bug sandbox as the regression test for the testing system itself.** Keep a
  fixture level with deliberately broken colliders and known sticky volumes; the bot
  pipeline must rediscover all of them or the pipeline has regressed. (The repo already
  has `fixtures/smoke/` as a place for this.)
- **"Frames to competence" as a difficulty metric.** Even with a scripted/heuristic agent,
  "steps to satisfy the predicate" is a usable, deterministic difficulty number.

**(b) "Improving Playtesting Coverage via Curiosity Driven RL Agents", CoG 2021**
https://arxiv.org/html/2103.13798v2

- 500 m × 500 m × 50 m map with jumps, climbable walls, elevators, and *deliberately
  planted* bugs (missing collision boxes, design oversights, stuck spots).
- **Count-based exploration** instead of a goal reward: keep a buffer of visited 3D
  positions discretised by threshold τ; a position is "new" if its distance to every
  buffered point exceeds τ. Reward `R = R_max * (1 - N_i/max_counter)` with
  `R_max = 0.5`, `max_counter = 500`. τ = 5 m found empirically — smaller τ makes the
  buffer intractable, larger τ makes reward too sparse.
- **Respawn policy = the real trick.** Episodes are 3000 steps (~1 min). Respawn points are
  sampled from the visited buffer *weighted by the inverse of visit count*, filtered to
  points where `is_in_contact_with_ground` was true (so you never respawn mid-air). The
  authors note this makes the whole thing behave like RRT, but with a learned local
  policy doing the hard navigation instead of random actions.
- **Trajectory recording is budgeted, not total.** Storing every trajectory is intractable,
  so they define an **Exploration Boundary (EB)** (episode terminates on exit) and
  **Regions Of Interest (ROIs)**, and only persist a trajectory if (1) it crosses an EB or
  ROI boundary and (2) the crossing point is substantially different from previously
  recorded crossings. That's the bug report.
- **Connectivity graph** built from episodic trajectories: directed edges between buffered
  points, behaves "broadly like a classical navigation mesh" but is *measured, not
  authored*. Supports: path query between arbitrary points; unsupervised clustering into
  regions plus a semantic connectivity map showing which regions connect which way (blue
  = up, red = down).
- **Termination-state outliers** again used for stuck detection; found an unplanted bug
  (gap between two platforms) this way.
- Results: random policy plateaus; RL with raycasts covers; RL with raycasts + first-person
  camera covers best; ~24 h to reach 90% of the map (est. 25K points = 100%).

*Transferable mechanisms (strongest in this document):*
- **Count-based novelty over a discretised state buffer** — this needs no neural network.
  A scenario runner can carry a visited-cell set and a scripted/random-restart explorer and
  get most of the signal.
- **Inverse-visit-count respawn from a ground-contact-filtered buffer.** This is the
  cheapest possible "smart exploration" and it is engine-agnostic.
- **Exploration boundary + ROI as the trajectory-recording filter.** Converts "the bot ran
  for 24 h" into a handful of reproducible artifacts. For us: EB = an AABB in the level
  spec; crossing it writes a `RunReport` with the full step list, which is replayable.
- **Measured connectivity graph as a design artifact**, not just a bug finder: diffing it
  between builds tells you what a design change actually did to reachability.

**(c) "Technical Challenges of Deploying RL Agents for Game Testing in AAA Games",
CoG 2023** — https://arxiv.org/abs/2307.11105 · https://arxiv.org/pdf/2307.11105

Real deployment into *Battlefield 2042* (helicopter navigation) and *Dead Space (2023)*
(zero-g 6-DoF navigation), grafted onto DICE's existing scripted bot system `AutoPlayers`.
Framing stat: *Battlefield V* required testing 601 features ≈ 0.5M hours ≈ 300 work-years
if done manually.

Honest findings, nearly all of which are warnings:

- **RL complements scripting, it does not replace it.** They replaced *only* the locomotion
  module for hard-to-control vehicles/zero-g; everything else stayed scripted. "Leverage
  the knowledge and efficiency of scripted solutions and only use RL when needed."
- **Three-environment ladder: prototype → test range → production.** Prototype was built
  in *Unity*, not the shipping engine, because the game was too unstable early. Test range
  = a flat, texture-stripped, collider-stripped level that keeps only the feature under
  test (e.g. the real helicopter) so many more agents run faster. Caveat: if you train on
  images you cannot strip textures (OOD).
- **Branch from the most stable build and refuse upstream merges until training works.**
  "Games under development are not stable, and both keeping up with and training agents
  directly in production code is virtually impossible."
- **The training setup rots.** You must continuously test the training setup itself, because
  the game changes and the model must be retrained.
- **Every reward term needs a matching observation.** Their example: penalise ground
  collision but give no distance-to-ground observation and training is actively damaged by
  the "unexplained" reward. Prefer too many observations over too few.
- **Parallelism is the binding constraint.** 250 agents over 5 game servers in BF2042
  (reusing the multiplayer architecture) vs **7** in Dead Space (singleplayer). Running the
  sim faster than 1× broke the physics engine — parked helicopters fell through the ground.
- **SAC vs PPO:** SAC is more sample-efficient but unstable enough that retraining cost
  wiped out the gain; they shipped PPO. Stated preference: "a robust algorithm that arrives
  at a stable solution ... at a slower pace rather than a faster but unstable algorithm."
- **Inference budget:** existing automated testing allows **<100 µs** per decision. Models
  were 10³–10⁶ params, MLP (two layers 512/256), input 87 = 3 stacked frames × 24 features.
  Image observations rejected: too expensive to render 250 viewports and sensitive to art
  changes.
- Wish-list for research = the gap list: stable/predictable algorithms, **behaviour
  explainability** ("when an RL agent gets stuck in a critical place due to a bug, without
  explanation it would be hard to correct said bug"), intuitive reward shaping for
  non-experts, transfer learning.

*Transferable mechanisms:*
- **Prototype/test-range/production ladder** maps exactly onto our lavapipe container: a
  stripped "test range" Bevy scene (no materials, minimal colliders, fixed timestep) that
  shares the real movement systems is the right place to run sweeps; the full scene is the
  acceptance run.
- **Pin the build during a sweep.** Any long exploration run must be pinned to a commit and
  the artifact must record it, or the results are uninterpretable.
- **Every "penalty"/failure signal in a scenario must be observable in the RunReport.** The
  report must contain the state that explains the failure, not just the failure.

### A1.3 Reveal-More — amplifying a human tester (CoG 2019)
http://adamsmith.as/papers/PID5953685.pdf

Chang, Aytemiz & Smith (UCSC). Explicitly argues *against* removing the human.

- Human plays ~15 min normally; the system snapshots emulator save-states every ~3 s;
  then an automated explorer (RRT, actions sampled from the human's own button
  distribution) runs from each seed for `β/γ` steps.
- Coverage metric: **tiles touched** (16 px cells, keyed by level + mode), read out of
  emulator RAM. They note this is the same family as Walk Monster's "colliders touched".
- Results: up to **5× tiles in Super Mario World**, 2× in Zelda, vs human alone or
  algorithm alone. The algorithm alone plateaus (RRT never destroys the one shrub that
  opens the first Zelda dungeon); the human alone goes deep but narrow. Both modes show
  *sub-linear* returns when scaled in isolation; the hybrid is multiplicative.
- Hyperparameter finding worth keeping: coverage is maximised with a **moderate** number of
  seeds. Too few seeds wastes budget on diminishing returns around each; too many seeds
  gives each seed too little budget and the result degenerates to the human trace itself.
- Last section is the real payoff: **diffing coverage between two builds**. They halved
  gravity via a romhack and showed that comparing two *human playtraces* leaves you unable
  to tell whether an area became reachable, while comparing two *amplified coverage maps*
  answers it directly.

*Transferable mechanism (very high value for an agent toolkit):*
- **Seed-and-amplify.** Record a short human (or scripted scenario) play session as a list
  of save/restore points; replay from each with randomised/greedy continuations under a
  budget; union the coverage. With Bevy this needs a save/restore of world state — which
  the "MCP server CRUDing content through the game's own serializers" idea from the user's
  prior art already implies is feasible.
- **Coverage diff as the review artifact for a design change.** "What did this commit make
  reachable/unreachable?" is a far better review question than "does it still build?"

### A1.4 Other non-LLM exploration/testing work worth knowing

- **"Taking the Scenic Route: Automatic Exploration for Videogames"** (Zhan, Aytemiz,
  Smith, KEG@AAAI 2019) — https://arxiv.org/abs/1812.03125 ·
  https://ceur-ws.org/Vol-2313/KEG_2019_paper_9.pdf. Exploration-first (not score-first)
  agents over Atari→N64; introduces *moment vectors* (embedding RAM + screen) as a
  game-agnostic novelty space. The random/"chaos monkey" baseline is in here and is the
  thing the SEED curiosity paper beats.
  *Mechanism:* a game-agnostic novelty embedding over serialised world state, so coverage
  can be measured for non-spatial games (inventory/stat space) too.
- **Wuji** (Zheng et al., ASE 2019) — evolutionary multi-objective + DRL to balance "win
  the game" against "cover more states" in commercial combat games. The multi-objective
  framing is the idea: a pure win-maximiser systematically avoids the weird states.
- **PathOS** (Stahlke, Nova, Mirza-Babaei, CHI PLAY 2020) — scripted *procedural personas*
  (archetype-weighted utility over level objects) simulating testing sessions with in-engine
  visualisation. The honest limit, stated by the SEED authors: scripting the personas gets
  hard as game complexity rises.
- **Procedural personas via MCTS with evolved heuristics** (Holmgård, Green, Liapis,
  Togelius, IEEE ToG 2018) — evolve utility functions so you get "killer"/"explorer"
  behaviours instead of one optimal player.
- **"Software testing by active learning for commercial games"** (Xiao, Southey, Holte,
  Wilkinson, AAAI 2005) — pre-deep-learning. Active learning to find "sweet spots" (shot
  positions that score disproportionately) in EA soccer games, to rebalance pre-release.
  Mechanism: treat balance testing as *querying* the game at the most informative parameter
  points, not as uniform sweeping.
- **Navigation Turing Test** (Devlin et al., ICML 2021; MSR + Ninja Theory, *Bleeding Edge*)
  — https://proceedings.mlr.press/v139/devlin21a/devlin21a.pdf ·
  https://github.com/microsoft/NTT. Trains a classifier to judge human-likeness of
  navigation so you don't need a human panel every time. Relevant as the *only* rigorous
  treatment of "is this bot behaving like a player?", which matters if you ever use bot
  output as evidence about experience. Project Paidia:
  https://www.microsoft.com/en-us/research/project/project-paidia/

### A1.5 Industrial test harnesses (the boring, high-value ones)

**Riot — Build Verification System for *League of Legends*** (2016)
https://technology.riotgames.com/news/automated-testing-league-legends

This is the best-documented game test harness in public and almost all of it is directly
applicable to a solo dev with a headless Bevy app.

- Scale: ~5,500 test cases in ~18 min per build, ~100,000 cases/day. **50% of all critical
  or blocker bugs are first found by BVS.** Bugs found by automation are resolved **8×
  faster** than average. Misses are attributed to *coverage gaps, not bad tests*.
- **Tests drive the game through RPC endpoints exposed by client and server** — spawn unit,
  teleport, cast spell, reset cooldowns, snapshot stats, read death-recap events. Not UI.
- **Snapshot + assert-in-range.** `takeSnapshot('preCast')`, compute expected damage from
  live stats, `assertInRange(actual, expected, expected*0.1)`. Tolerant oracles for
  numeric systems rather than golden values.
- **No `sleep` is exposed in the test standard library at all.** Early tests used sleeps and
  became hardware-dependent and fragile; every wait is a conditional poll
  (`waitForBuffLost(unit, buff, timeout, interval, speedUp)`), with an option to *speed the
  game up* while waiting.
- **Three-tier promotion with a quarantine:** new tests land in `BVSStaging` and must be
  stable for **at least one week** before promotion; staging failures notify only the test
  authors. Promoted tests go to `BVSBlocker` (if this fails, the build is not worth
  deploying) or `BVSCore` (functional suite). This is the flakiness policy.
- Three layers: executor (generic functional-test API) / driver (game-specific
  configuration and execution) / scripts (test logic). Parallelisation at test-set level
  via JSON manifests, load-balanced from the **average runtime of the last 10 runs**.
- Reporting is a *separate service* (Django/DRF) holding six months of run data; the test
  runner only runs tests. Farm runs auto-file bug tickets, tag artifacts, email committers.

**Riot — *Legends of Runeterra* CI/CD** (2021)
https://technology.riotgames.com/news/legends-runeterra-cicd-pipeline

- Debug builds embed an **HTTP control server** with cheats and dev-only test cards; tests
  (pytest) call it instead of clicking UI. Tests run the game at **10× speed**, in parallel,
  reusing one game server for a whole test set → several hundred functional tests in a few
  minutes.
- **Build plan by content hashing.** Start of pipeline computes hashes for every artifact
  and emits a JSON listing artifact hashes plus a `buildReason` (`"none"` / `"dirty"`);
  only dirty artifacts rebuild. Explicitly described as "similar to Bazel's remote caching".
- **Iteration build vs Merge Readiness build.** Iteration = one platform, skip validation;
  it *deliberately sets the commit status to failure* so nobody mistakes it for a green
  build. Merge Readiness = everything, required before merge.
- Asset validation as a first-class CI step (e.g. "all images must be square PNGs with
  power-of-two resolutions").
- **Failure metadata is emitted at the failure site, not scraped from logs.** They went
  log-regex → centralised scanner → finally "write a JSON file with failure metadata right
  where the failure happens", which cut the false-positive rate and made notifications
  concise. Those JSONs feed both Slack and a metrics dashboard.
- Build-health realism: "If we have ~50 dependencies, and each has 99% uptime, our pipeline
  has only .99^50 = 60% reliability even before code changes."
- Monorepo ~100 GB / ~1M files in **Git LFS**; LFS sync on Windows was slow enough that
  they bypass git entirely for build nodes by publishing the worktree through their CDN
  patcher (1–2 min → 10–15 s).

**Epic — Gauntlet** (Unreal)
https://dev.epicgames.com/documentation/unreal-engine/gauntlet-automation-framework-overview-in-unreal-engine
· primer: https://dev.epicgames.com/community/learning/knowledge-base/9yod/unreal-engine-gauntlet-primer

- Deliberately **requires no game-side test framework**: "how your game performs tests is
  entirely up to you ... it could be the Unreal Automation Framework, or just some
  command-line parameters that the game interprets."
- Three layers: (1) device/build/app/instance interfaces + a test executor supporting
  sequential/parallel/dependent tests; (2) per-platform device implementations;
  (3) Unreal session orchestration ("5v5 clients and a server").
- Explicit non-goals: **does not create builds** (you hand it a cooked build), and it
  provides utilities for *parsing log files, detecting crashes, and pulling /saved data
  off devices*.

*Transferable mechanism:* this is almost exactly the shape of `run_app.sh --expect`, and
it validates the design. The lesson to steal is the separation: **the orchestrator judges
a run from logs, artifacts and crash dumps; the game only has to print and exit.** Also
worth copying: a test node abstraction that supports *dependent* tests (B only runs if A
passed), which a sweep runner needs.

**Factorio (Wube) — determinism as a tested property**
- FFF #47 (2014): https://www.factorio.com/blog/post/fff-47 — the desync-hunting loop.
  Special mode CRCs the entire map **every tick**, and *also* saves the map every tick in a
  format with human-readable tags (game runs at single-digit FPS in this mode). Then
  replay the save; replay CRCs every tick too; first CRC mismatch throws. Now you have two
  tagged saves from the same tick, diff them, and the divergence is usually one variable.
- FFF #60 (2014): https://www.factorio.com/blog/post/fff-60 — the test architecture.
  **Unit tests** (mocked, no graphics/prototypes; they explicitly test "that floating point
  operations give the same result on all our architectures"). **Integration tests** that
  create a small map, place a few objects, run N updates, assert conditions — and, crucially,
  *"after every test (and sometimes in the process of it as well) a crc check is made against
  the set of presaved crc values (these are simply regenerated when the game logic changes).
  This means that if a bug is introduced that would break determinism ... we will find out
  just by running the test suite."* Plus a planned **black-box** suite that launches three
  game processes and coordinates them to reproduce a race.
- FFF #340 (2020): https://factorio.com/blog/post/fff-340 — deep desyncs, incl. mod-level
  serialisation of cyclic references.

*Transferable mechanisms:*
- **Golden CRC per scenario, regenerated deliberately.** A scenario run ends with a hash of
  the relevant world state; the hash is checked into the repo; changing it is an explicit
  act in the diff. This is strictly better than `--expect "<marker>"` for logic regressions
  and costs almost nothing on a deterministic harness.
- **Save in a diffable format when hunting divergence.** A debug serialisation with
  human-readable tags turns "it diverged" into "this one field diverged at tick N".
- **Bisect by first divergent tick, not by symptom.** Geldreich's AoE lesson below says the
  same thing independently.

**Age of Empires 1: Definitive Edition — Rich Geldreich's lessons** (2018)
https://richg42.blogspot.com/2018/02/some-lessons-learned-while-developing.html
(Original design: Bettner & Terrano, "1500 Archers on a 28.8", GDC 2001 —
https://www.gamedeveloper.com/programming/1500-archers-on-a-28-8-network-programming-in-age-of-empires-and-beyond)

- "**Develop strong out-of-sync (OOS) detection tools early**, and learn how to use them...
  Don't let them smolder in the codebase."
- "**Identify the initial cause of divergence** and fix that... Don't waste time looking at
  downstream effects (such as out of sync random number generators)."
- **Mark functions that are unsafe inside the deterministic simulation.** Their two-day bug:
  an accessor returning "is the whole map visible" got used to decide building placement,
  so resigning (which reveals the map locally) desynced wall construction.
- "**Do not disable or break old logging code. Make sure it always compiles.**" Original devs
  logged nearly everything in the lockstep sim; the missing piece was *where* objects were
  created, so they added origin tags to all object creation.
- "**Assume the original developers knew what they were doing.**" The downhill-acceleration
  code with no velocity cap looked like a bug and was load-bearing for hill combat.
- "Many RTS systems rely on emergent behavior and are interdependent... Carelessly hacking
  the movement or path finding code in an RTS is akin to hacking the kernel in an OS."
- "Internal testing doesn't mean much" for networked conditions — you need real betas.

*Transferable mechanisms:* a `#[non_deterministic]`-style marker/lint for systems that must
not run inside the simulated schedule; provenance tags on entity spawns so a divergence
report says *which system* created the offending entity; never gate logging behind a flag
that rots.

### A1.6 Monkey vs goal-directed bots — what the evidence says

Consistent across sources: **random ("monkey"/chaos) agents are a baseline, not a solution,
but they are not worthless.**
- SEED CoG 2021 Fig. 3/5: random policy reaches only easily accessible areas and never
  solves the jump-chain or bridge challenges, even given more time.
- Reveal-More: pure RRT beats a *human* for the first several minutes in Super Mario World
  (breadth near the start state) then plateaus hard.
- Unity's own case studies (below) show heuristic/behaviour-tree bots — not RL — delivering
  the actual value.

*Transferable conclusion:* for this project the correct first bot is a **scripted/heuristic
agent with randomised perturbation plus novelty-driven restarts**, which captures most of the
reported bug-finding without any training infrastructure. Reserve learned policies for
control problems that are genuinely hard to script (the SEED helicopter case), and we have
no such problem.

---

## A2. Balance, simulation and difficulty

### A2.1 Survival analysis over Monte-Carlo playtests (Isaksen/Gopstein/Nealen, FDG 2015)
http://www.nealen.net/papers/exploring-game-space-FDG2015.pdf
(extended: https://www.nealen.net/papers/08030128.pdf)

The most rigorous, most implementable automated-balance method I found, and it predates ML
hype entirely.

- **Game space** = vector of tunable parameters with rules held fixed. For parameterised
  Flappy Bird: pipe separation, pipe gap, pipe width, gap location range, gravity, jump
  velocity, bird velocity, world height, hitbox w/h.
- **Player model = motor skill, measured from humans, not learned.** Three parameters:
  precision (Gaussian jitter on the intended action time; measured σ = 35.9 ms at slow
  speeds to 61.1 ms at high — the speed/accuracy tradeoff), reaction time (τ = 288 ms), and
  actions per second (7.7 max). The AI plays near-perfectly at σ=0 and degrades realistically
  as σ grows.
- **Difficulty from the score histogram, not from win rate.** Scores are exponentially
  distributed; fit the decay λ (weighted least squares on the log histogram, excluding the
  `s_max` bucket), then `d = 1 − e^(−λ)` ∈ [0,1] = probability of dying at the first
  obstacle. Combine the "lost simulations" estimator with a "won simulations" estimator
  (`λ = −log(H[s_max]/n_s)/(s_max−1)`), weighted by the fraction of runs in each class,
  because the first works for hard variants and the second for easy ones.
- **Sample-count budgeting is derived, not guessed.** PAC-style: pick ε and δ, measure σ_d
  over k repeats, increase n_s until σ_d is under the bound. Their table: ε=.01/δ=.95 →
  ~5,000 sims, 60 ms; ε=.005/δ=.999 → ~50,000 sims, 585 ms. Single core.
- **Feasibility gate before measuring.** Run a small number of σ=0 "perfect player" sims
  first; if they don't score highly, the variant is *impossible* (d=1) and you skip it.
- **Anomaly handling is explicitly documented and is the part people get wrong:** regenerate
  the level every run (otherwise one lucky gap layout biases the histogram); ignore the
  first gap (it is structurally easier); randomise the bird's starting x-offset (otherwise a
  "beating" artifact appears from jump-phase alignment); shift the scoring point to the end
  of the gap.
- Search: Latin Hypercube for high-dimensional sampling; hexagonal sampling for 2D
  visualisation; Differential Evolution (`DEoptim`) for "find parameters with difficulty
  = target" because the objective is stochastic and non-differentiable — hits 0.1% of target
  in 10–20 iterations / ~280 evaluations. Moving Least Squares to reconstruct difficulty
  without re-simulating.
- **Validated against humans:** 20 users, 7 variant pairs; the model's difficulty ordering
  agreed with perceived difficulty 77.9% and with actual mean scores 79.3% (both significant
  under a binomial test). One pair disagreed — and there the players' perception contradicted
  their own scores.
- Limits stated by the authors: the player model is dexterity-only; it does not cover path
  planning or strategy.

*Transferable mechanisms (this is the blueprint for the `--seeds N` sweep):*
1. Make the player model an explicit, parameterised **imprecision model** (jitter on
   intended action time, bounded APS, reaction delay) layered over a near-perfect scripted
   agent. Three numbers, no training.
2. Derive the number of seeds from a target confidence, don't pick 100 because it looks nice.
3. Fit a distribution to the outcome histogram and report **one scalar difficulty** plus its
   variance, instead of pass/fail — this is what makes a *pacing-outlier* gate meaningful.
4. Run a σ=0 feasibility pass first to separate "impossible" from "hard".
5. Treat level regeneration per run and start-offset randomisation as mandatory
   anti-artifact measures; the paper shows concrete artifacts from skipping them.
6. Use a stochastic-objective optimiser (differential evolution) to *search for* parameters
   hitting a target difficulty, not just to measure the ones you have.

### A2.2 Active learning for parameter tuning
Zook, Fruchter & Riedl, "Automatic Playtesting for Game Parameter Tuning via Active
Learning" — https://arxiv.org/abs/1908.01417. Pre-select near-optimal parameters *before*
human playtests so the human sessions are spent on questions the model can't answer.
*Mechanism:* the sweep should pick its next sample point by expected information gain, not
grid-walk — relevant once a sweep is expensive enough to matter.

### A2.3 Unity Game Simulation — the "virtual player" case studies
https://unity.com/blog/games/automate-your-playtesting-create-virtual-players-for-game-simulation
· package docs (archived): https://docs.unity3d.com/Packages/com.unity.simulation.games@0.4/manual/index.html

Interesting for one reason: **the value came from trivial bots, not ML.**
- *Eraser Blast* (Ritz Deli): virtual player = a **greedy algorithm** (pick the bubble with
  most available matches) to verify score/coin curves increase with XP level.
- *Rogue Racers* (iLLOGIKA): behaviour-tree bot using raycasts to dodge obstacles plus rules
  for card usage — tested every card combination for over-powered decks. Deliberate detail:
  *"For each action, choose an incorrect but possible action to account for the
  unpredictability of a real player."*
- *Death Carnival* (Furyion): off-the-shelf behaviour tree estimating level completion time
  for each weapon/ammo/module combination (>100k combos); saved a claimed 600 h.
- Unity's own summary: ~40,000 hours of playtesting offloaded across three studios, "all
  three studios were able to gain immense value ... while relying on relatively simple
  approaches."
- The required integration contract is tiny and worth copying verbatim: the build must
  (a) fetch remotely-configurable parameters, (b) increment named counters/metrics,
  (c) auto-run on launch, (d) call `Application.Quit()` when done. Linux build, no UI loop.

*Transferable mechanism:* a scenario spec should carry **(parameters in, named metrics out,
terminate yourself)** as its contract — which is exactly `RunReport` plus a parameter block.
And the deliberate-mistake injection in iLLOGIKA's bot is a cheap way to avoid tuning
against a perfect player.

**Status warning:** `https://unity.com/products/game-simulation` no longer resolves to a
product page (redirects to `unity.com/industry`, verified 2026-12-24); the package docs page
is still live but marked preview and was last generated 2023-10-18. I found no official
shutdown announcement. Treat Game Simulation as a **dead product** — which is itself the
finding in §C.

### A2.4 Telemetry-driven tuning
- Bungie's *Halo 3* heatmaps are the canonical public example (deaths/encounters per map
  cell, published to players): https://primagames.com/news/halo-3-heatmaps-released
- Spatial game analytics survey (Drachen et al., CIG 2013):
  https://andersdrachen.com/wp-content/uploads/2014/07/spatialgameanalytics_cig2013.pdf
- Hamlet (Hunicke & Chapman, AAAI 2004 workshop), libraries embedded in Half-Life for
  metric-driven dynamic difficulty: https://cdn.aaai.org/Workshops/2004/WS-04-04/WS04-04-019.pdf

*Transferable mechanism, and it's cheap:* a bot sweep produces exactly the same event
stream telemetry would (position + time + cause of death/termination). Binning it per cell
and per level-section gives fail-rate-per-attempt curves and death heatmaps **before any
human has played**. That is the strongest single argument for the scenario runner emitting
a structured event log rather than just a verdict.

---

## A3. Asset pipelines

### A3.1 Source vs derived is the whole ballgame
- **O3DE** states the distinction most plainly: *source* assets (authored in DCC tools,
  portable, inputs) vs *product* assets (engine-ready outputs).
  https://docs.o3de.org/docs/user-guide/assets/pipeline/asset-processing/
- **Unreal DDC:** "Derived data is large, and UE may need to regenerate it throughout
  development. Therefore, UE keeps it in a Derived Data Cache (DDC) **instead of checking it
  into source control**."
  https://dev.epicgames.com/documentation/unreal-engine/using-derived-data-cache-in-unreal-engine
  Cloud DDC uses content addressing explicitly "most notably in git":
  https://dev.epicgames.com/documentation/en-us/unreal-engine/how-to-set-up-a-cloud-type-derived-data-cache-for-unreal-engine
- **Unreal Virtual Assets** split an asset's bulk payload from its metadata, so a sync pulls
  only metadata and the Content Browser still works:
  https://dev.epicgames.com/documentation/en-us/unreal-engine/resources-for-scaling-your-unreal-engine-team
- **Unity "content directories"** adopt content-addressed storage for the same reason
  (names are content hashes, git-style):
  https://unity.com/blog/content-directories-beyond-the-assetbundle

*Transferable mechanism:* `scripts/art/greybox.py` already produces derived `.glb` from a
JSON kit spec deterministically. Make that the rule, not the exception: **JSON/`.blend`
sources are committed, `.glb` is derived and content-addressed by hash of (spec + tool
version + Blender version)**, and the repo either ignores derived output or stores it keyed
by that hash. Determinism is what makes this safe, and we already have it.

### A3.2 Dependency-graph pipelines with hash-keyed caching
**Bungie, *Destiny 2*** — GDC 2018, Brandon Moro:
https://media.gdcvault.com/gdc2018/presentations/Moro_Brandon_Bungies_Asset_Pipeline.pdf

- Core design: tasks are C++ functions in a dependency graph; "**task results are cached by
  hash of inputs**"; tasks run in parallel and can schedule more tasks.
- Scale of the failure mode: Destiny 1 Earth = **9.1M tasks, 19.3M data elements**; average
  datum referenced by ~20 tasks (up to ~150k) and referencing ~10 (up to ~50k). Importing
  one `.mission` file ran **stale detection over 1M tasks to execute 4 tasks**, and built
  error logs over 1M tasks to change 2 of 250k outputs. "In production, graph size and
  complexity approx. doubled every 2–3 weeks."
- Root causes they name: system built in parallel with the task code; **"too easy to add
  data dependencies without understanding impact"**; and a strong focus on optimal *runtime*
  data (cross-asset packing) which forced cross-asset coupling.
- Destiny 2 fix: break one huge graph into **per-Asset graphs**; run those in parallel; make
  cross-asset dependencies *harder to introduce*; fix up asset references at load time
  instead of bake time. Cache at Asset granularity, not task granularity.
- The reporting change is the quietly important one: a per-asset report answering *did it
  succeed / does it have errors / was it reused from cache / **if not, why** ("File
  rocket.definition changed")* — "create an understandable story of what occurred and why."

**Bitsquid — "Cutting the Pipe: Achieving Sub-Second Iteration Times"**, GDC 2012,
Niklas Frykholm:
https://media.gdcvault.com/gdc2012/slides/Programming%20Track/Frykholm_Niklas_Cutting_The_Pipe.pdf

- Goal stated as **latency, not throughput**: time to see *one* changed resource in-game, on
  target hardware at target frame rate, <1 s.
- Strategy: "compile as fast as possible and replace *reboot* with *reload*".
- Resources identified by **type + name**, hashed; each compiles to a platform-specific
  load-in-place binary blob stored as an individual file named by its hash during
  development, bundled linearly only for release.
- **Hot reload protocol:** the running game listens on a TCP port and takes JSON commands
  (`reload texture vegetation/grass`, Lua REPL, debug draw toggles). On reload, the engine
  notifies systems *by resource type* with old+new pointers and **each system decides**:
  delete instances (sounds), stop/restart (particles), keep and update (textures).
- **Separate baking from compiling.** Slow derivations (lightmaps, navmeshes) are an explicit
  editor action; **the baked result is saved into the source data and committed**, then
  compiled normally. This is the clean answer to "some derived data is too slow to be
  derived on demand".
- Argues *against* pure live editing: the game is not always the best editor; versioning a
  living binary image is tricky; merging is tricky; edit-friendly formats aren't
  runtime-optimal.
- Resource granularity is a design decision: don't put all level geometry in one file.

**Insomniac, *Sunset Overdrive*** — GDC 2015, Elan Ruskin:
https://media.gdcvault.com/gdc2015/presentations/Ruskin_Elan_SunsetOverdriveStreaming.pdf
— "two (relevant) filesystems: one that can hot-reload any asset and is used for rapid
development; and then the packed archives that we put into packaged QA builds and ultimately
the customer's disk."

**Blizzard, *Overwatch* DataBuild** — GDC 2017, David Clyde:
https://media.gdcvault.com/gdc2017/Presentations/Clyde_David_TheDataBuilding.pdf —
"Don't actually pull the build": clients/servers/tools fetch their own data on demand
rather than downloading compiled assets.

*Transferable mechanisms:*
- **Hash-of-inputs caching keyed at the right granularity**, with the input hash including
  the tool version. Bungie's warning says granularity too fine is as bad as too coarse.
- **"Why did this rebuild?" must be a first-class output.** For an agent-driven project this
  is doubly true: an agent that can't see *which* input changed will rebuild the world.
- **Two asset roots: hot-reload loose files for dev, packed for the acceptance run.**
- **Bake-and-commit for slow derivations** rather than pretending everything can be derived
  on demand.

### A3.3 Determinism in the pipeline, as a tested property
Epic's knowledge-base article is the clearest statement of practice:
https://dev.epicgames.com/community/learning/knowledge-base/oDGP/unreal-engine-deterministic-builds-and-cooking

- Test procedure is literally: cook everything, copy the output dir, cook again, **binary
  file-by-file compare**.
- Named sources of non-determinism, all of which have direct Rust/Bevy analogues:
  - serialization/upgrade code that runs on load for un-resaved assets, producing different
    results on subsequent loads (fix: re-save/migrate assets deliberately, there is a
    commandlet for it);
  - third-party code generating a fresh **GUID per run** — their real example inflated patch
    sizes dramatically;
  - project code with non-deterministic side effects called from Blueprint *construction
    scripts*, which run at cook time.
- UE even ships a cache API for this: `ICacheEx::Verify` "simulates cache misses on anything
  matched by the filter, then compares the corresponding put against the existing data in the
  cache to **detect builds that are not deterministic**."
  https://dev.epicgames.com/documentation/unreal-engine/API/Developer/DerivedDataCache/ICacheEx/Verify

*Transferable mechanism:* a `just` recipe that runs the greybox/asset build twice into
different output dirs and diffs byte-for-byte, as a CI gate. The repo claims byte-identical
output already — make it a *test*, not a property.

### A3.4 Version control: the Perforce/LFS tradeoff, honestly
The vendor material here is weak evidence (Perforce blogging about why Git LFS is bad:
https://www.perforce.com/blog/p4/how-git-lfs-works). The useful primary data point is that
**Riot shipped *Legends of Runeterra* on a ~100 GB / ~1M-file Git LFS monorepo** with
Artifactory as the LFS store, while *other* Riot teams stayed on Perforce with trunk-based
workflows — and the stated reason for LoR moving off Perforce was Unity's Perforce
integration plus wanting per-branch CI, not file size
(https://technology.riotgames.com/news/legends-runeterra-cicd-pipeline).

Real, substantiated tradeoffs:
- Perforce gives **server-enforced exclusive checkout (file locking)** for unmergeable binary
  files, which is the actual reason artist-heavy teams use it.
- Git stores a full new blob per binary revision; LFS moves the blob out but keeps the
  pointer history. LFS on Windows was slow enough at Riot's scale that they bypassed it for
  build nodes.
- Riot's other finding: non-technical staff struggle with Git badly enough that both LoL and
  LoR built **custom narrow GUI submit tools** (LoRST, PySide2) that wrap branch creation,
  commit, PR, build triggering and most conflict resolution for one repo and one workflow.

*Transferable mechanism for a solo-dev-with-agents repo:* source art is small and textual
where we control it (JSON kit specs), derived art is hashed and regenerable — so **keep
binary art out of git by making it derived**, and reserve LFS for genuinely authored binaries
(hand-made `.blend`, recorded audio). The "narrow custom tool wrapping the workflow" idea
transfers directly to agent-facing commands: a small number of workflow-shaped verbs beats
exposing the whole of git.

---

## A4. Build, release and build health

Most of this is covered under Riot above; what remains:

- **Crash triage.** Google Breakpad/Crashpad is the open reference implementation: the
  client writes a compact **minidump** (exception state, callstacks, stack memory, loaded
  modules); the processor walks stacks against a symbol store and produces a normalised
  trace. https://chromium.googlesource.com/breakpad/breakpad/+/master/docs/processor_design.md
  · https://github.com/google/breakpad/blob/main/docs/stack_walking.md ·
  https://www.chromium.org/developers/crash-reports
  Grouping/dedup by stack signature is the mechanism that turns N crash reports into M
  distinct bugs. There is recent work specifically on **prioritising crashes at game launch
  by stack-trace similarity to a previously released title** (ICSE 2025 SEIP:
  https://rebels.cs.uwaterloo.ca/papers/icse2025seip_weeraddana.pdf) — I read only the
  abstract/summary, flagging as **partially verified**.
  *Transferable mechanism, and it interacts with the repo's existing SIGSEGV-in-teardown
  problem:* capture a stack signature for every crash (even the "after clean `AppExit`"
  ones), hash it, and let `run_app.sh` classify a run as *passed-with-known-teardown-crash*
  vs *new crash signature*. That turns a known-noise condition into a tracked set instead of
  a blanket ignore.
- **Build health dashboard contents**, from the Riot articles taken together: per-branch
  build time timeline; pass/fail history per test set; time-since-last-green per branch;
  failure counts bucketed by *failure cause ID* (not log text); flaky-test staging list;
  pipeline dependency availability. The 0.99^50 = 60% observation is the argument for
  tracking infrastructure failures separately from code failures.
- **Nightly/smoke tiering**: Blocker (is this build worth testing at all) → Core (functional)
  → long sweeps. Mirrors Gauntlet's "smoke tests that require several steps" framing.

---

## A5. Production methodology for small teams

### A5.1 The vertical slice, from people who failed at it repeatedly
GDC 2015, Greg Donovan (Senior Producer, Volition), "The Vertical Slice":
https://media.gdcvault.com/gdc2015/presentations/Donovan_Greg_TheVerticalSlice.pdf

This deck is unusually honest — the speaker's own framing is "sneak peek: we've had more
failures than success… but that's okay!" and "if you're looking for a silver bullet from
this talk, you're going to be really disappointed with me."

- Definition used: "A section of the full game that successfully communicates the team's
  intended PLAYER EXPERIENCE by having major systems and features proved out in
  preproduction, working together. Assets are typically not final, but they are or should be
  — as best as possible — representative of final quality." Synonyms: first playable, proof
  of concept, MVP.
- **Its job is to answer two questions**, not to look good:
  1. Is the game delivering the intended player experience?
  2. **Do you have an acceptable level of technical debt?** — and the deck is blunt that this
     means *quantifying and tracking* how much work remains to bring hacked-in systems to
     done. Production is defined as "the team knows what they are making and how to make it".
- Saints Row 1: the slice was **phase-based across multiple months** ("Phase 5" because it
  took five phases), covering ~4 city blocks. It worked as a vision-seller and surfaced the
  scope problem early. What went wrong: knowing the date was at risk, **"instead of looking
  for ways to work smarter (like reducing scope), we told the team to work more"** →
  studio-wide crunch. Tech debt was neither understood nor quantified; the slice used 2
  streaming chunks so the "tri-point" failure (3 chunks meeting) never appeared, and after
  the slice chunk sizes were left to world artists; no LODs existed in the slice at all. The
  game ran at ~10–15 fps three weeks before submission.
- Saints Row 2: a confident new leads team deliberately did things "our way"; **they could
  not even find the vertical slice build in the archives.**

*Transferable mechanisms:*
- A vertical slice is a **milestone with a written exit question**, and the hard half of the
  question is "what is our tech debt, in items, and what will each cost to finish?"
- **The slice must contain the structurally hard case, not the easy representative one.**
  Two chunks never exposes a three-chunk bug. For a Bevy project: if the game has streaming,
  state transitions, or save/load, the slice must exercise the *boundary* case of each.
- Phase it. A vertical slice is not a one-month milestone.

### A5.2 Stage definitions
Tim Cain's nine stages (prototype → … → vertical slice / "beautiful corner" → alpha →
beta → ship) are a usable public vocabulary from a shipped-credits source:
https://gameworldobserver.com/2023/11/22/game-production-stages-prototype-alpha-beta-ship-tim-cain
(secondary reporting of Cain's own YouTube videos — **flagged as secondary**).
The distinction worth keeping: **vertical slice** (one area at near-final quality, all
systems) vs **horizontal slice** (whole game at low quality, proves scope and flow). They
answer different questions and a project needs both at different times.

### A5.3 The honest literature on heavyweight process at small scale
- Steve McConnell's "36 classic mistakes" used as a postmortem lens for a tiny team:
  https://www.gamedeveloper.com/production/postmortem-shadowmaster-through-the-lenses-of-steve-mcconnell-s-36-classic-mistakes
- The Politowski/Guéhéneuc/Petrillo survey (§C below) reports a practitioner saying game
  teams "are terrible at engineering, don't follow good practices. **I have never seen a unit
  test written in a game**" and are "doing waterfall cycles of months if not year" — one
  respondent, so weak evidence, but it matches the rest of the literature's framing.
- The consistent signal across all the small-team material: the artifacts that survive are
  (a) a milestone with an exit question, (b) a bug/task list that is *actually* the source of
  truth, (c) a build that always runs. Everything else erodes. This is a point in favour of
  the repo's existing `work/`-one-file-per-item + delete-on-close discipline, and against
  adding ceremony.

---

# PART B — LLM-based prior art (only where it touches this slice)

Siblings own this area; I note only what bears directly on production tooling and bots.

- **"Towards Automated Video Game Testing: Still a Long Way to Go"** (Politowski, Guéhéneuc,
  Petrillo, GAS@ICSE 2022) — https://arxiv.org/pdf/2202.12777. Pre-LLM but it is the key
  evaluation of the whole automated-testing field, so it sits at the boundary. 166 papers
  reviewed, 80 with applied solutions, 53 using ML; plus a developer survey (n=12, which the
  authors themselves call a pilot).
  Findings that matter:
  - "most testing tools and frameworks are more concerned with the **performance of the ML
    models instead of the testing objective**";
  - "**There is no oracle or it is made manually *after* the autonomous agents play the
    games**";
  - testing goals often unstated ("it can be used to test the game");
  - replication packages usually absent;
  - **the most feasible solution in the survey was the least clever one** — ICARUS, a
    Lua-scripted speedrunner that finds crashes, freezes and soft-locks. Respondent quote:
    *"The biggest bang for the buck would be as a build acceptance test on a CI/CD pipeline,
    making sure to catch obvious blocking bugs. Otherwise it drops significantly in
    usefulness."*
  - the most *desired* was SEED's curiosity coverage agent (§A1.2b);
  - on pre-seeded bugs: *"You don't want to find the bugs you already know about."*
  - "For small games (indie developers, for example) **none of the presented seven solutions
    are suitable.**"
- LLM-era work in this space exists (LLM agents as game testers, coverage-aware LLM+RL
  playtesting) but it is almost entirely 2025–2026 arXiv preprints with no shipped evidence.
  I did not evaluate them; `LlmGameDev` and `GameVerification` own that.

---

# PART C — What failed / what to avoid

1. **Navmesh-driven test bots.** Stated independently by SEED (2020 and 2021): agents
   constrained to the navmesh reproduce intended paths and therefore cannot find navigation
   bugs, because stuck spots and holes are precisely where the navmesh isn't. Applies equally
   to any bot that uses the game's own pathfinding to decide where to go.
2. **Pure random / chaos-monkey exploration as the plan.** Fine as a baseline and genuinely
   good at breadth near the start state (Reveal-More), but it provably plateaus and never
   solves jump chains, bridges, or the one-shrub puzzle. SEED Fig. 3/5; Reveal-More Fig. 2/3.
3. **Score/win-maximising agents as testers.** Reveal-More: "techniques like MCTS may
   systematically avoid exploring certain play styles of interest simply because they earn
   lower scores." Wuji's whole contribution is making coverage a *separate objective* from
   winning.
4. **RL as a general-purpose testing strategy for a small team.** The strongest negative
   result in the slice, from the people best positioned to make it work:
   - SEED 2023: branch-and-freeze the build or training is impossible; the training setup
     itself needs continuous testing; reward shaping needs expertise most devs lack;
     behaviour is unexplainable so a bot stuck on a bug can't tell you why; sample-efficient
     algorithms (SAC) were too unstable to be worth it; >1× sim speed broke the physics.
   - Politowski survey: developers call it "a waste of time and money that can be spent
     somewhere else", and the up-front cost of building the pipeline recurs as the objection.
   - Our project has no hard-to-script control problem (no helicopter), so the one case
     where SEED found RL *necessary* does not apply.
5. **Unity Game Simulation.** Launched with GDC/Google fanfare in March 2020; package never
   left `preview`; the product page is gone (verified 2026-12-24). The ideas survived, the
   service didn't. *Avoid building on a hosted playtesting service; keep the sweep local and
   reproducible.* (I could not find an official deprecation notice — flagged.)
6. **Sleeps in tests.** Riot: early BVS tests used sleeps and "led to a number of fragile
   tests that performed differently based on the hardware they were running on". Their fix
   was to **not expose sleep at all** — only conditional waits with a poll interval and an
   optional speed-up. Direct instruction for an `advance_until` API: there should be no
   "advance N frames and hope" step available.
7. **Letting new tests notify everyone immediately.** Riot's one-week `BVSStaging`
   quarantine, with failures notified only to test authors, is the concrete anti-flake
   mechanism. Without it, the usual failure mode is that a green build stops meaning anything.
8. **Scraping logs with regexes to classify build failures.** Riot tried it twice (Jenkins
   Build Failure Analyzer, then a custom Python scanner) and both had significant false
   positive rates plus performance problems. The fix was emitting structured failure metadata
   **at the failure site**.
9. **Over-connected, over-granular asset dependency graphs.** Bungie: 9.1M tasks for one
   zone, stale-detection over 1M tasks to run 4; "too easy to add data dependencies without
   understanding impact"; graph complexity doubling every 2–3 weeks in production.
10. **Checking derived data into source control**, or conversely assuming all derived data can
    be produced on demand. Epic's DDC exists for the first; Bitsquid's bake-and-commit rule
    exists for the second (lightmaps/navmeshes are too slow to re-derive per iteration).
11. **Hidden non-determinism from GUIDs and load-time upgrade code.** Epic's documented real
    case: a third-party integration regenerated a GUID per cook, which silently inflated
    patch sizes. Direct Bevy/Rust analogues: `Uuid::new_v4()`, `HashMap` iteration order,
    `Instant::now()`, thread-pool-order-dependent system execution, float accumulation
    differences across targets. Factorio unit-tests float equality across architectures.
12. **Chasing downstream symptoms of a divergence.** Geldreich: "Don't waste time looking at
    downstream effects (such as out of sync random number generators) — identify and fix that
    first divergence." Factorio's per-tick CRC exists precisely to find tick 0 of divergence.
13. **Building the vertical slice out of the easy case.** Saints Row 1's slice used two
    streaming chunks and had no LODs, so neither the tri-point bug nor the performance cliff
    appeared until production. And: responding to a slice that reveals a scope problem by
    working *more* rather than cutting scope.
14. **Benchmarking a test system on bugs you planted.** Survey respondent: "You don't want to
    find the bugs you already know about." Planted bugs are right for *regression-testing the
    tester* (§A1.2a) and wrong as evidence that the tester works. Both SEED papers are
    careful to also report *unplanted* bugs they found (the physics-launch gap, the climbable
    corner slope, the platform gap) — that is the honest form of the claim.
15. **Automation as a replacement for human judgement about experience.** Every rigorous
    source draws this line: Riot ("freed more of our manual testers up to focus on destructive
    tests"), Reveal-More ("humans are the only ones who can claim that a game is fun"),
    Politowski. Bots answer *reachable/stuck/crash/balance-distribution*; they do not answer
    *good*.

---

# For other slices

- **`GameVerification`:** Gauntlet's explicit non-goals (no game-side framework required;
  judge from logs, crashes and `/saved` data) and Riot's three-tier test promotion with a
  one-week staging quarantine are the two best-evidenced harness designs I found; they
  belong in the verification design, not here.
- **`GenerativeArt`:** Bitsquid's "separate *baking* from *compiling* — baked data is saved
  into the **source** data and committed" is the clean answer for expensive generated assets
  (including ComfyUI output), and Unreal's "cook twice and binary-diff" is the determinism
  test for a generation pipeline.
- **`DesignAndNarrative`:** Isaksen's survival-analysis difficulty scalar and SEED's measured
  connectivity graph are both *design* instruments as much as QA ones — difficulty curves and
  reachability diffs per commit.

---

# Ranked: highest-value items for THIS project

Ranked by (value given the existing deterministic harness + scenario runner) ÷ (cost).

1. **Golden-CRC regression on scenario runs** (Factorio FFF-47/#60). Hash the relevant world
   state at the end of each scenario; commit the hash; regenerate deliberately when logic
   changes. On a byte-stable lavapipe harness this is nearly free and upgrades
   `--expect "<marker>"` from "did it boot" to "did it compute the same thing". Pair with a
   debug serialisation that has human-readable tags, so a mismatch is diffable, and with
   first-divergent-tick reporting (Geldreich).
2. **Walk Monster: localized directional sampling over the real movement code.** A
   reachability/coverage pass that calls the actual Bevy movement systems (never geometry
   analysis), expands by direction rather than proximity, probes boundaries, and emits a
   points+edges artifact. Finds one-way passages, phantom colliders, walkable-but-shouldn't-be
   slopes. No ML, one file, pre-dates everything.
3. **Episode-timeout position clustering as a stuck-detector** (SEED 2020). Every scenario run
   that misses its `advance_until` predicate records final transform + tick; cluster and
   report outliers. Essentially zero marginal cost on top of the existing `RunReport`, and it
   was sufficient in SEED's sandbox to find all five planted stuck zones plus an unplanted one.
4. **Count-based novelty + inverse-visit-count respawn, with an Exploration Boundary** (SEED
   2021). τ-discretised visited-cell buffer, respawn weighted by 1/visits and filtered to
   ground-contact cells, EB/ROI as the filter that decides which trajectories get persisted.
   This is the whole curiosity paper minus the neural network, and it turns a 24-hour sweep
   into a handful of replayable `RunReport`s.
5. **Survival-analysis difficulty scalar for the `--seeds N` sweep** (Isaksen FDG 2015). Fit
   λ to the outcome histogram, report `d = 1 − e^(−λ)` with its variance; derive the seed
   count from a target (ε, δ) instead of guessing; run a σ=0 feasibility pass first; apply the
   documented anti-artifact rules (regenerate content per run, randomise start offset, drop
   the structurally-easy first obstacle). This is what makes "fails on pacing outliers" a
   defensible gate rather than a vibe.
6. **An explicit three-parameter player-imprecision model** (Isaksen §3): action-time jitter
   σ, reaction delay τ, actions-per-second cap, layered over a near-perfect scripted agent;
   plus iLLOGIKA's deliberate-wrong-but-possible-action injection. Three numbers give you
   novice/average/expert sweeps and stop you tuning against a perfect player.
7. **Riot's test discipline, verbatim:** (a) no `sleep` in the harness API — only conditional
   waits with poll interval and an optional speed-up; (b) a staging tier where new scenarios
   must be stable before they can fail the build, with failures visible only to whoever added
   them; (c) Blocker vs Core tiers; (d) drive the game through a programmatic control surface
   (we have the MCP-over-serializers idea already), never through UI.
8. **Structured failure metadata emitted at the failure site** (Riot LoR), not log scraping.
   A failure writes a JSON with a cause ID, the scenario, the seed, the commit, and the
   explaining state. This is what makes agent-driven triage possible at all, and it's what
   replaced two failed log-regex systems at Riot.
9. **Make determinism a test, not a property:** run the greybox/asset build twice into
   separate dirs and binary-diff (Epic's exact procedure); add a crash-signature hash so the
   known post-`AppExit` teardown SIGSEGV becomes a *tracked known signature* rather than a
   blanket "ignore exit status" (Breakpad-style stack signature + dedup).
10. **Coverage-diff as the review artifact for a change** (Reveal-More §IV-C). Run the
    coverage pass on `HEAD` and on the merge base, diff the reachable set, and report what
    became reachable/unreachable. Their gravity-romhack experiment shows two human playtraces
    cannot answer this and two amplified coverage maps can. This is the highest-leverage thing
    an *agent* could be asked to produce about a gameplay commit.
11. **Vertical-slice milestone with a written exit question including a quantified tech-debt
    list** (Volition GDC 2015), and the rule that the slice must contain the structurally hard
    case (the three-chunk boundary), not the easy representative one.
12. **Source-vs-derived discipline with hash-of-inputs caching and a "why did this rebuild?"
    report** (Bungie/Bitsquid/Epic DDC): JSON specs and `.blend` are source and committed;
    `.glb` is derived, content-addressed by hash of (spec + tool version); slow derivations
    are baked explicitly and committed into source (Bitsquid), not re-derived per iteration.
