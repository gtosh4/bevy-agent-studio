#!/usr/bin/env python3
"""The pages the corpus cannot be: views derived from front matter.

Rendering Markdown to HTML is a commodity and is not why this site exists. What
a Markdown file cannot show is its own place in the corpus -- which decisions
share an area with this one, where the project sits on the stage ladder, what is
actually open. Those are computed from front matter at build time and are the
half of the site that is worth the code.

What is deliberately absent is a reference graph. It was measured before it was
built: across the 33 documents in this corpus there are two edges between
documents. A force-directed picture of two edges is a picture of nothing, and
the measurement is cheap to repeat when the corpus grows.

Tag pages are generated rather than filtered in the browser, so every view this
site offers is reachable with scripting turned off and survives being opened
from a file:// URL.
"""

from __future__ import annotations

import collections
import html
from pathlib import Path

# Order is the ladder's, not the alphabet's: the reader is being shown a
# progression, and a progression sorted by name is a list.
STAGES = ["foundation", "prototype", "slice", "production", "live"]
STATUS_ORDER = ["active", "review", "approved", "planned", "proposed", "parked"]


def esc(value) -> str:
    return html.escape(str(value), quote=True)


class Doc:
    """One corpus file, with the fields the views sort and group by."""

    def __init__(self, path: Path, rel: str, front: dict, body_start: int) -> None:
        self.path = path
        self.rel = rel
        self.front = front
        self.body_start = body_start
        self.url = rel[:-3] + ".html" if rel.endswith(".md") else rel
        self.tags = [str(t) for t in (front.get("tags") or [])]
        self.kind = str(front.get("kind") or "")
        self.status = str(front.get("status") or "")
        self.stage = str(front.get("stage") or "")
        self.track = str(front.get("track") or "")
        self.date = str(front.get("date") or "")
        self.title = str(front.get("title") or "")
        self.owns = [str(t) for t in (front.get("owns") or [])]
        self.area = str(front.get("area") or "")
        self.heading = ""
        self.headings: list[dict] = []

    @property
    def name(self) -> str:
        return self.title or self.heading or Path(self.rel).stem

    @property
    def section(self) -> str:
        head = self.rel.split("/")[0]
        if self.rel.startswith("docs/decisions"):
            return "decisions"
        return head


def chips(tags: list[str], depth: int) -> str:
    up = "../" * depth
    return "".join(
        f'<a class="chip" href="{up}tags/{esc(t)}.html">{esc(t)}</a>' for t in sorted(tags)
    )


def badges(doc: Doc) -> str:
    out = []
    for field, value in (("status", doc.status), ("stage", doc.stage), ("track", doc.track)):
        if value:
            out.append(f'<span class="badge badge-{esc(value)}">{esc(field)}: {esc(value)}</span>')
    if doc.date:
        out.append(f'<span class="badge badge-date">{esc(doc.date)}</span>')
    return f'<p class="badges">{"".join(out)}</p>' if out else ""


def related(doc: Doc, corpus: list[Doc], depth: int, limit: int = 6) -> str:
    """Decisions sharing an area with this one, most overlap first.

    This is the closest thing the corpus has to a downstream-implications view
    and it is honest about being an approximation: shared tags mean two
    decisions are about the same part of the system, which is a reason to read
    the other one before changing this one. It is not a dependency edge and is
    not presented as one.
    """
    if not doc.tags:
        return ""
    mine = set(doc.tags)
    scored = []
    for other in corpus:
        if other.rel == doc.rel or other.kind != "decision":
            continue
        shared = mine & set(other.tags)
        if shared:
            scored.append((len(shared), other.date, other, sorted(shared)))
    if not scored:
        return ""
    # Most overlap first, then most recent: a decision sharing two areas is a
    # better reason to stop and read than one sharing the busiest single tag.
    scored.sort(key=lambda row: (-row[0], [-ord(c) for c in row[1]]))
    up = "../" * depth
    rows = "".join(
        f'<li><a href="{up}{esc(o.url)}">{esc(o.name)}</a>'
        f'<span class="shared">{esc(", ".join(sh))}</span></li>'
        for _, _, o, sh in scored[:limit]
    )
    return (
        '<aside class="related"><h2>Decided nearby</h2>'
        "<p>Shares an area with this one. Not a dependency: a reason to read before changing.</p>"
        f"<ul>{rows}</ul></aside>"
    )


def stage_ladder(current: str) -> str:
    """Five boxes and a marker. Text would say the same thing in more words and
    would not show how much of the ladder is still ahead."""
    if not current:
        return ""
    w, h, gap = 168, 54, 10
    cells = []
    for n, name in enumerate(STAGES):
        x = n * (w + gap)
        state = "now" if name == current else ("past" if STAGES.index(current) > n else "ahead")
        cells.append(
            f'<g class="stage stage-{state}">'
            f'<rect x="{x}" y="14" width="{w}" height="{h}" rx="6"></rect>'
            f'<text x="{x + w / 2}" y="{14 + h / 2 + 5}" text-anchor="middle">{esc(name)}</text>'
            "</g>"
        )
    total = len(STAGES) * (w + gap) - gap
    return (
        f'<figure class="diagram ladder"><svg viewBox="0 0 {total} {h + 28}" '
        f'role="img" aria-label="Project stage: {esc(current)}">{"".join(cells)}</svg>'
        f"<figcaption>Reversibility falls to the right. The project is at "
        f"<strong>{esc(current)}</strong>.</figcaption></figure>"
    )


def tag_cloud(corpus: list[Doc], depth: int = 0) -> str:
    counts = collections.Counter(t for d in corpus if d.kind == "decision" for t in d.tags)
    if not counts:
        return ""
    top = max(counts.values())
    up = "../" * depth
    out = []
    for tag, n in sorted(counts.items()):
        weight = 0.85 + 0.55 * (n / top)
        out.append(
            f'<a class="chip" style="font-size:{weight:.2f}rem" '
            f'href="{up}tags/{esc(tag)}.html">{esc(tag)}<span class="count">{n}</span></a>'
        )
    return f'<div class="cloud">{"".join(out)}</div>'


def decision_list(decisions: list[Doc], depth: int = 0) -> str:
    """Newest first, grouped by the day they were taken. The grouping is the
    point: a run of decisions on one date is a day somebody designed, and that
    is visible in a way a flat list hides."""
    by_date: dict[str, list[Doc]] = collections.defaultdict(list)
    for d in decisions:
        by_date[d.date or "undated"].append(d)
    up = "../" * depth
    out = []
    for date in sorted(by_date, reverse=True):
        items = "".join(
            f'<li><a href="{up}{esc(d.url)}">{esc(d.name)}</a>'
            + (f'<span class="badge badge-superseded">superseded</span>'
               if d.status == "superseded" else "")
            + f'<span class="tags">{chips(d.tags, depth)}</span></li>'
            for d in sorted(by_date[date], key=lambda d: d.name)
        )
        out.append(f'<section class="day"><h3>{esc(date)}</h3><ul class="cards">{items}</ul></section>')
    return "".join(out)


def work_board(items: list[Doc], depth: int = 0) -> str:
    """Grouped by status in lifecycle order, because the question the board
    answers is what is in flight, and alphabetical order answers nothing."""
    live = [d for d in items if d.kind in {"task", "epic", "decision"}]
    if not live:
        return "<p>No open work.</p>"
    by_status: dict[str, list[Doc]] = collections.defaultdict(list)
    for d in live:
        by_status[d.status or "proposed"].append(d)
    up = "../" * depth
    cols = []
    for status in STATUS_ORDER:
        group = by_status.get(status)
        if not group:
            continue
        rows = "".join(
            f'<li><a href="{up}{esc(d.url)}">{esc(d.name)}</a>'
            + (f'<span class="badge badge-{esc(d.stage)}">{esc(d.stage)}</span>' if d.stage else "")
            + (f'<span class="badge badge-track">{esc(d.track)}</span>' if d.track else "")
            + "</li>"
            for d in group
        )
        cols.append(
            f'<section class="cell"><h4>{esc(status)}<span class="count">{len(group)}</span></h4>'
            f"<ul>{rows}</ul></section>"
        )
    return f'<div class="grid grid-cards">{"".join(cols)}</div>'


def design_board(docs: list[Doc], depth: int = 0) -> str:
    """Design documents grouped by area, each showing what it owns.

    `owns` is already the corpus's only routing table -- the skill forbids a
    prose list of which doc covers what, because a second copy drifts. This is
    that table rendered rather than written, so it cannot drift: a reader asking
    "what is this project" gets the answer the corpus already maintains.
    """
    if not docs:
        return "<p>No design documents yet.</p>"
    by_area: dict[str, list[Doc]] = collections.defaultdict(list)
    for d in docs:
        by_area[d.area or "overview"].append(d)
    up = "../" * depth
    out = []
    for area in sorted(by_area):
        rows = []
        for d in sorted(by_area[area], key=lambda d: d.name):
            owns = "".join(f'<span class="own">{esc(t)}</span>' for t in sorted(d.owns))
            draft = (
                f'<span class="badge badge-{esc(d.status)}">{esc(d.status)}</span>'
                if d.status and d.status != "living" else ""
            )
            rows.append(
                f'<li><a href="{up}{esc(d.url)}">{esc(d.name)}</a>{draft}'
                f'<span class="owns">{owns}</span></li>'
            )
        out.append(
            f'<section class="cell"><h4>{esc(area)}<span class="count">{len(by_area[area])}</span></h4>'
            f'<ul>{"".join(rows)}</ul></section>'
        )
    return f'<div class="grid grid-cards">{"".join(out)}</div>'


def budget_table(root: Path) -> str:
    """Actual against ceiling. A table rather than a chart on purpose: with
    seven rows a bar adds decoration and loses the exact number, which is the
    only part anyone acts on."""
    import sys

    sys.path.insert(0, str(root / "scripts"))
    try:
        from budget import load, measure  # type: ignore

        budgets, settings = load(root)
        actual = measure(root, settings)
    except Exception:
        # A project without budgets.toml gets a site without this panel, not a
        # failed build: the ceilings are the toolkit's convention, not its law.
        return ""
    rows = []
    for name, spec in sorted(budgets.items()):
        limit = spec.get("limit")
        got = actual.get(name)
        if limit is None or got is None:
            continue
        state = "over" if got > limit else ("full" if got == limit else "ok")
        rows.append(
            f'<tr class="budget-{state}"><td>{esc(name)}</td><td class="num">{got}</td>'
            f'<td class="num">{limit}</td><td>{esc(spec.get("why", ""))}</td></tr>'
        )
    if not rows:
        return ""
    return (
        "<table><thead><tr><th>Budget</th><th class='num'>Actual</th>"
        "<th class='num'>Ceiling</th><th>Why that number</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )
