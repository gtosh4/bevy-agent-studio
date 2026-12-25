---
kind: decision
status: decided
date: 2026-12-25
title: "Bevy API facts come from the vendored sources, and renames are rejected before the compiler sees them"
tags: [bevy, agents, tooling, skills]
---

# Bevy API facts come from the vendored sources, and renames are rejected before the compiler sees them

**Decision:** `scripts/bevy/facts.py` is the instrument for establishing a current Bevy fact. It
answers from three local sources — the vendored crate sources for the pinned version, the example
index generated into the `bevy` crate, and `cargo check` — and it carries a rename map built from
Bevy's own migration guides. A pre-commit hook runs `facts.py check` on staged files and rejects
an identifier Bevy renamed away **with the replacement in the message**. The map is committed, so
the hook works offline and identically for everyone, and is rebuilt deliberately when the pinned
version changes. `skills/bevy-ground-truth/SKILL.md` documents the instrument and nothing else.

**Rationale:**

- Recalled Bevy is usually wrong, and confidently so. `bevy_cheatbook` dominated Bevy's presence
  in training data and is frozen around 0.14 with an upstream notice that it is unmaintained, so
  stale API knowledge arrives in an idiomatic register that reads as authoritative.
- A rename is the failure the compiler handles worst: it reports an unknown name and says nothing
  about the new one, so the author searches. Naming the replacement at the point of rejection
  turns minutes into seconds, and it is the only part of this that no other tool does.
- The map is built by reading prose, so some pairs are misread. Two guards keep a false positive
  from blocking a correct commit, which matters because one bad rejection teaches an author to
  bypass the hook: an entry only blocks if the name is **absent from the pinned sources**, which
  is ground truth rather than a reading of a sentence, and bare lowercase names are advisory
  because `paused` collides with ordinary code while `EventWriter` does not.
- No embeddings index. The question is exact — does this name exist, what replaced it — and a
  fuzzy nearest-neighbour answer to an exact question is worse than no answer. Ripgrep over 68
  vendored crates returns in half a second.
- No version compatibility table. Ecosystem lag after 0.20.0 measured 1–24 days with several
  crates shipping release candidates early, and a table published ten weeks before this work was
  ~70% wrong. The query ships; the table does not.

## Division of work with the language server

`lsp` wins every question it can answer about symbols in the project's own code: it follows
re-exports, resolves generics, and renames across files without dropping a callsite. The
instrument covers what a language server structurally cannot. A missing symbol yields an empty
result, which is indistinguishable from a server still indexing — the worst possible failure for
a question about whether something exists — while `facts.py find` reports absence explicitly and
exits non-zero. A cross-release rename is not in any present-version index. A hook needs a
rejection that names the replacement. And a definition is not a usage, which is what the example
index supplies.

Cost decides the common case: `facts.py` needs no server, no build and no index, whereas a
language server facing a Bevy workspace must first index the engine and its dependency tree.

**Verified:** the map holds 216 entries from six migration guides, of which 162 are confirmed
absent from the vendored 0.20.1 sources and 117 are blocking. `EventWriter -> MessageWriter` is
present and attributed to **0.17**, correcting a claim made earlier in this project that it landed
in 0.20. Three lookups were timed against the pinned version: `find MessageWriter` resolves to
`bevy_ecs-0.20.1/src/message/message_writer.rs:62` in 0.52 s, `examples gltf` returns four matches
in 0.15 s, and `find EventWriter` reports absence plus the replacement in 0.5 s.

On a fixture containing `EventWriter`, `JustifyText` and `Timer::paused`, `check` rejects the
first two by name with their replacements, leaves `paused` alone as advisory, and ignores the
same identifier inside a comment. `check` over `fixtures` and `templates` is clean. 24 unit tests
cover extraction, the blocking rules, scanning and hook installation; most of them assert the
instrument refuses to fire, because a false positive is the failure that matters.

**Notes:** the pre-commit hook **chains** rather than replaces. `git init` copies the user's hook
template directory, so finding an unrelated hook is the normal case, not the exception; the
previous hook is moved to `pre-commit.chained` and run first. Refusing instead, which this
originally did, meant the check was installed nowhere — the scaffolded game repo in the template
test was the first to prove it.

Git hooks are not cloned, so a fresh checkout has none until the installer runs. CI therefore
runs the same check, and CI is where the gate actually holds.

Two limits are structural. The map covers renames announced in migration guides from 0.15 onward,
so a semantic change that kept its name passes silently and only the sources or an example will
show it. And verification compares the final path segment, so a method name that still exists
anywhere in Bevy is demoted to advisory even when its own type dropped it — recall traded for the
guarantee that the hook never rejects valid code.
