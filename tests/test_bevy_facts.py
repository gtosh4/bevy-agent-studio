#!/usr/bin/env python3
"""Tests for the Bevy ground-truth instrument.

The extractor reads prose, so the risk is not that it misses a rename — that
only costs the compile error we had anyway — but that it invents one and blocks
a correct commit. Most of these tests are therefore about refusing to fire.

Network is never touched here: extraction is tested on guide text fixtures
quoted from the real guides, and the shipped map is checked as data.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("facts", ROOT / "scripts" / "bevy" / "facts.py")
facts = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = facts
spec.loader.exec_module(facts)


class Extract(unittest.TestCase):
    def pairs(self, text: str) -> dict:
        return facts.extract(text, "0.20")

    def test_is_now_phrasing(self):
        got = self.pairs("`Condition` is now called `SystemCondition`. Replace all references.")
        self.assertEqual(got["Condition"]["to"], "SystemCondition")

    def test_renamed_to_phrasing(self):
        got = self.pairs("`JustifyText` has been renamed to `Justify`.")
        self.assertEqual(got["JustifyText"]["to"], "Justify")

    def test_table_row(self):
        got = self.pairs("| `World::send_event`  | `World::write_message` |")
        self.assertEqual(got["World::send_event"]["to"], "World::write_message")

    def test_parallel_list(self):
        # The Event-to-Message rename, the single most consequential one for a
        # model's recall, is announced only in this form.
        got = self.pairs(
            "`EventWriter`, `EventReader`, and `Events<E>`, are now known as "
            "`MessageWriter`, `MessageReader`, and `Messages<M>`.")
        self.assertEqual(got["EventWriter"]["to"], "MessageWriter")
        self.assertEqual(got["EventReader"]["to"], "MessageReader")
        self.assertEqual(got["Events"]["to"], "Messages")

    def test_behaviour_sentence_is_not_a_rename(self):
        for line in [
            "### `RelativeCursorPosition` is now object-centered",
            "The UI draw order is now fixed.",
            "glTF animation loading is now optional",
            "`Anchor` is now a required component on `Sprite`",
        ]:
            self.assertEqual(self.pairs(line), {}, line)

    def test_type_to_method_is_rejected(self):
        # Reading this as a rename would ban a type that still exists.
        self.assertEqual(self.pairs("`BorderRect`'s field is now `all`"), {})

    def test_move_keeps_the_full_path(self):
        got = self.pairs("`bevy_utils::synccell::SyncCell` is now "
                         "`bevy_platform::cell::SyncCell`")
        entry = got["bevy_utils::synccell::SyncCell"]
        self.assertEqual(entry["kind"], "move")
        self.assertNotIn("SyncCell", got)

    def test_evidence_is_recorded(self):
        got = self.pairs("`JustifyText` has been renamed to `Justify`.")
        self.assertIn("JustifyText", got["JustifyText"]["evidence"])


class Blocking(unittest.TestCase):
    def test_still_defined_never_blocks(self):
        self.assertFalse(facts.blocking("Node", {"to": "X", "still_defined": True}))

    def test_bare_lowercase_never_blocks(self):
        # `paused` appears in ordinary code that has nothing to do with Bevy.
        self.assertFalse(facts.blocking("paused", {"to": "is_paused", "still_defined": False}))

    def test_qualified_path_blocks(self):
        self.assertTrue(facts.blocking("Timer::paused", {"to": "Timer::is_paused",
                                                         "still_defined": False}))

    def test_camel_case_type_blocks(self):
        self.assertTrue(facts.blocking("EventWriter", {"to": "MessageWriter",
                                                       "still_defined": False}))


class Scan(unittest.TestCase):
    RENAMES = {"EventWriter": {"to": "MessageWriter", "version": "0.17",
                               "kind": "rename", "still_defined": False}}

    def scan(self, body: str):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "a.rs"
            f.write_text(body)
            return facts.scan(f, self.RENAMES)

    def test_finds_a_stale_identifier(self):
        hits = self.scan("fn tick(mut w: EventWriter<Foo>) {}\n")
        self.assertEqual([(n, old) for n, old, _ in hits], [(1, "EventWriter")])

    def test_ignores_a_comment(self):
        # A migration note or a changelog line quoting the old name must not
        # fail a commit; only code does.
        self.assertEqual(self.scan("// EventWriter was renamed\n"), [])

    def test_ignores_a_longer_identifier(self):
        self.assertEqual(self.scan("struct MyEventWriterThing;\n"), [])


class InstallHook(unittest.TestCase):
    """`git init` copies the user's hook template, so an unrelated hook is the
    normal case; losing it or refusing to install are both wrong."""

    def repo(self, tmp: str) -> Path:
        root = Path(tmp)
        (root / ".git" / "hooks").mkdir(parents=True)
        return root

    def test_installs_into_a_bare_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.repo(tmp)
            hook, how = facts.install_hook(root, "scripts/bevy/facts.py")
            self.assertEqual(how, "installed")
            self.assertIn("facts.py check --staged", hook.read_text())
            self.assertTrue(hook.stat().st_mode & 0o100)

    def test_chains_an_existing_foreign_hook(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.repo(tmp)
            existing = root / ".git" / "hooks" / "pre-commit"
            existing.write_text("#!/bin/sh\necho gofmt\n")
            hook, how = facts.install_hook(root, "scripts/bevy/facts.py")
            self.assertIn("chaining", how)
            chained = root / ".git" / "hooks" / facts.CHAINED
            self.assertIn("gofmt", chained.read_text())
            self.assertIn(facts.CHAINED, hook.read_text())

    def test_reinstalling_does_not_chain_itself(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.repo(tmp)
            facts.install_hook(root, "scripts/bevy/facts.py")
            hook, how = facts.install_hook(root, "scripts/bevy/facts.py")
            self.assertEqual(how, "updated")
            self.assertEqual(hook.read_text().count("facts.py"), 2)  # comment + exec

    def test_refuses_when_a_chained_hook_would_be_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.repo(tmp)
            hooks = root / ".git" / "hooks"
            (hooks / "pre-commit").write_text("#!/bin/sh\necho one\n")
            (hooks / facts.CHAINED).write_text("#!/bin/sh\necho two\n")
            with self.assertRaises(facts.Problem):
                facts.install_hook(root, "scripts/bevy/facts.py")

    def test_rejects_a_path_outside_the_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(facts.Problem):
                facts.install_hook(self.repo(tmp), "../elsewhere/facts.py")


class ShippedMap(unittest.TestCase):
    """The committed map is data the hook acts on, so it is checked as data."""

    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads((ROOT / "scripts" / "bevy" / "renames.json").read_text())
        cls.renames = cls.doc["renames"]

    def test_every_entry_is_well_formed(self):
        for old, info in self.renames.items():
            self.assertTrue(facts.IDENT.match(old), old)
            self.assertTrue(facts.IDENT.match(info["to"]), info["to"])
            self.assertIn(info["kind"], {"rename", "move"})
            self.assertIn("still_defined", info)

    def test_the_event_rename_is_present_and_blocking(self):
        entry = self.renames["EventWriter"]
        self.assertEqual(entry["to"], "MessageWriter")
        self.assertEqual(entry["version"], "0.17")
        self.assertTrue(facts.blocking("EventWriter", entry))

    def test_names_that_still_exist_are_not_blocking(self):
        # Regression guard: these were produced by misread prose, and banning
        # any of them would reject correct Bevy 0.20 code.
        for name in ("Node", "Cursor", "CursorIcon"):
            if name in self.renames:
                self.assertFalse(facts.blocking(name, self.renames[name]), name)

    def test_the_map_is_verified_against_the_pinned_version(self):
        self.assertTrue(self.doc["verified_against"].startswith("0.20"))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0], "-q"] + sys.argv[1:])
