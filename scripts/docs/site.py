#!/usr/bin/env python3
"""Generate the human-facing site from the corpus agents maintain.

    scripts/docs/site.py [repo-root] [--out site] [--check] [--serve PORT]

Markdown stays the source and is not up for negotiation: it is what `just
docs-check` validates, what `md_grep` searches, what an agent edits without a
toolchain, and what a diff shows a reviewer line by line. A corpus authored in
HTML would lose all four to gain styling.

What Markdown is bad at is being *read* by a person weighing a decision. It
needs a viewer, it cannot show a diagram, and it cannot tell you which other
decisions touch the same part of the system. So this generates the reading
surface rather than replacing the authoring one, and adds to the dialect the
blocks a tradeoff actually needs -- diagrams, columns, callouts, captures.

`--check` renders everything and writes nothing. That is the gate: a document
whose Markdown this renderer cannot handle, or which links to a file that is not
there, fails the build with a file and a line rather than reaching a reader as a
blank section. The generated directory is not committed, for the same reason no
other build output here is.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcp" / "markdown-outline"))

from markup import MarkupError, Renderer  # noqa: E402
from server import parse_document  # noqa: E402
from views import (  # noqa: E402
    Doc, badges, budget_table, chips, decision_list, design_board, esc, related,
    stage_ladder, tag_cloud, work_board,
)

# Everything under these roots, plus the README, is a page. Skills and agent
# definitions are deliberately not: they are prompts, read by the model that
# loads them, and a styled copy would be a second place they appear to live.
ROOTS = ["docs", "work", "research"]

# Nav order, and the lead each index page carries. Design comes first because a
# reader who has not seen the project before needs what it is before what was
# decided about it.
SECTIONS = {
    "design": ("Design", "What the project is, and what is still open about it."),
    "decisions": ("Decisions", "What was decided, when, and what it cost."),
    "work": ("Work", "The backlog, in lifecycle order."),
    "research": ("Research", "Evidence gathered before building."),
}

# Design docs may gather their risks under this heading. The site collects every
# one into a single page, because "what is still undecided" is the question a
# person browsing a young project actually has, and the alternative -- a
# hand-written open-questions.md -- is a second copy that goes stale silently.
QUESTIONS = "open questions"


def collect(root: Path, cfg: dict) -> list[Doc]:
    docs: list[Doc] = []
    for sub in ROOTS:
        base = root / sub
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.md")):
            rel = str(path.relative_to(root))
            parsed = parse_document(path)
            front = parsed.get("front_matter") or {}
            heads = parsed.get("headings") or []
            start = (heads[0]["line"] - 1) if heads else 0
            doc = Doc(path, rel, front, start)
            doc.heading = heads[0]["title"] if heads else ""
            doc.headings = heads
            docs.append(doc)
    readme = root / "README.md"
    if readme.is_file():
        doc = Doc(readme, "README.md", {}, 0)
        doc.heading = cfg.get("title", root.name)
        docs.append(doc)
    return docs


def linker(doc: Doc, known: dict[str, Doc], depth: int | None = None):
    """Resolve one document's hrefs, failing on a corpus link that is dead.

    `depth` overrides the document's own: a gathered view renders sections from
    several documents onto one page, and a link out of that section is relative
    to the page it lands on, not the file it came from.
    """
    depth = doc.rel.count("/") if depth is None else depth
    up = "../" * depth

    def resolve(href: str, lineno: int) -> str:
        if href.startswith(("http://", "https://", "#", "mailto:")):
            return href
        target, _, frag = href.partition("#")
        if not target:
            return href
        here = (Path(doc.rel).parent / target).as_posix()
        candidate = here.replace("../", "") if here.startswith("../") else here
        for key in (candidate, target, f"docs/{target}"):
            key = Path(key).as_posix()
            if key in known:
                return up + known[key].url + (f"#{frag}" if frag else "")
        if target.endswith(".md"):
            raise MarkupError(doc.rel, lineno, f"link to missing document `{target}`")
        return up + target + (f"#{frag}" if frag else "")

    return resolve


def page(doc: Doc, body: str, toc: str, cfg: dict, extra: str = "") -> str:
    depth = doc.rel.count("/")
    up = "../" * depth
    nav = "".join(
        f'<a href="{up}{slug}.html">{esc(label)}</a>' for slug, (label, _) in SECTIONS.items()
    )
    # Every page that has a source offers it, because the Markdown is the thing
    # to edit and a reader who wants to fix a sentence should not have to guess
    # where it lives. Derived pages have no source and say nothing.
    source = (
        f'<a class="source" href="{up}{esc(doc.rel)}">{esc(doc.rel)}</a>'
        if doc.path.is_file() else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(doc.name)} - {esc(cfg.get("title", ""))}</title>
<link rel="stylesheet" href="{up}style.css">
</head><body>
<header class="top"><a class="home" href="{up}index.html">{esc(cfg.get("title", ""))}</a>
<nav>{nav}</nav></header>
<div class="shell">
<main><article>{badges(doc)}{body}</article>{extra}</main>
<nav class="toc">{toc}{source}</nav>
</div>
<script type="module">
// Progressive enhancement only: diagrams authored as `mermaid` fences become
// pictures when this resolves and stay readable as their own source when it
// does not. Nothing else on the page needs script to work.
//
// `run()` rather than `startOnLoad`: a module script is deferred and this one
// then awaits a network import, so DOMContentLoaded has usually already fired
// by the time mermaid would subscribe to it, and every diagram stays source.
if (document.querySelector("pre.mermaid")) {{
  try {{
    const m = await import("https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs");
    const dark = matchMedia("(prefers-color-scheme: dark)").matches;
    m.default.initialize({{ startOnLoad: false, theme: dark ? "dark" : "neutral" }});
    await m.default.run({{ querySelector: "pre.mermaid" }});
  }} catch (e) {{ /* offline: the source stays on the page */ }}
}}
</script>
</body></html>
"""


def toc_of(headings: list[tuple[int, str, str]]) -> str:
    inner = [h for h in headings if 2 <= h[0] <= 3]
    if len(inner) < 2:
        return ""
    rows = "".join(
        f'<li class="lvl{lvl}"><a href="#{name}">{esc(title)}</a></li>' for lvl, name, title in inner
    )
    return f"<h2>On this page</h2><ul>{rows}</ul>"


def render_doc(doc: Doc, known: dict[str, Doc], corpus: list[Doc], cfg: dict) -> str:
    text = doc.path.read_text(encoding="utf-8")
    r = Renderer(text, doc.rel, linker(doc, known))
    body = r.run(doc.body_start)
    depth = doc.rel.count("/")
    extra = related(doc, corpus, depth) if doc.kind == "decision" else ""
    if doc.tags:
        body = f'<p class="tags">{chips(doc.tags, depth)}</p>' + body
    if not (r.headings and r.headings[0][0] == 1):
        body = f"<h1>{esc(doc.name)}</h1>" + body
    return page(doc, body, toc_of(r.headings), cfg, extra)


def section_of(doc: Doc, title: str) -> tuple[int, int] | None:
    """The line range of a top-level section, by title, case-insensitively."""
    for head in doc.headings:
        if head.get("level") == 2 and str(head.get("title", "")).strip().lower() == title:
            return head["line"], head["end"]
    return None


def gathered(docs: list[Doc], title: str, known: dict[str, Doc], depth: int = 0) -> str:
    """One section, rendered out of every document that has it, under its source.

    The source link is not decoration: a gathered view is read and then acted
    on, and the action is always editing the document the text came from.
    """
    out = []
    up = "../" * depth
    for doc in docs:
        span = section_of(doc, title)
        if not span:
            continue
        start, end = span
        text = doc.path.read_text(encoding="utf-8")
        body = Renderer(text, doc.rel, linker(doc, known, depth)).run(start, end)
        out.append(
            f'<section class="gathered"><h3><a href="{up}{esc(doc.url)}">{esc(doc.name)}</a></h3>'
            f"{body}</section>"
        )
    return "".join(out)


def index_page(name: str, title: str, lead: str, body: str, cfg: dict) -> str:
    doc = Doc(Path(name), f"{name}.md", {}, 0)
    doc.heading = title
    return page(doc, f"<h1>{esc(title)}</h1><p class='lead'>{esc(lead)}</p>{body}", "", cfg)


def build(root: Path, out: Path, check: bool) -> int:
    cfg = {}
    conf = root / ".docs-check.json"
    if conf.is_file():
        import json

        cfg = json.loads(conf.read_text())
    cfg.setdefault("title", root.name)
    corpus = collect(root, cfg)
    known = {d.rel: d for d in corpus}
    decisions = sorted(
        (d for d in corpus if d.kind == "decision" and d.rel.startswith("docs/")),
        key=lambda d: d.date,
        reverse=True,
    )
    work = [d for d in corpus if d.rel.startswith("work/") and d.kind]
    # The README is a design document: for a project whose design lives in
    # several files it is the entry to them, and for one whose design is a
    # README it is all of them. Leaving it out gives a toolkit an empty Design
    # page that reads as "not written yet" when it is in fact written.
    design = [
        d for d in corpus
        if d.rel == "README.md"
        or (d.rel.startswith("docs/") and not d.rel.startswith("docs/decisions/"))
    ]
    pages: dict[str, str] = {}
    for doc in corpus:
        pages[doc.url] = render_doc(doc, known, corpus, cfg)

    ladder = stage_ladder(str(cfg.get("stage") or ""))
    questions = gathered(design, QUESTIONS, known)
    # The index answers "where is this project" in the order a person asks it:
    # how far along, what it is, what is still open, what is in flight, what was
    # settled, what is at its limit. A young project has no decisions yet and
    # the first two sections carry the page; a mature one inverts that. Both
    # read as the same page because nothing here is conditional on there being
    # something to show.
    pages["index.html"] = index_page(
        "index", cfg["title"],
        "Design, decisions, backlog and evidence for this project, generated from the corpus.",
        ladder
        + f"<h2>The design</h2>{design_board(design)}"
        + (f'<h2>Still open</h2><p class="lead">Risks the design has not settled, '
           f'gathered from every document that lists them.</p>{questions}' if questions else "")
        + f"<h2>Open work</h2>{work_board(work)}"
        + (f"<h2>Recent decisions</h2>{decision_list(decisions[:8])}" if decisions else "")
        + (f"<h2>Areas decided</h2>{tag_cloud(corpus)}" if decisions else "")
        + f"<h2>Ceilings</h2>{budget_table(root)}",
        cfg,
    )
    pages["design.html"] = index_page(
        "design", *SECTIONS["design"],
        design_board(design)
        + (f'<h2 id="open-questions">Open questions</h2>{questions}' if questions else ""),
        cfg,
    )
    pages["decisions.html"] = index_page(
        "decisions", *SECTIONS["decisions"],
        tag_cloud(corpus) + decision_list(decisions), cfg,
    )
    pages["work.html"] = index_page(
        "work", *SECTIONS["work"], ladder + work_board(work), cfg
    )
    research = [d for d in corpus if d.rel.startswith("research/")]
    pages["research.html"] = index_page(
        "research", *SECTIONS["research"],
        "<ul class='cards'>"
        + "".join(f'<li><a href="{esc(d.url)}">{esc(d.name)}</a></li>'
                  for d in sorted(research, key=lambda d: d.name))
        + "</ul>",
        cfg,
    )
    tags = sorted({t for d in corpus if d.kind == "decision" for t in d.tags})
    for tag in tags:
        tagged = [d for d in decisions if tag in d.tags]
        doc = Doc(Path(tag), f"tags/{tag}.md", {}, 0)
        doc.heading = f"Tagged {tag}"
        pages[f"tags/{tag}.html"] = page(
            doc,
            f"<h1>Tagged <code>{esc(tag)}</code></h1>"
            f"<p class='lead'>{len(tagged)} decision(s) about this area.</p>"
            + decision_list(tagged, depth=1),
            "", cfg,
        )

    if check:
        print(f"site: ok, {len(pages)} page(s) render")
        return 0
    if out.exists():
        shutil.rmtree(out)
    for rel, text in pages.items():
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
    (out / "style.css").write_text(STYLE, encoding="utf-8")
    for doc in corpus:
        dest = out / doc.rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(doc.path, dest)
    for sub in ("assets", "docs/media"):
        src = root / sub
        if src.is_dir():
            shutil.copytree(src, out / sub, dirs_exist_ok=True)
    print(f"site: {len(pages)} page(s) -> {out}")
    return 0


STYLE = (Path(__file__).resolve().parent / "site.css").read_text(encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("--out", default="site")
    ap.add_argument("--check", action="store_true", help="render everything, write nothing")
    ap.add_argument("--serve", type=int, metavar="PORT", help="build, then serve --out")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    out = Path(args.out)
    out = out if out.is_absolute() else root / out
    try:
        code = build(root, out, args.check)
    except MarkupError as err:
        print(f"site: {err}", file=sys.stderr)
        return 1
    if code or not args.serve:
        return code
    import functools
    import http.server

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
    print(f"site: http://localhost:{args.serve}/")
    http.server.ThreadingHTTPServer(("127.0.0.1", args.serve), handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
