# Design documentation, narrative tooling and small-team project management

Research slice for the bevy-agent-studio toolkit. Gathered 2026-12-24.
Everything below is evidence-gathering, not design. Claims I could not verify are marked
**[unverified]**.

The project's corpus is markdown + front matter, gated by `scripts/docs/docs_check.py`, navigated
by the `markdown-outline` MCP server. The question this slice answers is: **which validation rules
and structural conventions from prior art are worth adopting**, and **what documentation discipline
actually survives contact with a real project**.

---

## Part A — Pre-LLM / non-LLM prior art

### A1. Game design documentation: what replaced the monolithic GDD

#### A1.1 The empirical picture is messier than the "GDD is dead" slogan

The only academic study I found that actually interviewed studios about their design documents is
Colby & Colby, *Game Design Documentation: Four Perspectives from Independent Game Studios*
(Communication Design Quarterly / ACM SIGDOC, 2019)
<http://sigdoc.acm.org/game-design-documentation-four-perspectives-from-independent-game-studios/>
([PDF](http://sigdoc.acm.org/wp-content/uploads/2019/05/CDQ18009_Colby_and_Colby.pdf)).
Four studios, Glass Bottom Games / Serenity Forge / Warballoon / Backflip. Findings that matter:

- The GDD did not die; its *function* narrowed to **consistency enforcement against a vision**. All
  four studios, regardless of size, described that as its single surviving purpose.
- The exhaustive technical-specification function died because the document became so large
  "nobody bothers to read it" (quoting Hagen 2010).
- Small studios **deliberately do not record small changes** — "if it's a series of small iterations
  and we know that even if we jot down these iterations this week by the same time next week they're
  going to change again, then usually we feel like it's not really worth writing it down" (Zhang,
  Serenity Forge). Only changes large enough to alter a fundamental mechanic went back into the doc.
- The large-team case (Whitmore, ex-Metroid Prime): ~1000 pages, and the thing that made it usable
  was **splitting it into sub-documents per system, each with exactly one owner**, so "whoever was
  responsible for coding or creating those systems would have one document they'd look at, and they
  wouldn't need to worry about the other documents."
- Document *shape* tracked the designer's own strength, not a template: the mathematician prototyped
  mechanics and documented content; the graphic designers documented look-and-feel and prototyped
  later.

> **Transferable mechanism.** The repo's existing one-topic-one-owner `owns:` rule is exactly the
> mechanism that made a 1000-page corpus survivable at Retro. The novel addition from this source is
> an explicit *threshold rule*: record a change only when it alters a system's contract, never for
> iteration-in-progress. That is a rule an agent can be given and a gate can nudge (e.g. warn when a
> doc has many single-line commits in a short window). The corresponding **anti-rule**: do not ask
> agents to keep a design doc in sync with every tuning tweak — real studios consciously refuse to.

#### A1.2 One-page designs (Stone Librande)

Primary: Librande's GDC 2010 talk "One-Page Designs" (<https://gdcvault.com/play/1012356/One-Page>)
and the GDC 2013 follow-up "Simulating a City, One Page at a Time", whose own one-page handouts are
online at <http://stonetronix.com/gdc-2013/SimCity-OnePage.pdf>. Summary coverage:
<https://www.gamedeveloper.com/design/video-one-page-designs>.

The argument is not "write less". It is that a design document's job is to be *read*, and that a
densely-illustrated single sheet gets read and pinned to a wall while a 50-page document does not.
Librande wrote long thorough documents at Blizzard and observed which ones were actually used.

> **Transferable mechanism.** A per-system "one-pager" tier in the corpus — a `status`/`kind` whose
> contract is *fits on one screen, contains the system's purpose, its inputs/outputs and its
> non-goals* — is the artefact that both humans and retrieval-based agents actually consume. It is
> complementary to, not a replacement for, the detailed doc. The repo's ~80-line section limit is
> already the same instinct; this is prior art for making it a first-class document type rather
> than only a cap.

#### A1.3 The Cerny "Method": macro design as a structured table

Mark Cerny & Michael John, "Method", *Game Developer Magazine*, June 2002
(<https://media.gdcvault.com/GD_Mag_Archives/GDM_June_2002.pdf>); original talk D.I.C.E. 2002
(<https://www.youtube.com/watch?v=QOAW9ioWAvE>).

Four keystones: preproduction/production distinction; a **"publishable" first playable** (not a
prototype — a polished vertical slice used as a go/no-go); **macro vs micro design**; and
milestone/review discipline. The macro design is the second deliverable of preproduction: a
structured, table-shaped enumeration of every level/content unit and the global and local mechanics
each one introduces — explicitly *not* prose, and explicitly completed before production starts.
Micro design (level-by-level detail) is written during production, per unit, and is expected to be
disposable.

> **Transferable mechanism.** Two document tiers with different lifetimes: a **macro table**
> (content inventory × mechanics introduced, one row per unit, stable, lives in `docs/`) and
> **micro specs** (per-unit, written just-in-time, deleted on close — i.e. exactly `work/`). The
> macro table also gives agents a *coverage* surface: every row either has an owning doc and an
> implementing work item, or it is a gap. That is mechanically checkable against the corpus the same
> way `owns` already is.

#### A1.4 Design pillars: used, but empirically weak

Dyrda, Lucas, Schacherbauer, Bika, Geheeb & Pirker, *Game Design Pillars: Between Concept and
Practice*, FDG '26, ACM, <https://doi.org/10.1145/3815598.3815686> (abstract mirrored at
<https://dyrda.page/game-design-pillars-between-concept-and-practice/>; the ACM full text is behind
Cloudflare, so I read the author's abstract, not the questionnaire data — **[partially unverified]**).

Questionnaire study of developers. Pillars are well understood and widely used for *early* decisions
and team alignment, but application "is often inconsistent, declines over the course of development,
and is challenged by vagueness, difficulty in operationalization, and insufficient documentation."
Some participants reported pillars are rarely referenced after creation.

Practitioner-side criticism converges: pillars that are adjectives ("surprise and delight") cannot
resolve a design conflict, and pillars can encourage atomised design (each pillar owned by a
different discipline, nothing owning the whole)
(<https://gamedesignskills.com/game-design/design-pillars/>; Riot lead-designer panel notes at
<https://designdive.substack.com/p/design-dive-18> — both weak, practitioner-blog evidence).

> **Transferable mechanism.** If pillars are adopted at all, make them **falsifiable** and pair each
> with an explicit **anti-pillar** ("what this game is not"). The repo's skill already demands
> "write the negative space" — pillars are the place where that rule has the most leverage, because
> a vague positive pillar is exactly the kind of text an agent will cite to justify anything.
> **Honest finding: do not build tooling around pillars.** The only empirical study of them says
> they decay and go unreferenced.

---

### A2. Narrative and dialogue tooling — and specifically what their compilers check

This is the highest-value part of the slice for us: these are decades-old, shipped, *mechanical*
validators for a branching, cross-referenced, writer-authored corpus. Our docs corpus is
structurally the same kind of object.

#### A2.1 Yarn Spinner — the most complete diagnostic catalogue in the field

Primary: the published error-code table
<https://www.yarnspinner.dev/docs/yarn-spinner-editor/05-errors/> and the per-diagnostic definition
files in the repo, e.g.
<https://github.com/YarnSpinnerTool/YarnSpinner/blob/main/YarnSpinner.Diagnostics/Definitions/YS0008-UnreachableCode.md>.

Each diagnostic is a markdown file with front matter (`name`, `code`, `tags`, `description`,
`messageTemplate`, `summary`, `defaultSeverity`) — i.e. *the validator's rule set is itself a
documented, front-mattered corpus*. Severity is tiered error / warning / info.

The rules worth stealing, grouped by what they are actually protecting:

| Yarn code | Rule | Corpus analogue |
|---|---|---|
| YS0012 | Jump to undefined node | A citation/link resolves to nothing — already enforced for `*Heading* in `doc.md`` |
| YS0011 | Duplicate node title | Two docs claim the same identity; same family as `owns` collisions |
| YS0018 | Duplicate line ID | Two entries claim the same stable ID |
| YS0008 (warn) | Unreachable code | A doc/section no reference path reaches: **orphan detection** |
| YS0015 (warn) | Cyclic node dependency | A reference cycle between docs — "A see B, B see A" with no content |
| YS0003 (warn) | Undeclared variable (used but never declared) | A front-matter value or tag used but not in the configured vocabulary |
| YS0010 (info) | Unused variable (declared, never used) | A declared `owns` topic or `area` nothing ever cites |
| YS0016 (warn) | Unknown character — speaker not in the project's `characters` list | A doc naming an entity (NPC, system, faction) absent from the registry |
| YS0031 | In a node group, if any node has a `when:` clause all must, with `when: always` as fallback | Partial-coverage rule: if any sibling declares a condition, all must |
| YS0027 | Invalid node name (letters/digits/underscore only) | Slug hygiene for filenames and `owns` entries |
| YS0044 | A "shadow" line must have text identical to its source line | Duplicated content must be byte-equal to its source or is an error, not a drift |

Three structural ideas behind the catalogue are more valuable than any single rule:

1. **Severity tiers with distinct meanings.** Errors block; warnings are reachability/consistency
   smells; *info* is pure dead weight (declared-but-unused). Our gate is currently binary.
2. **Stable, cited diagnostic codes.** `YS0008` is greppable, documentable, and suppressible in a
   way that a prose error message is not. A docs gate whose findings have codes can be referenced
   from a doc ("this file is `exempt: [length]` because …" generalises to "`# gate: allow DC014`").
3. **The declaration/usage duality.** Every name is either declared and used, declared and unused,
   or used and undeclared — and all three are diagnosable. This is directly applicable to `owns`,
   `area`, `track`, `needs`, and to entity names in a lore corpus.

Also notable, and relevant to the project's framing: the Yarn Spinner team publishes an explicit
anti-AI stance, <https://www.yarnspinner.dev/blog/why-we-dont-use-ai/>. If the toolkit ever suggests
generating `.yarn` content, that is a licensing/community fact worth knowing.

#### A2.2 Ink — strong reference resolution, deliberately weak reachability

Primary: the compiler source. I grepped every `.cs` under `compiler/` in `inkle/ink@master` for
error and warning sites.

**Errors** are almost entirely *name resolution and arity*:

- `target not found: '<x>'` — `compiler/ParsedHierarchy/Divert.cs:262`
- arity mismatch: `to '<knot>' requires N arguments, …` — `Divert.cs:320`
- `… name has already been used for a <var|knot|stitch|list item> on <line>` — the
  `NameConflictError` path, `compiler/ParsedHierarchy/Story.cs:382-491`; a stitch may not share a
  name with a VAR, an argument may not shadow an outer name, reserved words and built-in function
  names are rejected (`Story.cs:423,428`)
- `Variable could not be found to assign to: '<x>'` and `Can't re-assign to a constant` —
  `compiler/ParsedHierarchy/VariableAssignment.cs:98,100`
- functions are structurally constrained: a function may not contain stitches, diverts, or choices
  (`compiler/ParsedHierarchy/FlowBase.cs:376-395`)
- `Duplicate EXTERNAL definition of '<x>'` — `Story.cs:369`
- `Ambiguous item name '<x>' found in multiple sets, including <a> and <b>` — `Story.cs:255`

**Warnings** are a short list, and they are all *authoring-intent* warnings, not reachability:

- "Apparent loose end exists where the flow runs out. Do you need a '-> DONE' statement, choice or
  divert?" — `FlowBase.cs:398-410`. The message is extended with a hint naming the knot the author
  probably meant to fall through to.
- empty / blank choice (`InkParser_Choices.cs:86,90`), misread `else:` as content
  (`ConditionalSingleBranch.cs:71`), duplicate item in a LIST (`List.cs:43`), read-count used where a
  function call was meant (`VariableReference.cs:122`), `return` without `~`
  (`InkParser_Content.cs:48`), and an author-authored `TODO:` surfaced as a compiler warning
  (`InkParser_AuthorWarning.cs`).

Two findings here:

- **Ink does not warn about unreachable knots.** Every divert target must exist, but content nothing
  diverts to compiles silently. Yarn does flag it (YS0008). A third-party write-up of ink's
  "compiles but is wrong" failure modes exists at
  <https://github.com/bschollnick/ink_engine/blob/main/docs/ink_when_it_compiles_but_is_wrong.md>
  (**weak source**, not inkle's, but its enumerated structural rules match what I read in the
  compiler).
- **`TODO:` in the source becomes a compiler warning.** That is a cheap, high-value convention: the
  marker you leave for yourself is surfaced by the same mechanical pass that checks correctness, so
  it cannot be forgotten.

> **Transferable mechanism (the big one).** Split our checks the way these two compilers do:
> *resolution* errors (a citation, `owns` reference, `needs` id, or `docs:` target that does not
> exist — hard failure) versus *reachability/intent* warnings (a doc nothing links to, a section
> whose body never terminates in a conclusion, a `TODO:` marker). And adopt ink's **hint-carrying
> error messages**: not "target not found" but "target not found; did you mean the doc that owns
> this topic?" — agents act on hints.

#### A2.3 Twee / Twine — a plain-text spec behind a visual tool

Primary: the IFTF Twee 3 specification
<https://github.com/iftechfoundation/twine-specs/blob/master/twee-3-specification.md>, announced at
<https://blog.iftechfoundation.org/2020-03-04-three-twine-specs.html>; reference compiler Tweego
<http://www.motoslave.net/tweego/docs>.

The transferable part is not the language but the *governance*: a visual, GUI-first authoring tool
is backed by a formally specified line-oriented plain-text format (`:: PassageName [tag1 tag2]
{"metadata":…}`) with special passages (`StoryTitle`, `StoryData`) carrying project-level data, so
the content is diffable, greppable and compilable outside the GUI. Twine's own tags are explicitly
documented as organisational metadata that mostly does not change runtime behaviour
(<https://twinery.org/reference/en/editing-stories/tagging.html>) — the same role our front matter
plays.

#### A2.4 articy:draft, Dialogic, and the shape of the rest

- **articy:draft** (<https://www.articy.com/en/articydraft/feature-list/>) is the commercial
  database-backed option: nested flow, entity/template system, built-in localisation columns,
  exports to Unity/Unreal/JSON. Its real selling point for production is that **writing, entity data
  and localisation live in one typed database**, so a missing translation or a dangling entity
  reference is a query, not a grep. Its real cost is a proprietary binary project file. I found no
  Bevy integration.
- **Dialogic 2** is Godot-only.
- I found no Bevy integration for Twine/Twee beyond a parsing crate (`twee-v3` on docs.rs).

#### A2.5 Bevy-side reality check (verified against crates.io, 2026-12-24)

| Crate | Latest | Last updated | Downloads | Note |
|---|---|---|---|---|
| `yarnspinner` | 0.10.0 | 2026-11-10 | 59,897 | official Rust port, YarnSpinnerTool org |
| `bevy_yarnspinner` | 0.10.0 | 2026-11-10 | 55,480 | official Bevy plugin; docs at <https://docs.yarnspinner.dev/yarn-spinner-for-other-engines/bevy> |
| `bladeink` | 2.1.0 | 2026-10-17 | 23,800 | full Rust port of ink's runtime (not the compiler) |
| `inkling` | 0.12.5 | 2020-09-11 | 34,867 | partial ink implementation, **unmaintained since 2020** |
| `bevy-brink` | 0.0.17 | 2026-09-14 | 1,799 | Bevy asset integration for the `brink` ink compiler+runtime; `brink` itself is 0.0.1, 29 downloads — **pre-alpha, do not depend on it** |
| `kataru` | 0.2.3 | 2026-07-20 | 14,014 | YAML dialogue engine, Rust-native |
| `bevy_fluent` | 0.16.0 | 2026-10-26 | 55,387 | Project Fluent localisation for Bevy |
| `dramaturge` | 0.3.1 | 2026-11-08 | 195 | branching dialogue + character memory; negligible adoption |

Conclusion: **Yarn Spinner is the only narrative stack with a first-party, currently-maintained Bevy
integration**, and it is the one whose compiler has the diagnostic catalogue above. Ink is reachable
via `bladeink` but you compile `.ink` → JSON with inkle's C#/JS compiler out-of-band, which means a
non-Rust toolchain step in a containerised harness. Bevy 0.20 compatibility of
`bevy_yarnspinner` 0.10 is **[unverified]** — version numbers line up with a recent Bevy but I did
not check the manifest.

---

### A3. Automated validation of branching content: ChoiceScript's quicktest/randomtest

This is the single strongest piece of prior art in the slice.
Primary: <https://www.choiceofgames.com/make-your-own-games/testing-choicescript-games-automatically/>
plus the two follow-ups
<https://www.choiceofgames.com/2018/01/how-to-get-the-most-out-of-automated-testing-part-1/> and
[part 2](https://www.choiceofgames.com/2018/01/how-to-get-the-most-out-of-automated-testing-part-2/).
Choice of Games has shipped hundreds of commercial branching novels behind these two tools since
~2010.

**Quicktest** — symbolic-ish exhaustive exploration. It attempts every `#option` of every `*choice`
and *both* sides of every `*if`, forking a copy of the interpreter at each branch. To stay fast it
"cheats": a line already verified by an earlier copy terminates later copies. Output is pass/fail
plus a list of `UNTESTED` lines = **dead content no player can reach**.

**Randomtest** — N random playthroughs (recommended ≥10,000) producing a **hit-count report per
line**, plus a full log of exactly which option index was chosen at each choice so any failure is
reproducible by hand.

The engineering details that make it work are the interesting part:

- **Randomtest is deterministic**: fixed PRNG seed, so a failure reproduces exactly, and a pass after
  a fix is meaningful. To get more coverage you raise the iteration count or the *starting seed*,
  not re-run. (The docs note this "catches a lot of people by surprise".)
- **`*bug` assertions**: an author-placed statement that crashes with a message. Randomtest reports
  the exact choice path that reached it. Quicktest deliberately *ignores* `*bug`, because its
  branch-forking would always reach it.
- **Known false-positive class, documented**: Quicktest explores `*if` branches that are logically
  impossible, so it reports "fake bugs"; the prescribed fix is to make the exhaustiveness explicit
  with `*else` rather than to suppress the check. The tooling documents its own unsoundness.
- **"Avoid used options" mode**: biases random play toward least-tested options — finds bugs faster,
  but loses the bugs that need the *same* option repeated.
- **A hard-coded-text lint**: "highlight gender pronouns" colours literal `he` red and `${he}` blue in
  the log, so hardcoded pronouns are visible. This is a localisation/variable-leak lint delivered
  through the playthrough log.
- The docs are blunt that neither tool is sufficient: "All types of tests are necessary… nothing can
  ever truly replace manual testing!"

> **Transferable mechanism.** This maps almost one-to-one onto the scenario runner + `--seeds N`
> sweep already mined from `exergon`/`instar`: (1) a *deterministic-seed* sweep whose failures
> reproduce from the logged decision sequence; (2) a **hit-count/coverage report** over content units
> so unreachable content is a reported defect, not a discovery at ship; (3) **in-content assertions**
> (`*bug`) that the exhaustive pass deliberately ignores and the random pass deliberately hunts;
> (4) a documented false-positive class with a prescribed *structural* fix rather than a suppression.
> Applied to our corpus rather than to a game: an exhaustive pass over documents/links reporting
> unreached sections, plus a sampled pass that follows citation chains.

---

### A4. Worldbuilding and continuity tooling

#### A4.1 The serious end: a continuity database with an owner

The best primary source is the Lucas Licensing "Keeper of the Holocron" interview — Leland Chee's
job was Continuity Database Administrator, checking every licensed work against a single structured
database of entities and events, with an explicit canon-tier field
(<https://gameinformer.com/b/news/archive/2009/10/08/feature-loremasters>).

Two things make this work and neither is note-taking: **one entity = one record with a stable id**,
and an explicit **authority/canon-level field** on each record so conflicts are resolved by rule
rather than by argument. Our front matter already has `status:` doing the authority job for docs;
the lesson is that an entity corpus needs the same field, and that someone (or some gate) must own
the contradiction check.

#### A4.2 The Obsidian/Dataview pattern: the two queries that matter

The worldbuilding-vault genre is mostly note-taking theatre, but a consistent and genuinely useful
pattern appears across serious vaults: one note per entity, typed front matter (`type`, `faction`,
`status`), links as the relation table, and Dataview queries as views. See TJ Trewin's public vault
setup
(<https://vault.tjtrewin.com/Worldbuilding/Guides+%26+Resources/Obsidian.md/Setting+up+an+Obsidian+vault+for+worldbuilding>)
and the citation-grounded template at
<https://github.com/fork-archive-hub/worldbuilding-kb-template>.

The two queries every mature vault builds, and which are really *lints*:

1. **Uncreated files** — a `[[wikilink]]` to a note that does not exist. Dangling reference.
2. **Unlinked files** — a note nothing links to. Orphan.

That is exactly Yarn's YS0012 (jump to undefined node) and YS0008 (unreachable code), rediscovered by
worldbuilders. The convergence is the finding: **two independent communities, with no shared
lineage, both end up checking dangling references and orphans.** That is strong evidence those two
rules are the irreducible core of corpus validation.

World Anvil and Campfire are commercial SaaS with no exportable formal model worth copying; I found
no primary evidence of a validation capability beyond templates and linking. Skip them.

---

### A5. Project management at solo / small-team scale

#### A5.1 ADRs: the one genuinely well-evidenced documentation practice

Origin: Michael Nygard, "Documenting Architecture Decisions", 2011
(<https://www.cognitect.com/blog/2011/11/15/documenting-architecture-decisions>; the frequently-cited
`thinkrelevance.com` URL now redirects there).

The substantive evidence is the two-year experience report: Keeling & Runde, *Distribute Design
Authority with Architecture Decision Records*, Agile2018
(<https://agilealliance.org/resources/experience-reports/distribute-design-authority-with-architecture-decision-records/>).
~80 ADRs across two dozen repos, IBM Watson Discovery. What they learned, in their words:

- **"Not every decision we make should go into an ADR!"** The team flooded the template with design
  guidelines, policies and API changes. The fix was two-part: tighten the template with guidance on
  what makes a decision *architectural* (influence on quality attributes, strategic technical debt),
  **and add other lightweight document types** so the ADR was not the only available shape. Their
  canonical bad example is an ADR titled "N is configurable".
- **"Explore first at a whiteboard and only record a decision once a decision had actually been
  made."** Recording an idea as an ADR produced review churn; the record is a product of a decision,
  not a vehicle for making one. (The repo's existing rule — "a decision note records a decision
  already made; proposals are work items" — is the same rule, independently derived. This is
  confirmation, not a new idea.)
- **Scope follows the decision.** Component-local decisions live with the component; cross-cutting
  decisions (gRPC over REST) needed a *separate repository* for cross-cutting documentation, because
  storing them with one component hid them from the others.
- **Measured correlation**: "our most problematic service had only two ADRs. Other services that
  were the same age and experienced far fewer issues had nearly a dozen." Causation is not
  established and they do not claim it, but it is the only quantitative signal I found anywhere in
  ADR literature.
- **Onboarding is the clearest win.** Two separate rotated-in engineers describe reading the decision
  log and being productive the next morning.
- **Honest failure**: after two years "only about half of the team recorded ADRs as part of their
  regular development practice", and consequences recorded in ADRs were *forgotten*: "Nine months
  after launch, our training systems started to buckle from too much load. We knew there would be
  performance problems… This was in the ADR but we forgot about it."
- Their own wish-list is instructive: "Clippy for ADRs" — something that tells you when you churned
  a bunch of code and forgot to record a decision, and whether an ADR is good or bad.

> **Transferable mechanisms.** (a) The **"N is configurable" test**: a gate check that a decision
> note states a consequence that touches something durable, and a named alternative that was
> rejected — a note with one consequence and no rejected option is the documented anti-pattern.
> (b) **Churn-without-decision detection** — their explicitly-wished-for "Clippy for ADRs" is
> buildable here: compare files changed since the last decision note against the areas those notes
> claim; a large change in an `area` with no decision note is a prompt, not an error.
> (c) **Latent-consequence re-surfacing**: the "we forgot about it" failure is the strongest argument
> for the repo's existing `parked` + `hardens:` mechanism (name the event that makes the item due
> again) — and for applying it to decision *consequences*, not just work items.

Critical secondary literature on ADR rot exists but is almost entirely SEO-grade blog content; the
one academic item is Springer, *Architecture Decision Records in Practice: An Action Research Study*
(<https://link.springer.com/chapter/10.1007/978-3-031-70797-1_22>), three-month observation of a
markdown-based ADR approach reporting challenges in documentation culture and knowledge transfer
— **[unverified, paywalled]**.

#### A5.2 Fossil's explicit rejection of tickets-as-files-in-the-tree

This is the most directly relevant critique of our `work/` design, and it is a primary source:
<https://fossil-scm.org/home/doc/tip/www/bugtheory.wiki>. Fossil deliberately does *not* store
tickets as files in the source tree, for three stated reasons:

1. check-ins are immutable, so a ticket added later cannot be part of an earlier check-in;
2. "any project of reasonable size and complexity will generate thousands and thousands of tickets,
   and we do not want all those ticket files cluttering the source tree";
3. ticket permissions should differ from commit permissions — outsiders must be able to file tickets
   without commit rights and without a checkout.

Instead tickets are **append-only name/value change artifacts replayed in timestamp order** into a
local SQLite `TICKET` table whose schema is *local* state (each repo may define its own columns and
views, and changing the schema re-runs the replay). Consequence: "tickets do not branch" —
independently entered changes merge automatically.

How this lands for us: reasons (1) and (3) do not apply (one solo developer, agents with checkout
access, no public filing). Reason (2) does, and the repo already answers it by **deleting work items
on close** — that is precisely the mechanism that prevents the thousands-of-files outcome Fossil
feared. The genuinely transferable idea is the **replay/projection split**: global shared facts
(the items) versus local, regenerable views (`work/STATUS.md`, already generated and never
hand-edited). Fossil formalises what the repo does by convention.

git-bug (<https://github.com/git-bug/git-bug>) is the opposite bet — issues as git objects in
refs, distributed and offline-first, with bridges to GitHub. Worth knowing it exists; it adds a
second storage model and a daemon, which is a poor trade for a solo project whose items are
agent-readable markdown.

HN threads on solo-dev organisation (<https://news.ycombinator.com/item?id=40742831>,
<https://news.ycombinator.com/item?id=41473997>) are the honest practitioner evidence: no consensus,
heavy use of plain files, and recurring reports that the failure mode of in-repo task files is that
they are **always slightly wrong** (finished work not struck out, abandoned items never removed).
The structural answer in both directions is the same: make closing an item *delete* it, and generate
any aggregate view rather than maintaining it.

#### A5.3 Diátaxis: a classifier for end-user handbooks, not a project corpus

<https://diataxis.fr/>. The critiques worth taking seriously:

- it classifies *document kinds* but says little about audience and purpose within a kind
  (<https://d-romero.com/blog/what-diataxis-is-missing>);
- the "how-to" vs "explanation" boundary is genuinely hard to hold in practice
  (<https://discuss.python.org/t/diataxis-and-python-documentation/41836>);
- its own documentation warns, bluntly, **against creating the four empty folders first** and filing
  content into them.

Its adoption evidence is thin — the framework's own site is the main source for its named adopters.

Practically: our corpus is not an end-user handbook. The one Diátaxis idea worth keeping is that
**mixing kinds within one page is the actual defect** — which the repo already encodes as "one
answer per question" and the section-size limit. Vale's experiment in linting per-kind rules by
folder (<https://vale.sh/blog/diataxis>) is a nice demonstration that *the folder, not the prompt,
is what reliably carries the kind* — relevant because our `kind:`/`area:` front matter plays that
role and is machine-enforced rather than inferred.

---

### A6. Localisation readiness

The consensus of the serious sources is small and old:

- IGDA, *Best Practices for Game Localization* (v2.2)
  (<https://igda-website.s3.us-east-2.amazonaws.com/wp-content/uploads/2021/04/09142137/Best-Practices-for-Game-Localization-v22.pdf>):
  do not hard-program UI text into source or scripts; keep text in resource files; mind encoding.
- Godot's i18n docs (<https://docs.godotengine.org/en/stable/tutorials/i18n/internationalizing_games.html>)
  and Microsoft's globalization methodology
  (<https://learn.microsoft.com/en-us/globalization/methodology/pseudolocalization>): **pseudolocalization**
  verifies localisability without any translation — accented, lengthened strings expose both
  hardcoded text and layouts that cannot take 30–40% expansion.
- *Pseudo-Localization – A Must in Video Gaming*, Game Developer
  (<https://www.gamedeveloper.com/programming/pseudo-localization-a-must-in-video-gaming>): pseudo-loc
  should be live "as soon as the first English strings are entered", months before LQA.

The mechanism to copy from the narrative tools specifically:

- **Yarn assigns every line a stable `#line:` tag**, enforces uniqueness project-wide (YS0018),
  forbids a line carrying both `#line` and `#shadow` (YS0017), and requires a shadow line's text to
  be byte-identical to its source (YS0044). Translation is then a string table keyed by line ID, and
  the compiler is what guarantees the keys are sound.
- **ChoiceScript's pronoun highlighting** (A3 above) is a working example of a *hardcoded-text lint*
  that runs as part of normal testing rather than as a separate audit.
- Rust/Bevy side: `bevy_fluent` 0.16 (Project Fluent, <https://projectfluent.org/>) is the maintained
  option; Fluent handles plurals/gender/cases natively where a flat key→string table does not.

> **Transferable mechanism.** Day-one rules that cost nothing and constrain how writing is stored:
> (1) every player-visible string is a lookup by a **stable key that is never reused and never
> renamed**; (2) keys are allocated by the tool, not hand-typed, and uniqueness is a gate check;
> (3) a pseudolocalisation mode exists from the first string; (4) a lint for literal player-facing
> text in Rust source. Note the interaction with our headless-marker contract: a pseudo-loc run is
> exactly the kind of deterministic, marker-checkable run `run_app.sh --expect` already supports.

---

## Part B — LLM / agent-based prior art

### B1. Spec-driven development: the first real evidence, and it is sobering

Two studies landed in 2026 and they are the best evidence available on whether
markdown-specs-for-agents work.

**Agarwal, Singhal, Macvean, Vasilescu & Breaux (CMU + Google), *Spec-Driven Development as
Prescribed and as Practiced*, arXiv:2608.25202** <https://arxiv.org/html/2608.25202v5>.
21 interviews (8 of them tool *makers*), 154 Reddit records, and SpecMine — a released corpus of
470,795 spec files from 73,030 public repos, filtered to 266 active, licensed, ≥10-star repos with
≥10 spec commits. Findings relevant to us:

- **Prescription vs practice diverges on exactly one axis: implementation detail.** Tool makers say
  keep the *how* out of specs; OpenSpec and Spec Kit tell users so explicitly. In the repository
  sample **77.6% of specs contain implementation detail**, 58.2% at section scale or more; 75% name
  classes, functions, file paths, data structures or library versions. Users add the *how* precisely
  where they distrust the agent's capability.
- **Spec rot is the named, dominant complaint**: "every SDD framework gets the same complaint: spec
  rot" (R96). **81.5% of spec files have exactly one recorded commit** — they are written once and
  never revised.
- **Three retention strategies exist in the wild**: living spec, accumulated change record, or
  discard-after-implementation keeping only tests/folder docs. Tool makers mostly keep living specs;
  users are split. In OpenSpec repos archived change records outnumber living capability specs ~3:1
  (19,067 vs 6,644).
- **Review is largely not happening.** 98.3% of spec files with history have a single author; 68.5%
  of inline PR comments on specs are from bots. Most tool users read specs only partially or
  delegate review to another model. One participant named the result "verification debt".
- **SDD is used selectively** — 82.0% of specs describe *new features*; practitioners skip it for
  bugs, small tasks, hotfixes and prototypes.
- **Nearly nobody uses a tool as published** (customisation was the most frequent Reddit code);
  "building one's own SDD tool" is the modal behaviour.
- Collaboration benefit appears only where specs cross role boundaries; in developer-only teams it is
  "not a ton", and for solo developers the collaboration is with the agent.

**Hill, *Specification Artifacts in Open-Source Pull Request Workflows Do Not Reduce Defects*,
ESEM 2026**
<https://drops.dagstuhl.de/storage/00lipics/lipics-vol394-esem2026/LIPIcs.ESEM.2026.84/LIPIcs.ESEM.2026.84.pdf>.
88,052 PRs across 119 repositories. **None of the five hypotheses are supported**; after propensity
matching on just-in-time risk, spec'd and unspec'd PRs are indistinguishable in defect introduction
(−0.6pp, p = 0.1x). Caveat the authors and the CMU paper both state: this operationalises "spec" at
the PR level (linked issues, references to design docs), not tool-generated `spec.md` files, so it
is not a direct test of SDD tools.

Practitioner-side, Martin Fowler's series is the most careful
(<https://martinfowler.com/articles/exploring-gen-ai/sdd-3-tools.html>): spec-kit "created a LOT of
markdown files for me to review. They were repetitive, both with each other, and with the code" —
the review burden moves rather than disappears. Scott Logic's hands-on
(<https://blog.scottlogic.com/2025/11/26/putting-spec-kit-through-its-paces-radical-idea-or-reinvented-waterfall.html>)
asks the obvious question in its title.

> **What this means for us.** The repo's existing design already dodges the three measured failure
> modes: `owns`-scoped living docs rather than per-change specs (avoids the 3:1 archive pile-up),
> deletion on close (avoids accumulating dead specs), and a mechanical gate (substitutes for the
> human review that the data says does not happen). The remaining exposure is **spec rot**, which no
> tool in the study solved, and for which the only mechanism anyone proposes is *checking
> spec↔code consistency at change time* — which the CMU paper notes participants described "mainly
> when changes are completed rather than over time."

### B2. LLMs in game narrative production

- **Ubisoft Ghostwriter** (announced GDC 2023,
  <https://news.ubisoft.com/en-us/article/7Cm07zbBGy4Xml6WgYi25d/the-convergence-of-ai-and-creativity-introducing-ghostwriter>;
  coverage <https://www.gamedeveloper.com/marketing/here-are-more-details-on-ubisoft-s-narrative-ai-tools-from-gdc-2023>).
  Scope is deliberately narrow: first drafts of **barks** only, with a writer-in-the-loop
  pairwise-selection UI. Reception from writers was publicly negative
  (<https://www.videogameschronicle.com/news/ubisoft-developer-explains-its-ai-writing-tool-in-more-detail/>).
  Four years on I found no evidence of a shipped title crediting Ghostwriter output — **absence of
  evidence, stated as such**.
- **NEO NPC / Teammates** (Ubisoft + Inworld + NVIDIA): still research prototypes. The team grew from
  ~25 to 80+ and was spun into a subsidiary (Motherbrain) in Nov 2026; Teammates is a 30-minute
  internal FPS playtest, with no announced product
  (<https://www.gamesindustry.biz/ubisofts-ai-npc-project-can-now-deliver-sarcastic-gms-helpful-team-mates-and-hidden-lore-and-is-being-playtested-now>,
  <https://gamesbeat.com/ubisofts-teammates-demo-showcases-the-future-of-ai-npcs-with-some-growing-pains/>).

**Finding, stated plainly: generative narrative *content* in shipped games is still essentially
unevidenced.** The one durable production use is drafting the most disposable text (barks) under
writer selection. Nothing here argues for an agent that writes game dialogue; it argues for agents
that write and check *structure* around human- or jointly-authored text.

### B3. Tooling-community stance

Yarn Spinner, the only narrative tool with first-party Bevy support, publishes an explicit "we don't
use AI" position (<https://www.yarnspinner.dev/blog/why-we-dont-use-ai/>). Not a technical blocker,
but relevant if the toolkit ships skills that generate `.yarn` files.

### B4. LLM worldbuilding/continuity tools

Everything I found in this space (LoreHub, Inkwarden, CanonBoard, loreon, "MythWeave") is either a
marketing site or an AI-generated repo, with no measurement and no shipped game behind it. The
recurring pitch — "canon as state, not prose", an entity store with an index of names — is the same
idea as the Lucas continuity database (A4.1) with worse evidence. **Treat this area as hype.** The
transferable idea predates LLMs and is in A4.

---

## What failed / what to avoid

1. **The exhaustive GDD.** Died for a measured reason: it grew until nobody read it
   (Colby & Colby, quoting Hagen 2010). The corpus's ~400-line doc / ~80-line section caps are the
   right instinct; the failure mode to watch is an agent "improving" a doc by adding qualifiers.
2. **Design pillars as a tooling target.** The only empirical study says they are vague, hard to
   operationalise, under-documented, and "rarely referenced after their initial creation". Write
   them if you like; do not build gates, templates or agents around them.
3. **Keeping the design doc in sync with iteration.** Real small studios consciously don't. A rule
   that demands it will either be ignored or will generate churn. Record contract changes only.
4. **ADRs for everything.** "N is configurable" is the documented anti-pattern; the IBM team's fix
   was *more document types*, not a stricter ADR template. Also note their honest outcome: after two
   years only half the team wrote them unprompted.
5. **Recording a decision before it is made.** Produced "a lot of churn during reviews" at IBM. The
   repo's proposal-is-a-work-item rule already prevents this; do not relax it.
6. **Writing down consequences and then forgetting them.** IBM's load problem was *in* the ADR. A
   corpus that records latent consequences without a re-surfacing mechanism records them for nobody.
7. **Spec-driven development as practised.** 81.5% of spec files are never revised; 77.6% contain the
   implementation detail their own tools tell users to omit; 98.3% single-author; defect reduction
   not demonstrated at PR scale. The specific trap for us: generating a *new* spec document per
   change produces an archive that outnumbers the living docs 3:1.
8. **Reviewing markdown instead of code.** Fowler's observation — the generated specs were
   "repetitive, both with each other, and with the code". Any document the gate cannot check and the
   human will not read is a cost with no counterpart.
9. **Empty Diátaxis folders.** Its own docs forbid it; so does every write-up of its failure modes.
   Applies to any taxonomy: do not create the categories before there is content to file.
10. **Tickets as thousands of files in the tree.** Fossil's stated reason for rejecting the model.
    Our `work/` survives this only because closing deletes; if that rule ever softens, this is what
    happens.
11. **LLM-generated lore/continuity tools.** No measurement, no shipped titles, heavy marketing.
    Building on this is building on sand.
12. **Generative dialogue in shipped games.** Four years after Ghostwriter, the public record shows
    prototypes and one narrow bark-drafting tool with hostile writer reception. Not a foundation.
13. **Ink's silent unreachable content.** A cautionary data point about validator design: a compiler
    that resolves every reference but never asks "what does nothing reference?" lets dead content
    accumulate invisibly. Both halves are needed.

---

## Ranked list — highest value for this project

1. **Port ChoiceScript's quicktest/randomtest split to the corpus and the scenario runner.**
   Exhaustive pass → reports *unreachable* units; seeded-deterministic random pass → hit counts plus
   a replayable decision log; author-placed assertions that the exhaustive pass ignores and the
   random pass hunts; a documented false-positive class with a structural fix. This is 15 years of
   shipped commercial practice and it matches the harness's determinism guarantees exactly.
   <https://www.choiceofgames.com/make-your-own-games/testing-choicescript-games-automatically/>
2. **Adopt Yarn Spinner's diagnostic model for `docs_check.py`**: stable diagnostic codes, three
   severity tiers (error / warning / info), one front-mattered definition file per rule, and the
   declaration-vs-usage duality applied to `owns`, `area`, `track`, `needs`
   (used-but-undeclared = warning; declared-but-unused = info).
   <https://www.yarnspinner.dev/docs/yarn-spinner-editor/05-errors/>
3. **Add the two rules that two unrelated communities both converged on**: dangling reference
   (YS0012 / Obsidian "uncreated files") and orphan (YS0008 / "unlinked files"). The gate already
   checks citations resolve; the orphan half — a doc or section nothing reaches — is the missing one,
   and it is the half ink omits and pays for.
4. **Two-tier content model from the Cerny Method**: a stable **macro table** (one row per content
   unit × mechanics introduced) in `docs/`, and disposable **micro specs** in `work/`. The macro
   table doubles as a coverage surface — every row must have an owning doc and, if unimplemented, a
   work item. <https://media.gdcvault.com/GD_Mag_Archives/GDM_June_2002.pdf>
5. **Build "Clippy for ADRs"** — the thing the IBM team explicitly wished for and never built:
   detect significant change in an `area` with no corresponding decision note, and flag a decision
   note that states no rejected alternative and no durable consequence (the "N is configurable"
   test). <https://agilealliance.org/resources/experience-reports/distribute-design-authority-with-architecture-decision-records/>
6. **Extend `parked` + `hardens:` to decision consequences.** IBM's single most expensive documented
   failure was a known consequence recorded and then forgotten. A consequence with a named
   re-surfacing trigger is the mechanism; the repo already has the primitive for work items.
7. **Localisation keys from day one, enforced by the gate**: tool-allocated stable string keys,
   uniqueness as a check (Yarn YS0018), never renamed/reused, plus a lint for literal player-facing
   text in Rust source, plus a pseudolocalisation run mode validated through the existing
   `run_app.sh --expect` marker contract. Costs ~nothing now, unrecoverable later.
8. **Adopt ink's two conventions that cost one rule each**: a `TODO:` marker in a document surfaced
   as a gate *warning* (so the note to self cannot be lost), and **hint-carrying diagnostics** —
   every error names the probable intended target, because agents act on hints and re-grep without
   them. (`compiler/ParsedHierarchy/FlowBase.cs:398-410`, `Divert.cs:262` in `inkle/ink`.)
9. **One-pager document tier** per system — the artefact Librande showed actually gets read, and the
   one that survives retrieval out of context. Purpose, inputs/outputs, non-goals, one screen.
10. **If dialogue tooling is ever needed, it is Yarn Spinner.** `bevy_yarnspinner` 0.10.0 is the only
    first-party, currently-maintained Bevy narrative integration (crates.io, 2026-12-24), and it is
    the one whose compiler gives us the diagnostics above for free. Ink via `bladeink` means a
    non-Rust compile step in the container; `brink`/`bevy-brink` are pre-alpha.

---

## For other slices

- **GameVerification**: ChoiceScript's randomtest is directly a prior art for the `--seeds N` balance
  sweep — deterministic seed, replayable decision log, per-line hit counts, and in-content `*bug`
  assertions ignored by the exhaustive pass. Worth your attention, not just mine.
- **AgentArchitecture**: the CMU SpecMine study (arXiv:2608.25202) has hard numbers on agent-facing
  markdown — 81.5% single-commit specs, 98.3% single-author, 68.5% bot review comments, and the
  finding that nearly nobody uses an SDD tool as published. That is evidence about *your* slice's
  core premise.
- **GameProduction**: the Cerny Method's preproduction/production boundary and "publishable first
  playable" is production methodology, not design documentation; I only took the macro-design
  artefact from it.
