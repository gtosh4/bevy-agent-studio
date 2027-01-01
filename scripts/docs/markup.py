#!/usr/bin/env python3
"""The Markdown subset the site renders, and the constructs it refuses.

A generator that renders what it recognises and silently drops the rest produces
a page missing a paragraph, and the reader cannot tell. So the rule here is the
opposite: anything this module cannot render raises, naming file and line, and
the site build fails. The corpus is small and ours; a renderer that refuses is
cheaper than a corpus nobody can trust.

The subset is the corpus's own census rather than CommonMark: ATX headings,
paragraphs, nested bullet and ordered lists, tables, blockquotes, fenced code,
thematic breaks, and inline code, emphasis, links and autolinks. Added to it are
the container blocks a decision note wants and Markdown has no spelling for --
callouts, folded detail, side-by-side columns and cards -- because a tradeoff is
read faster as two columns than as two paragraphs, and that is the whole reason
this site exists.

Raw HTML does not pass through. A corpus an agent edits is a corpus where one
unbalanced `<div>` silently eats the rest of a page, and the gate that would
catch it does not exist. The single exception is an `svg` fence: self-contained,
scriptless, readable with no network, and the way a hand-drawn diagram gets in.
"""

from __future__ import annotations

import html
import re

# Callouts are the chat renderer's set on purpose: an agent writing a decision
# note already knows these names, so the vocabulary needs no teaching.
CALLOUTS = {"note", "tip", "important", "warning", "caution", "insight"}
# Grids hold one child kind. `columns` is for a comparison the reader should see
# at once; `cards` wraps, for a set of findings with no pairing between them.
GRIDS = {"columns": "column", "cards": "card"}
CHILDREN = set(GRIDS.values())
CONTAINERS = CALLOUTS | set(GRIDS) | CHILDREN | {"details"}

ATX = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^(```+|~~~+)\s*(\S*)\s*$")
COLON = re.compile(r"^(:{3,})\s*([A-Za-z]+)?\s*(.*?)\s*$")
BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
ORDERED = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
QUOTE = re.compile(r"^>\s?(.*)$")
RULE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})\s*$")
TABLE_SEP = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-*:?\s*\|?\s*$")

CODE = re.compile(r"`([^`]+)`")
IMG = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+&quot;([^&]*)&quot;)?\)")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+&quot;([^&]*)&quot;)?\)")
AUTOLINK = re.compile(r"&lt;(https?://[^\s&<>]+)&gt;")
BOLD = re.compile(r"\*\*([^*]+)\*\*")
EM_STAR = re.compile(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])")
EM_UNDER = re.compile(r"(?<![\w_`])_([^_\n]+)_(?![\w_])")
STRIKE = re.compile(r"~~([^~]+)~~")
SENTINEL = "\x00"
VIDEO = {"mp4", "webm", "ogv"}


class MarkupError(Exception):
    """A construct the renderer will not guess at, located for the author."""

    def __init__(self, rel: str, line: int, msg: str) -> None:
        super().__init__(f"{rel}:{line}: {msg}")
        self.rel = rel
        self.line = line


def slug(title: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return out or "section"


class Renderer:
    """One document. `resolve(href, lineno) -> str` maps a corpus-local link to
    a site URL and raises if the target does not exist, so a dead cross-reference
    fails the build instead of reaching a reader as a 404."""

    def __init__(self, text: str, rel: str, resolve=None) -> None:
        self.lines = text.split("\n")
        self.rel = rel
        self.resolve = resolve or (lambda href, line: href)
        self.headings: list[tuple[int, str, str]] = []
        self._seen: set[str] = set()

    # -- entry -------------------------------------------------------------

    def run(self, start: int = 0, end: int | None = None) -> str:
        """Render lines `start` to `end`, keeping the whole text for line numbers.

        A view that gathers one section out of many documents renders a slice
        rather than a file, and an error in it still has to name the line the
        author would edit -- so the slice is a range over the full text, never a
        substring parsed on its own.
        """
        return self._blocks(start, len(self.lines) if end is None else end, "")

    def anchor(self, title: str) -> str:
        base = slug(title)
        name, n = base, 2
        while name in self._seen:
            name, n = f"{base}-{n}", n + 1
        self._seen.add(name)
        return name

    # -- block level -------------------------------------------------------

    def _blocks(self, i: int, end: int, strip: str) -> str:
        out: list[str] = []
        while i < end:
            raw = self.lines[i]
            line = raw[len(strip):] if strip and raw.startswith(strip) else raw
            if not line.strip():
                i += 1
                continue
            for handler in (
                self._fence, self._container, self._heading,
                self._rule, self._table, self._quote, self._list,
            ):
                taken = handler(i, end, strip, line, out)
                if taken is not None:
                    i = taken
                    break
            else:
                i = self._paragraph(i, end, strip, out)
        return "".join(out)

    def _fence(self, i, end, strip, line, out):
        m = FENCE.match(line)
        if not m:
            return None
        close, lang, body = m.group(1), m.group(2).lower(), []
        j = i + 1
        while j < end:
            cur = self.lines[j]
            cur = cur[len(strip):] if strip and cur.startswith(strip) else cur
            if cur.strip().startswith(close) and not cur.strip()[len(close):].strip():
                break
            body.append(cur)
            j += 1
        if j >= end:
            raise MarkupError(self.rel, i + 1, f"unclosed {close} fence")
        text = "\n".join(body)
        if lang == "svg":
            if "<svg" not in text:
                raise MarkupError(self.rel, i + 1, "svg fence holds no <svg> element")
            out.append(f'<figure class="diagram">{text}</figure>')
        elif lang == "mermaid":
            # Rendered by the reader's browser when the script is reachable and
            # shown as its own source when it is not. Neither state is a lie.
            out.append(f'<pre class="mermaid">{html.escape(text)}</pre>')
        else:
            cls = f' class="language-{lang}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(text)}</code></pre>")
        return j + 1

    def _container(self, i, end, strip, line, out):
        m = COLON.match(line)
        if not m:
            return None
        colons, kind, title = m.group(1), (m.group(2) or "").lower(), m.group(3)
        if not kind:
            raise MarkupError(self.rel, i + 1, "container fence with no kind")
        if kind not in CONTAINERS:
            known = ", ".join(sorted(CONTAINERS))
            raise MarkupError(self.rel, i + 1, f"unknown container ':::{kind}'; known: {known}")
        j, depth = i + 1, 1
        while j < end:
            cur = self.lines[j]
            cur = cur[len(strip):] if strip and cur.startswith(strip) else cur
            inner = COLON.match(cur)
            if inner and len(inner.group(1)) == len(colons):
                depth += -1 if not inner.group(2) else 1
                if depth == 0:
                    break
            j += 1
        if j >= end:
            raise MarkupError(self.rel, i + 1, f"unclosed :::{kind} container")
        inner_html = self._blocks(i + 1, j, strip)
        out.append(self._wrap(kind, title, inner_html, i + 1))
        return j + 1

    def _wrap(self, kind: str, title: str, inner: str, lineno: int) -> str:
        if kind in CALLOUTS:
            head = f'<p class="callout-title">{self.inline(title, lineno)}</p>' if title else ""
            return f'<aside class="callout callout-{kind}">{head}{inner}</aside>'
        if kind == "details":
            label = self.inline(title or "Details", lineno)
            return f"<details><summary>{label}</summary>{inner}</details>"
        if kind in GRIDS:
            return f'<div class="grid grid-{kind}">{inner}</div>'
        head = f"<h4>{self.inline(title, lineno)}</h4>" if title else ""
        return f'<section class="cell">{head}{inner}</section>'

    def _heading(self, i, end, strip, line, out):
        m = ATX.match(line)
        if not m:
            return None
        level, title = len(m.group(1)), m.group(2)
        name = self.anchor(title)
        self.headings.append((level, name, title))
        body = self.inline(title, i + 1)
        out.append(
            f'<h{level} id="{name}">{body}'
            f'<a class="anchor" href="#{name}" aria-label="Link to this section">#</a>'
            f"</h{level}>"
        )
        return i + 1

    def _rule(self, i, end, strip, line, out):
        if not RULE.match(line):
            return None
        out.append("<hr>")
        return i + 1

    def _table(self, i, end, strip, line, out):
        if "|" not in line or i + 1 >= end:
            return None
        nxt = self.lines[i + 1]
        nxt = nxt[len(strip):] if strip and nxt.startswith(strip) else nxt
        if not TABLE_SEP.match(nxt):
            return None
        header = _cells(line)
        align = [_align(c) for c in _cells(nxt)]
        rows, j = [], i + 2
        while j < end:
            cur = self.lines[j]
            cur = cur[len(strip):] if strip and cur.startswith(strip) else cur
            if not cur.strip() or "|" not in cur:
                break
            rows.append(_cells(cur))
            j += 1
        def cell(tag, text, n):
            style = f' style="text-align:{align[n]}"' if n < len(align) and align[n] else ""
            return f"<{tag}{style}>{self.inline(text, i + 1)}</{tag}>"
        head = "".join(cell("th", c, n) for n, c in enumerate(header))
        body = "".join(
            "<tr>" + "".join(cell("td", c, n) for n, c in enumerate(r)) + "</tr>" for r in rows
        )
        out.append(f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
        return j

    @staticmethod
    def _opens_block(line: str) -> bool:
        """Whether a line under a list marker starts something of its own."""
        if BULLET.match(line) or ORDERED.match(line):
            return True
        bare = line.lstrip()
        return bare.startswith(("```", "~~~", ">", "#", "|", ":::"))

    def _quote(self, i, end, strip, line, out):
        if not QUOTE.match(line):
            return None
        j = i
        body: list[str] = []
        while j < end:
            cur = self.lines[j]
            cur = cur[len(strip):] if strip and cur.startswith(strip) else cur
            m = QUOTE.match(cur)
            if not m:
                break
            body.append(m.group(1))
            j += 1
        sub = Renderer("\n".join(body), self.rel, self.resolve)
        sub._seen = self._seen
        out.append(f"<blockquote>{sub.run()}</blockquote>")
        self.headings.extend(sub.headings)
        return j

    def _list(self, i, end, strip, line, out):
        if not (BULLET.match(line) or ORDERED.match(line)):
            return None
        items, j, base = [], i, None
        while j < end:
            cur = self.lines[j]
            cur = cur[len(strip):] if strip and cur.startswith(strip) else cur
            m = BULLET.match(cur) or ORDERED.match(cur)
            if m:
                indent = len(m.group(1).expandtabs(4))
                if base is None:
                    base = indent
                    ordered = bool(ORDERED.match(cur))
                if indent < base:
                    break
                if indent == base:
                    items.append([m.group(2)])
                else:
                    items[-1].append(cur[base:])
            elif not cur.strip():
                nxt = self.lines[j + 1] if j + 1 < end else ""
                nxt = nxt[len(strip):] if strip and nxt.startswith(strip) else nxt
                mm = BULLET.match(nxt) or ORDERED.match(nxt)
                if not (mm and len(mm.group(1).expandtabs(4)) > base):
                    break
                items[-1].append("")
            elif items and cur.startswith(" "):
                items[-1].append(cur[base:])
            else:
                break
            j += 1
        tag = "ol" if ordered else "ul"
        parts = []
        for item in items:
            first, rest = item[0], [r for r in item[1:]]
            # Lazy continuation: lines sitting directly under the marker with no
            # blank line between them are the rest of the same sentence, not a
            # second paragraph. Rendering them as a block splits a bullet mid
            # clause, which is how every multi-line item in this corpus is
            # written, so the run is folded back into the item's own text.
            lead = []
            while rest and rest[0].strip() and not self._opens_block(rest[0]):
                lead.append(rest.pop(0).strip())
            if lead:
                first = " ".join([first.rstrip(), *lead])
            inner = ""
            if any(r.strip() for r in rest):
                # The item's own content is indented under its marker, and a
                # fence or table only reads as one at the start of a line, so
                # the block is dedented before it is rendered on its own. The
                # dedent is common to the whole item, which keeps a nested
                # list's relative indentation intact.
                pad = min(
                    (len(r) - len(r.lstrip()) for r in rest if r.strip()), default=0
                )
                rest = [r[pad:] if r.strip() else r for r in rest]
                sub = Renderer("\n".join(rest), self.rel, self.resolve)
                sub._seen = self._seen
                inner = sub.run()
                self.headings.extend(sub.headings)
            parts.append(f"<li>{self.inline(first, i + 1)}{inner}</li>")
        out.append(f"<{tag}>{''.join(parts)}</{tag}>")
        return j

    def _paragraph(self, i, end, strip, out):
        body, j = [], i
        while j < end:
            cur = self.lines[j]
            cur = cur[len(strip):] if strip and cur.startswith(strip) else cur
            if not cur.strip():
                break
            if j > i and (
                ATX.match(cur) or FENCE.match(cur) or COLON.match(cur)
                or RULE.match(cur) or QUOTE.match(cur)
                or BULLET.match(cur) or ORDERED.match(cur)
            ):
                break
            body.append(cur.strip())
            j += 1
        out.append(f"<p>{self.inline(' '.join(body), i + 1)}</p>")
        return j

    # -- inline ------------------------------------------------------------

    def inline(self, text: str, lineno: int) -> str:
        out = html.escape(text, quote=True)
        spans: list[str] = []

        def keep(m):
            spans.append(f"<code>{m.group(1)}</code>")
            return f"{SENTINEL}{len(spans) - 1}{SENTINEL}"

        out = CODE.sub(keep, out)

        def img(m):
            src = self.resolve(m.group(2), lineno)
            title = f' title="{m.group(3)}"' if m.group(3) else ""
            # `agent_view` captures frames and the determinism run produces
            # clips, so image syntax pointing at a video renders as one rather
            # than as a broken picture. Same spelling, right element.
            if src.rsplit(".", 1)[-1].lower() in VIDEO:
                return f'<video src="{src}" controls preload="metadata"{title}></video>'
            return f'<img src="{src}" alt="{m.group(1)}"{title} loading="lazy">'

        def link(m):
            href = self.resolve(m.group(2), lineno)
            title = f' title="{m.group(3)}"' if m.group(3) else ""
            ext = ' target="_blank" rel="noreferrer"' if href.startswith("http") else ""
            return f'<a href="{href}"{title}{ext}>{m.group(1)}</a>'

        out = IMG.sub(img, out)
        out = LINK.sub(link, out)
        out = AUTOLINK.sub(r'<a href="\1" target="_blank" rel="noreferrer">\1</a>', out)
        out = BOLD.sub(r"<strong>\1</strong>", out)
        out = STRIKE.sub(r"<del>\1</del>", out)
        out = EM_STAR.sub(r"<em>\1</em>", out)
        out = EM_UNDER.sub(r"<em>\1</em>", out)
        for n, span in enumerate(spans):
            out = out.replace(f"{SENTINEL}{n}{SENTINEL}", span)
        return out


def _cells(line: str) -> list[str]:
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [c.strip() for c in row.split("|")]


def _align(spec: str) -> str:
    spec = spec.strip()
    if spec.startswith(":") and spec.endswith(":"):
        return "center"
    if spec.endswith(":"):
        return "right"
    return ""


def render(text: str, rel: str, resolve=None) -> tuple[str, list[tuple[int, str, str]]]:
    r = Renderer(text, rel, resolve)
    return r.run(), r.headings
