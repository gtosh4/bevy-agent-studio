#!/usr/bin/env python3
"""The renderer's contract: what it produces, and what it refuses.

Offline and hermetic. Every case builds its own corpus in a temporary directory
rather than asserting against this repository's documents, so a note rewritten
tomorrow does not fail a test about table alignment.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "docs"))

from markup import MarkupError, render  # noqa: E402


def html_of(text: str, rel: str = "docs/x.md", resolve=None) -> str:
    return render(text, rel, resolve)[0]


class Blocks(unittest.TestCase):
    def test_heading_gets_a_stable_anchor(self):
        out = html_of("## Why two sources\n")
        self.assertIn('id="why-two-sources"', out)
        self.assertIn('href="#why-two-sources"', out)

    def test_repeated_heading_text_gets_distinct_anchors(self):
        out = html_of("## Costs\n\ntext\n\n## Costs\n")
        self.assertIn('id="costs"', out)
        self.assertIn('id="costs-2"', out)

    def test_table_keeps_alignment_and_renders_inline_markup(self):
        out = html_of("| a | b |\n|---|---:|\n| `x` | **y** |\n")
        self.assertIn("<th>a</th>", out)
        self.assertIn('style="text-align:right"', out)
        self.assertIn("<code>x</code>", out)
        self.assertIn("<strong>y</strong>", out)

    def test_nested_list_nests(self):
        out = html_of("- one\n    - deeper\n- two\n")
        self.assertEqual(out.count("<ul>"), 2)
        self.assertEqual(out.count("<li>"), 3)

    def test_ordered_list_is_ordered(self):
        self.assertIn("<ol>", html_of("1. first\n2. second\n"))

    def test_code_fence_escapes_and_keeps_language(self):
        out = html_of("```rust\nlet x = &a<b>;\n```\n")
        self.assertIn('class="language-rust"', out)
        self.assertIn("&lt;b&gt;", out)
        self.assertNotIn("<b>", out)

    def test_emphasis_inside_code_span_is_left_alone(self):
        # The span is protected before emphasis runs; a glob in a shell line
        # must not silently become italics.
        out = html_of("`ls *.rs *.md` and *this* is emphasis\n")
        self.assertIn("<code>ls *.rs *.md</code>", out)
        self.assertIn("<em>this</em>", out)

    def test_underscores_in_identifiers_are_not_emphasis(self):
        out = html_of("The field `max_lines` and a word_with_underscores here\n")
        self.assertNotIn("<em>", out)

    def test_autolink_becomes_a_link(self):
        out = html_of("see <https://example.com/a> for more\n")
        self.assertIn('href="https://example.com/a"', out)

    def test_blockquote_and_rule(self):
        out = html_of("> quoted\n\n---\n")
        self.assertIn("<blockquote>", out)
        self.assertIn("<hr>", out)


class ListContinuation(unittest.TestCase):
    """How every multi-line bullet in this corpus is written."""

    def test_a_wrapped_item_stays_one_paragraph(self):
        got = html_of("- **Lead.** first line\n  second line\n")
        self.assertNotIn("<p>", got)
        self.assertIn("first line second line", got)

    def test_a_blank_line_still_starts_a_paragraph_in_the_item(self):
        got = html_of("- first line\n\n  its own paragraph\n")
        self.assertIn("<p>its own paragraph</p>", got)

    def test_a_nested_list_under_a_wrapped_item_still_nests(self):
        got = html_of("- lead wraps\n  onto here\n  - child\n")
        self.assertIn("lead wraps onto here", got)
        self.assertIn("<ul><li>child</li></ul>", got)

    def test_a_fence_under_an_item_is_not_folded_into_its_text(self):
        got = html_of("- lead\n  ```\n  code\n  ```\n")
        self.assertIn("<pre>", got)
        self.assertNotIn("lead ```", got)


class Containers(unittest.TestCase):
    def test_callout_carries_kind_and_title(self):
        out = html_of(":::warning Mind this\nbody text\n:::\n")
        self.assertIn('class="callout callout-warning"', out)
        self.assertIn("Mind this", out)
        self.assertIn("<p>body text</p>", out)

    def test_columns_nest_their_children(self):
        out = html_of("::::columns\n:::column Left\n- a\n:::\n:::column Right\n- b\n:::\n::::\n")
        self.assertIn('class="grid grid-columns"', out)
        self.assertEqual(out.count('class="cell"'), 2)
        self.assertIn("<h4>Left</h4>", out)

    def test_details_folds(self):
        out = html_of(":::details Long log\nline\n:::\n")
        self.assertIn("<details>", out)
        self.assertIn("<summary>Long log</summary>", out)

    def test_unknown_container_is_refused(self):
        with self.assertRaises(MarkupError) as err:
            html_of("intro\n\n:::wiggle\nbody\n:::\n")
        self.assertIn("unknown container", str(err.exception))
        self.assertIn("docs/x.md:3", str(err.exception))

    def test_unclosed_container_is_refused(self):
        with self.assertRaises(MarkupError):
            html_of(":::note Title\nbody\n")


class Media(unittest.TestCase):
    def test_svg_fence_is_inlined(self):
        out = html_of('```svg\n<svg viewBox="0 0 2 2"><rect width="2" height="2"/></svg>\n```\n')
        self.assertIn("<svg viewBox", out)
        self.assertNotIn("&lt;svg", out)

    def test_svg_fence_without_an_svg_is_refused(self):
        with self.assertRaises(MarkupError):
            html_of("```svg\njust words\n```\n")

    def test_mermaid_fence_survives_as_its_own_source(self):
        out = html_of("```mermaid\ngraph LR\n  A --> B\n```\n")
        self.assertIn('<pre class="mermaid">', out)
        self.assertIn("A --&gt; B", out)

    def test_image_syntax_pointing_at_a_clip_renders_as_video(self):
        out = html_of("![run](media/run.mp4)\n")
        self.assertIn("<video", out)
        self.assertIn("controls", out)
        self.assertNotIn("<img", out)

    def test_raw_html_does_not_pass_through(self):
        out = html_of("<div onclick='x'>hi</div>\n")
        self.assertNotIn("<div", out)
        self.assertIn("&lt;div", out)

    def test_unclosed_fence_is_refused(self):
        with self.assertRaises(MarkupError):
            html_of("```rust\nlet x = 1;\n")


class Links(unittest.TestCase):
    def test_resolver_is_asked_and_its_answer_used(self):
        out = html_of("[other](other.md)", resolve=lambda href, line: "resolved.html")
        self.assertIn('href="resolved.html"', out)

    def test_external_link_opens_away(self):
        out = html_of("[x](https://example.com)")
        self.assertIn('rel="noreferrer"', out)


class Build(unittest.TestCase):
    """End to end against a corpus written for the test."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs" / "decisions").mkdir(parents=True)
        (self.root / "work").mkdir()
        (self.root / ".docs-check.json").write_text(json.dumps({"stage": "prototype"}))
        self.write("docs/decisions/a.md", "decision", "decided", tags=["ecs", "docs"],
                   title="Alpha", date="2026-01-01")
        self.write("docs/decisions/b.md", "decision", "decided", tags=["ecs"],
                   title="Beta", date="2026-01-02")
        self.write("work/one.md", "task", "proposed", stage="prototype", track="tooling")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, kind, status, *, tags=None, title="", date="", stage="", track=""):
        front = [f"kind: {kind}", f"status: {status}"]
        for name, value in (("title", title), ("date", date), ("stage", stage), ("track", track)):
            if value:
                front.append(f"{name}: {value}")
        if tags:
            front.append("tags: [" + ", ".join(tags) + "]")
        body = "---\n" + "\n".join(front) + "\n---\n\n# " + (title or rel) + "\n\nBody.\n"
        (self.root / rel).write_text(body)

    def run_site(self, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "docs" / "site.py"), str(self.root), *args],
            capture_output=True, text=True,
        )

    def test_check_writes_nothing_and_passes(self):
        got = self.run_site("--check")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertFalse((self.root / "site").exists())

    def test_build_emits_a_page_per_document_plus_the_derived_ones(self):
        self.assertEqual(self.run_site().returncode, 0)
        out = self.root / "site"
        for rel in ("index.html", "decisions.html", "work.html",
                    "docs/decisions/a.html", "tags/ecs.html"):
            self.assertTrue((out / rel).is_file(), rel)

    def test_a_tag_page_lists_every_decision_carrying_it(self):
        self.run_site()
        page = (self.root / "site" / "tags" / "ecs.html").read_text()
        self.assertIn("Alpha", page)
        self.assertIn("Beta", page)

    def test_decided_nearby_links_the_decision_sharing_a_tag(self):
        self.run_site()
        page = (self.root / "site" / "docs" / "decisions" / "a.html").read_text()
        self.assertIn("Decided nearby", page)
        self.assertIn("Beta", page)

    def test_the_stage_ladder_marks_the_configured_stage(self):
        self.run_site()
        page = (self.root / "site" / "index.html").read_text()
        self.assertIn("stage-now", page)
        self.assertIn("prototype", page)

    def test_the_markdown_source_is_copied_beside_its_page(self):
        self.run_site()
        self.assertTrue((self.root / "site" / "docs" / "decisions" / "a.md").is_file())

    def test_a_link_to_a_missing_document_fails_the_build(self):
        (self.root / "docs" / "decisions" / "a.md").write_text(
            "---\nkind: decision\nstatus: decided\ndate: 2026-01-01\ntitle: Alpha\n---\n\n"
            "# Alpha\n\nSee [gone](../nowhere.md).\n"
        )
        got = self.run_site("--check")
        self.assertEqual(got.returncode, 1)
        self.assertIn("nowhere.md", got.stderr)

    def design(self, rel, title, area, owns, body="Body.\n", status="living"):
        front = f"---\nstatus: {status}\narea: {area}\nowns: [{', '.join(owns)}]\n---\n"
        (self.root / rel).write_text(f"{front}\n# {title}\n\n{body}")

    def test_the_design_page_groups_documents_by_area_and_shows_what_they_own(self):
        self.design("docs/combat.md", "Combat", "systems", ["hits", "damage"])
        self.run_site()
        page = (self.root / "site" / "design.html").read_text()
        self.assertIn("systems", page)
        self.assertIn("Combat", page)
        self.assertIn(">hits<", page)

    def test_design_is_in_the_nav_of_every_page(self):
        self.run_site()
        for rel in ("index.html", "work.html", "docs/decisions/a.html"):
            self.assertIn("design.html", (self.root / "site" / rel).read_text(), rel)

    def test_open_questions_are_gathered_under_the_document_they_came_from(self):
        self.design("docs/combat.md", "Combat", "systems", ["hits"],
                    body="Lead.\n\n## Open questions\n\n- Does it scale?\n")
        self.run_site()
        for rel in ("index.html", "design.html"):
            page = (self.root / "site" / rel).read_text()
            self.assertIn("Does it scale?", page, rel)
            self.assertIn("docs/combat.html", page, rel)

    def test_the_gathered_section_drops_its_own_heading(self):
        self.design("docs/combat.md", "Combat", "systems", ["hits"],
                    body="## Open questions\n\n- Only this.\n")
        self.run_site()
        page = (self.root / "site" / "design.html").read_text()
        self.assertEqual(page.count("Open questions"), 1)

    def test_a_link_out_of_a_gathered_section_resolves_from_the_page_it_lands_on(self):
        self.design("docs/other.md", "Other", "systems", ["x"])
        self.design("docs/combat.md", "Combat", "systems", ["hits"],
                    body="## Open questions\n\n- See [other](other.md).\n")
        self.run_site()
        page = (self.root / "site" / "design.html").read_text()
        self.assertIn('href="docs/other.html"', page)

    def test_a_corpus_with_no_open_questions_still_builds_a_design_page(self):
        self.design("docs/combat.md", "Combat", "systems", ["hits"])
        self.run_site()
        page = (self.root / "site" / "design.html").read_text()
        self.assertNotIn("Open questions", page)
        self.assertIn("Combat", page)

    def test_a_rebuild_does_not_leave_a_deleted_page_behind(self):
        self.run_site()
        stale = self.root / "site" / "docs" / "decisions" / "b.html"
        self.assertTrue(stale.is_file())
        (self.root / "docs" / "decisions" / "b.md").unlink()
        self.run_site()
        self.assertFalse(stale.is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
