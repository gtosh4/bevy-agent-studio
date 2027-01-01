#!/usr/bin/env python3
"""Mechanical validation of the docs/ and work/ corpora.

Deliberately uses the *same* parser the agent navigates with
(`mcp/markdown-outline/server.py`), so a document that validates here is a
document `md_outline` / `md_locate` / `md_grep` / `md_backlinks` see the same
way. A second parser would drift from the first and the corpus would satisfy
neither.

This pass is mechanical only: front matter, ownership collisions, work-item
lifecycle, reference direction. Judgement checks — does the doc still describe
the code, is the decision still true — are an agent's job, not this script's.

    scripts/docs/docs_check.py [repo-root]

Exits non-zero on errors. Warnings never fail the run.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcp" / "markdown-outline"))
from server import parse_document  # noqa: E402

DEFAULTS = {
    # Areas are the coarse routing buckets for design docs. Projects override
    # the list in .docs-check.json; an unknown area is an error so a typo
    # cannot quietly create a new bucket.
    "areas": ["premise", "systems", "world", "interface", "art", "engineering", "process"],
    # Exemptions this script implements. A repo whose own tooling reads further
    # ones adds them here, so they are accepted rather than reported as typos —
    # and a name in neither list still is a typo, which is the point of the
    # list being closed at all.
    "exemptions": ["length", "owns"],
    "max_lines": 400,
    "docs_dir": "docs",
    "work_dir": "work",
    # The stage this project is in, or null for a repo that does not use the
    # ladder. Setting it turns on the rule below; leaving it off changes
    # nothing, so a corpus that predates stages is not retroactively wrong.
    "stage": None,
}

# How reversible a decision is, in order. The ladder exists because the cost of
# a change is not a property of the change: the same edit is free in the first
# column and a migration in the last, and the thing that goes wrong is work
# taken at the wrong end of it.
#
# `stage:` on a work item says which column that item belongs in. An item that
# is not in the project's current stage must be `parked`, with `hardens` naming
# what makes it due — the backlog then shows what is actionable now, and the
# rest is recorded rather than started.
STAGES = {
    # Nothing can be changed later: determinism, the write path, the save and
    # wire formats, the engine version. Cheap now because nothing depends on
    # it; impossible later because everything does.
    "foundation": "what cannot be changed once anything depends on it",
    # Mechanics proven by instruments rather than by feel. Numbers are guesses
    # and content is minimal on purpose: tuning a mechanic that may be cut is
    # the most expensive way to discover it should have been cut.
    "prototype": "whether the mechanics work, measured rather than felt",
    # One path playable end to end, so the parts that can only be judged by
    # feel get judged. Systems still move; content does not exist to be kept.
    "slice": "whether it is good, judged by playing it",
    # Content and tuning at volume. Systems are expensive to move now because
    # the content is authored against them; numbers are still cheap.
    "production": "content and tuning against systems that have stopped moving",
    # Shipped. Save compatibility and what players already expect are now
    # constraints on every change, including the ones that are obviously right.
    "live": "shipped, where compatibility and expectation constrain every change",
}

# md_locate searches headings and front matter only, so a heading is this
# corpus's index entry. These carry no search terms and make a section
# unfindable and uncitable; the words belong in the heading.
VAGUE_HEADINGS = {
    "overview", "notes", "details", "misc", "miscellaneous", "introduction",
    "background", "other", "summary", "info", "information", "general", "stuff",
}
# Beyond this, a retrieved section carries more than the question needed.
MAX_SECTION_LINES = 80
MAX_HEADING_LEVEL = 4
# The corpus cites by heading: *Hit resolution* in `combat.md`.
CITATION_RE = re.compile(r"\*([^*\n]{2,160}?)\*[ \t]+in[ \t]+`(?:docs/)?([A-Za-z0-9._/-]+\.md)`")

WORK_KINDS = {"task", "epic", "decision"}
# The ladder an item climbs. `parked` is deliberately **not** on it: parking
# suspends an item wherever it had got to, so a proposed item parked waiting on
# an event has no plan and owes no report. Treating it as a late stage asks a
# never-planned item for a plan, which is how a real backlog meets this gate
# and is told its untouched items are malformed.
WORK_STATUSES = ["proposed", "planned", "approved", "active", "review"]
PARKED = "parked"
DOC_STATUSES = {"living", "draft", "spec", "generated"}
# `design` argues for something this game decided and is routed by `area`.
# `reference` is material the design docs cite — another game's systems, a
# glossary, a record — and `index` is a roll-up that owns nothing of its own.
DOC_KINDS = {"design", "reference", "index"}
DECISION_STATUSES = {"decided", "superseded"}
GENERATED_MARKER = "<!-- generated"


def normalise_heading(title: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", title.lower()).strip()


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, where: str, msg: str) -> None:
        self.errors.append(f"{where}: {msg}")

    def warn(self, where: str, msg: str) -> None:
        self.warnings.append(f"{where}: {msg}")


def as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    return [str(value)]


def check_outline_shape(doc: dict, rel: str, rep: Report) -> None:
    """Hold a file to the shape that makes md_outline/md_locate worth calling.

    The agent's entry point into any document is its outline, and md_locate
    searches headings and front matter only. A heading is therefore an index
    entry, and a section is the unit that gets retrieved: vague headings are
    unfindable, duplicate headings are uncitable, and an oversized section
    returns a page when a paragraph was asked for.
    """
    headings = doc["headings"]
    if not headings:
        rep.error(rel, "no headings: the whole file is one chunk, md_outline cannot route into it")
        return

    seen: dict[str, int] = {}
    for idx, head in enumerate(headings):
        where = f"{rel}:{head['line']}"
        norm = normalise_heading(head["title"])
        if norm in VAGUE_HEADINGS:
            rep.warn(where, f"heading `{head['title']}` carries no search terms; name the topic")
        if norm in seen:
            rep.error(where, f"heading `{head['title']}` repeats line {seen[norm]}; citations become ambiguous")
        else:
            seen[norm] = head["line"]
        if head["level"] > MAX_HEADING_LEVEL:
            rep.warn(where, f"heading depth {head['level']}; flatten, deep trees outline badly")

        end = headings[idx + 1]["line"] if idx + 1 < len(headings) else doc["lines"] + 1
        own = end - head["line"] - 1
        if own > MAX_SECTION_LINES:
            rep.warn(where, f"section `{head['title']}` is {own} lines; retrieval returns all of it")


def check_citations(path: Path, rel: str, docs_root: Path, root: Path, rep: Report) -> None:
    """`*Heading* in `doc.md`` must resolve, or the citation sends an agent nowhere."""
    text = path.read_text(encoding="utf-8", errors="replace")
    for match in CITATION_RE.finditer(text):
        heading, target = match.group(1), match.group(2)
        line = text.count("\n", 0, match.start()) + 1
        candidates = [docs_root / target, root / target, path.parent / target]
        found = next((c for c in candidates if c.is_file()), None)
        if found is None:
            rep.error(f"{rel}:{line}", f"cites `{target}`, which does not exist")
            continue
        titles = {normalise_heading(h["title"]) for h in parse_document(found)["headings"]}
        want = normalise_heading(heading)
        if want in titles:
            continue
        # A heading in a corpus like this is a sentence, and citing the whole of
        # it inside a sentence of your own does not read. An unambiguous prefix
        # is accepted: it still names exactly one section, and a heading that
        # was deleted or reworded still fails. The prefix must end on a word
        # boundary, so `Charge` does not silently resolve to `Charges`.
        matches = [t for t in titles if t.startswith(want + " ")]
        if len(matches) == 1:
            continue
        if matches:
            rep.error(
                f"{rel}:{line}",
                f"cites *{heading}* in `{target}`, which matches {len(matches)} headings; cite more of it",
            )
        else:
            rep.error(f"{rel}:{line}", f"cites *{heading}* in `{target}`, which has no such heading")


def check_decision(path: Path, front: dict, rel: str, rep: Report) -> None:
    for key in ("kind", "status", "date", "title"):
        if key not in front:
            rep.error(rel, f"decision note is missing front-matter `{key}`")
    if front.get("kind") not in (None, "decision"):
        rep.error(rel, f"decision note has kind `{front['kind']}`, expected `decision`")
    status = front.get("status")
    if status and status not in DECISION_STATUSES:
        rep.error(rel, f"status `{status}` not one of {sorted(DECISION_STATUSES)}")
    date = str(front.get("date", ""))
    if date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        rep.error(rel, f"date `{date}` is not YYYY-MM-DD")
    stem = path.stem
    if date and not stem.startswith(date):
        rep.warn(rel, f"filename does not start with its date `{date}`")


def check_design_doc(
    doc: dict, path: Path, rel: str, cfg: dict, owners: dict[str, str], rep: Report
) -> None:
    front = doc["front_matter"]
    if not front:
        rep.error(rel, "no front matter; design docs need `owns` and `area`")
        return

    status = front.get("status", "living")
    if status not in DOC_STATUSES:
        rep.error(rel, f"status `{status}` not one of {sorted(DOC_STATUSES)}")

    if status == "generated":
        head = path.read_text(encoding="utf-8", errors="replace")
        if GENERATED_MARKER not in head:
            rep.error(rel, "status is `generated` but the file carries no `<!-- generated ... -->` marker")
        return  # generated files are not held to ownership or length rules

    # Not everything under docs/ argues for a decision this game made. A
    # write-up of another game's systems, or a glossary, is material the design
    # docs cite; it belongs to no area and owns no topic, and demanding both
    # forces a false answer. `kind` says which it is, in front matter rather
    # than by filename, so the rule travels to a repo that names files
    # differently.
    kind = front.get("kind", "design")
    if kind not in DOC_KINDS:
        rep.error(rel, f"kind `{kind}` not one of {sorted(DOC_KINDS)}")
    if kind != "design":
        if front.get("area"):
            rep.error(rel, f"`{kind}` docs carry no `area`: only a design doc sits in one")
        return

    area = front.get("area")
    if not area:
        rep.error(rel, "missing front-matter `area`")
    elif area not in cfg["areas"]:
        rep.error(rel, f"area `{area}` not one of {cfg['areas']}")

    exempt = as_list(front.get("exempt"))
    for name in exempt:
        if name not in cfg["exemptions"]:
            rep.error(rel, f"unknown exemption `{name}`, not one of {cfg['exemptions']}")

    topics = as_list(front.get("owns"))
    if not topics and "owns" not in exempt:
        # `exempt: [owns]` is for a document that deliberately owns nothing: an
        # index, or a roll-up of questions each of which belongs to some other
        # doc. Claiming a topic there would take ownership away from the doc
        # that decides it. The exemption existed in the vocabulary and was
        # never honoured, so declaring it changed nothing.
        rep.error(rel, "missing front-matter `owns`: a doc that owns no topic is unroutable")
    for topic in topics:
        if topic in owners and owners[topic] != rel:
            rep.error(rel, f"topic `{topic}` is already owned by {owners[topic]}")
        else:
            owners[topic] = rel

    if doc["lines"] > cfg["max_lines"] and "length" not in exempt:
        rep.warn(rel, f"{doc['lines']} lines, over {cfg['max_lines']}: split it or add `exempt: [length]`")


def check_stage(front: dict, rel: str, cfg: dict, rep: Report) -> None:
    """An item outside the project's stage is recorded, not started.

    The whole value of the ladder is that it costs something to ignore. An item
    for a later stage that sits at `proposed` is indistinguishable from work
    anyone may pick up, and the one reliably expensive mistake in a game is
    building the later stage's thing while the earlier stage's question is
    still open. Parking it keeps the record and removes it from the backlog.

    The same rule catches the opposite and more serious case: an item for an
    *earlier* stage, still open, after the project has moved on. That is
    something the project is already building on top of, unfinished, and it
    fails here rather than being discovered when it cannot be changed.
    """
    stage = front.get("stage")
    current = cfg.get("stage")
    if stage is not None and stage not in STAGES:
        rep.error(rel, f"stage `{stage}` not one of {list(STAGES)}")
        return
    if current is None or stage is None:
        return
    if current not in STAGES:
        return
    if stage != current and front.get("status") != PARKED:
        order = list(STAGES)
        where = "a later" if order.index(stage) > order.index(current) else "an earlier"
        rep.error(
            rel,
            f"is for {where} stage (`{stage}`) than the project's (`{current}`) and is not "
            "parked: park it with `hardens`, or move the project's stage",
        )


def check_work_item(doc: dict, path: Path, rel: str, slugs: set[str], rep: Report) -> list[str]:
    front = doc["front_matter"]
    if not front:
        rep.error(rel, "no front matter; work items need `kind` and `status`")
        return []

    kind = front.get("kind")
    if kind not in WORK_KINDS:
        rep.error(rel, f"kind `{kind}` not one of {sorted(WORK_KINDS)}")
    status = front.get("status")
    if status not in WORK_STATUSES and status != PARKED:
        rep.error(
            rel,
            f"status `{status}` not one of {WORK_STATUSES + [PARKED]} "
            "(closed items are deleted, not marked)",
        )

    if status == PARKED and not front.get("hardens"):
        rep.error(rel, "parked items need `hardens`: the event that makes the item due again")
    if status != PARKED and front.get("hardens"):
        rep.warn(rel, "`hardens` is only meaningful while parked")

    # A parked item is held to what its kind always needs and nothing more; the
    # stage-dependent sections are owed by the stage it will return to.
    rank = WORK_STATUSES.index(status) if status in WORK_STATUSES else -1
    titles = {h["title"].lower() for h in doc["headings"]}
    if kind == "task":
        for section in ("goal", "acceptance"):
            if section not in titles:
                rep.error(rel, f"task is missing `## {section.capitalize()}`")
        if rank >= WORK_STATUSES.index("planned") and "plan" not in titles:
            rep.error(rel, f"status `{status}` requires a reviewable `## Plan`")
        if rank >= WORK_STATUSES.index("review") and "report" not in titles:
            rep.error(rel, f"status `{status}` requires `## Report`")
        # An approval is a decision with one option, and at `foundation` the
        # cost of the wrong one is paid by everything built afterwards. Only
        # this stage is gated: elsewhere the judgement of whether a plan needs
        # arguing is the author's, and a rule that fires on every task would be
        # ceremony the reviewer learns to skim.
        if (
            front.get("stage") == "foundation"
            and rank >= WORK_STATUSES.index("planned")
            and "cost of yes" not in titles
        ):
            rep.error(
                rel,
                "a foundation-stage plan requires `## Cost of yes`: what becomes hard to "
                "undo, what was rejected, what would falsify it",
            )
    if kind == "decision":
        # The question is what makes it an item at all. The analysis is what
        # planning it produces, so it is owed from `planned` on and not before.
        if "question" not in titles:
            rep.error(rel, "decision item is missing `## Question`")
        if rank >= WORK_STATUSES.index("planned"):
            for section in ("options", "recommendation"):
                if section not in titles:
                    rep.error(rel, f"status `{status}` requires `## {section.capitalize()}`")

    refs = as_list(front.get("needs")) + as_list(front.get("parent"))
    for ref in refs:
        if ref not in slugs:
            rep.error(rel, f"references work item `{ref}`, which does not exist")
    return refs


def check_reference_direction(root: Path, work_dir: str, slugs: set[str], rep: Report) -> None:
    """A work item is deleted when it closes, so nothing outside work/ may cite one."""
    pattern = re.compile(rf"\b{re.escape(work_dir)}/([A-Za-z0-9._-]+)")
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in (".md", ".rs", ".py", ".toml", ".json"):
            continue
        rel = path.relative_to(root).as_posix()
        if rel.startswith((f"{work_dir}/", "target/", "mcp/markdown-outline/", ".git/")):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for match in pattern.finditer(text):
            slug = match.group(1).removesuffix(".md")
            if slug in slugs:
                line = text.count("\n", 0, match.start()) + 1
                rep.error(f"{rel}:{line}", f"cites `{work_dir}/{slug}`, which is deleted when the item closes")


def corpus_budget(docs_root: Path, work_root: Path) -> str:
    """Rough read cost of the whole corpus, in files and ~tokens (4 bytes each)."""
    files = 0
    size = 0
    for root in (docs_root, work_root):
        if not root.is_dir():
            continue
        for path in root.rglob("*.md"):
            files += 1
            size += path.stat().st_size
    return f"corpus {files} file(s), ~{size // 4000}k tokens"


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    cfg = dict(DEFAULTS)
    cfg_path = root / ".docs-check.json"
    if cfg_path.exists():
        cfg.update(json.loads(cfg_path.read_text(encoding="utf-8")))

    rep = Report()
    docs_root = root / cfg["docs_dir"]
    work_root = root / cfg["work_dir"]

    work_files = sorted(work_root.glob("*.md")) if work_root.is_dir() else []
    slugs = {p.stem for p in work_files if p.name != "STATUS.md"}

    if docs_root.is_dir():
        owners: dict[str, str] = {}
        for path in sorted(docs_root.rglob("*.md")):
            rel = path.relative_to(root).as_posix()
            doc = parse_document(path)
            # `CLAUDE.md`/`AGENTS.md` are instructions to the harness, not
            # design documents: they own no topic, sit in no area, and their
            # examples cite headings that are meant to be fictional.
            if path.name in ("README.md", "STATUS.md", "CLAUDE.md", "AGENTS.md"):
                continue
            if path.parent.name == "decisions":
                check_decision(path, doc["front_matter"], rel, rep)
            else:
                check_design_doc(doc, path, rel, cfg, owners, rep)
            if doc["front_matter"].get("status") != "generated":
                check_outline_shape(doc, rel, rep)
            check_citations(path, rel, docs_root, root, rep)

    for path in work_files:
        if path.name == "STATUS.md":
            continue
        rel = path.relative_to(root).as_posix()
        doc = parse_document(path)
        check_work_item(doc, path, rel, slugs, rep)
        check_stage(doc["front_matter"], rel, cfg, rep)
        check_outline_shape(doc, rel, rep)
        check_citations(path, rel, docs_root, root, rep)

    if slugs:
        check_reference_direction(root, cfg["work_dir"], slugs, rep)

    if cfg.get("stage") is not None and cfg["stage"] not in STAGES:
        rep.error(".docs-check.json", f"stage `{cfg['stage']}` not one of {list(STAGES)}")

    for line in rep.warnings:
        print(f"warn  {line}")
    for line in rep.errors:
        print(f"ERROR {line}")
    counted = f"{len(rep.errors)} error(s), {len(rep.warnings)} warning(s)"
    # The corpus is re-read by agents constantly, so its size is a running cost,
    # not a one-off. Report it every run; growth should be a decision.
    budget = corpus_budget(docs_root, work_root)
    # The stage is printed on every run rather than only when something is
    # wrong with it: what is cheap to change right now is the first thing a
    # session needs to know and the last thing anybody remembers to look up.
    where = f"stage {cfg['stage']}; " if cfg.get("stage") else ""
    print(f"docs-check: {counted}; {where}{len(slugs)} work item(s); {budget}")
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
