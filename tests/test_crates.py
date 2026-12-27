#!/usr/bin/env python3
"""Tests for the crate-discovery instrument.

Network is never touched. Every rule that decides what an agent is told —
which release cargo would pick, what a crate asks of Bevy, whether that can
resolve, and whether a search result is about the thing asked for — is a pure
function here, fed the shapes the two registries actually return.

The shipped index is checked as data, because a committed answer that no longer
parses is worse than no committed answer: it fails in the middle of somebody
else's question.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BEVY = ROOT / "scripts" / "bevy"
sys.path.insert(0, str(BEVY))


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, BEVY / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


registry = load("registry")
crates = load("crates")


def release(version: str, deps: list[tuple[str, str, str]], yanked: bool = False) -> dict:
    return {"vers": version, "yanked": yanked,
            "deps": [{"name": n, "req": r, "kind": k} for n, r, k in deps]}


class IndexPath(unittest.TestCase):
    """The sparse index's own filing rule. Getting it wrong is a 404 that reads
    as `this crate does not exist`, which is the worst available answer."""

    def test_four_or_more_characters_split_two_and_two(self):
        self.assertEqual(registry.index_path("avian2d"), "av/ia/avian2d")

    def test_three_characters_nest_under_the_first(self):
        self.assertEqual(registry.index_path("hex"), "3/h/hex")

    def test_one_and_two_characters_are_their_own_buckets(self):
        self.assertEqual(registry.index_path("a"), "1/a")
        self.assertEqual(registry.index_path("io"), "2/io")

    def test_the_path_is_lowercased(self):
        self.assertEqual(registry.index_path("Bevy_Rand"), "be/vy/bevy_rand")


class BevyRequirement(unittest.TestCase):
    def test_a_normal_dependency_is_the_answer(self):
        self.assertEqual(
            registry.bevy_requirement(release("1.0.0", [("bevy", "^0.20", "normal")])),
            "^0.20")

    def test_a_dev_dependency_is_not(self):
        """Nearly every crate here lists bevy as a dev-dependency for its
        examples, and that says nothing about what a dependant resolves."""
        self.assertEqual(
            registry.bevy_requirement(release("1.0.0", [("bevy", "^0.20", "dev")])),
            "-")

    def test_a_subcrate_answers_when_the_facade_is_absent(self):
        """`bevy_kira_audio` is the real case: it depends on bevy_app, bevy_ecs
        and friends, and on `bevy` only for its examples."""
        got = registry.bevy_requirement(release("0.27.1", [
            ("bevy", "^0.20", "dev"),
            ("bevy_app", "^0.20", "normal"),
            ("bevy_ecs", "^0.20", "normal"),
        ]))
        self.assertEqual(got, "^0.20")

    def test_a_crate_with_no_bevy_dependency_says_so(self):
        self.assertEqual(
            registry.bevy_requirement(release("1.0.0", [("serde", "^1", "normal")])),
            "-")


class Verdict(unittest.TestCase):
    def test_the_pinned_minor_resolves(self):
        self.assertEqual(registry.verdict("^0.20", "0.20"), "current")
        self.assertEqual(registry.verdict("^0.20.1", "0.20"), "current")

    def test_an_older_minor_does_not_and_names_what_it_wants(self):
        """The failure this instrument exists for: a crate that was standard
        several engine releases ago and is still the first thing recalled."""
        self.assertEqual(registry.verdict("^0.14", "0.20"), "behind: wants 0.14")

    def test_no_dependency_is_not_a_verdict_about_versions(self):
        self.assertEqual(registry.verdict("-", "0.20"), "no bevy dep")


class PickingTheRelease(unittest.TestCase):
    """What cargo would resolve, out of an index ordered by publication."""

    def fake(self, versions):
        registry.releases = lambda name: versions
        return registry.facts("x", {"name": "x"})

    def setUp(self):
        self.real = registry.releases
        self.addCleanup(lambda: setattr(registry, "releases", self.real))

    def test_the_highest_version_wins_not_the_last_published(self):
        """A patch to an old line is published after a new minor all the time."""
        got = self.fake([release("0.9.0", [("bevy", "^0.19", "normal")]),
                         release("0.10.0", [("bevy", "^0.20", "normal")]),
                         release("0.9.1", [("bevy", "^0.19", "normal")])])
        self.assertEqual(got["version"], "0.10.0")
        self.assertEqual(got["bevy"], "^0.20")

    def test_build_metadata_containing_a_hyphen_is_not_a_prerelease(self):
        """`toml 1.2.3+spec-1.1.0` was read as a pre-release and skipped, which
        reported a year-old version as current."""
        got = self.fake([release("0.9.8", []), release("1.2.3+spec-1.1.0", [])])
        self.assertEqual(got["version"], "1.2.3+spec-1.1.0")

    def test_a_prerelease_loses_to_a_stable_release(self):
        got = self.fake([release("1.0.0", []), release("2.0.0-rc.1", [])])
        self.assertEqual(got["version"], "1.0.0")

    def test_only_prereleases_are_better_than_nothing(self):
        got = self.fake([release("2.0.0-rc.1", [])])
        self.assertEqual(got["version"], "2.0.0-rc.1")

    def test_a_crate_whose_releases_are_all_yanked_is_missing(self):
        registry.releases = lambda name: []
        with self.assertRaises(registry.Missing):
            registry.facts("x", {"name": "x"})


class Relevance(unittest.TestCase):
    """crates.io full-text search reads the readme, so a query for `inspector`
    returns a grass renderer whose readme mentions inspecting the grass."""

    def fact(self, name, description=""):
        return {"name": name, "description": description}

    def test_a_keyword_match_keeps_it(self):
        self.assertTrue(crates.relevant(
            self.fact("bevy_kira_audio", "Bevy plugin for dynamic audio"),
            ["audio", "bevy", "music"], ["audio", "sound"]))

    def test_a_description_match_keeps_it(self):
        self.assertTrue(crates.relevant(
            self.fact("bevy_pkv", "Persistent key value store for apps/games"),
            ["bevy", "key-value-store"], ["save", "persist"]))

    def test_an_unrelated_crate_is_dropped(self):
        self.assertFalse(crates.relevant(
            self.fact("bevy_grass", "Grass and foliage for Bevy 3D games"),
            ["bevy", "grass", "rendering"], ["inspect", "editor", "debug"]))

    def test_a_match_on_a_corpus_wide_word_does_not_count(self):
        """Every crate here says `bevy` and most say `plugin`. Counting those
        would keep the whole result set and make the filter decoration."""
        self.assertFalse(crates.relevant(
            self.fact("bevy_grass", "Bevy plugin for grass"),
            ["bevy", "gamedev"], ["inspect", "bevy", "plugin"]))

    def test_stems_that_are_all_noise_decide_nothing_and_keep_everything(self):
        """Dropping everything would be a filter that silently answers `no such
        crate` to a question it could not understand."""
        self.assertTrue(crates.relevant(
            self.fact("bevy_grass", "Bevy plugin for grass"),
            ["bevy"], ["bevy", "plugin"]))


class TheShippedIndex(unittest.TestCase):
    def setUp(self):
        self.index = json.loads((BEVY / "ecosystem.json").read_text())

    def test_it_matches_the_schema_this_version_reads(self):
        self.assertEqual(self.index["schema"], crates.SCHEMA)

    def test_every_need_in_the_script_is_in_the_file(self):
        self.assertEqual(sorted(self.index["needs"]), sorted(crates.NEEDS))

    def test_every_crate_in_it_resolves_against_the_pinned_engine(self):
        """A stale entry is the one thing this file must never carry: it is
        read as the answer, and the whole point is the staleness question."""
        pinned = self.index["bevy"]
        for topic, entry in self.index["needs"].items():
            for fact in entry["crates"]:
                with self.subTest(topic=topic, crate=fact["name"]):
                    self.assertEqual(registry.verdict(fact["bevy"], pinned), "current")

    def test_no_engine_crate_is_listed_as_a_dependency_to_consider(self):
        for entry in self.index["needs"].values():
            for fact in entry["crates"]:
                self.assertFalse(fact["engine"], fact["name"])


class Audit(unittest.TestCase):
    def tree(self, **files) -> Path:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        for name, text in files.items():
            path = root / name.replace("__", "/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return root

    def named(self, root: Path) -> set[str]:
        """The third-party names an audit would look up, without looking any up."""
        asked = []

        def record(name, meta=None):
            asked.append(name)
            return {"name": name, "version": "1.0.0", "bevy": "-", "updated": "",
                    "recent_downloads": 0, "repository": "", "engine": False,
                    "description": "", "keywords": []}

        # `crates` imported the name, so the binding to patch is its own.
        real = crates.facts
        crates.facts = record
        self.addCleanup(lambda: setattr(crates, "facts", real))
        crates.do_audit(type("Args", (), {"path": str(root), "version": "0.20"})())
        return set(asked)

    def test_a_feature_entry_is_not_a_dependency(self):
        """`agent = ["dep:agent_view", ...]` names a crate inside a feature
        list; looking it up reports a crate the manifest does not depend on."""
        root = self.tree(**{"Cargo.toml": (
            '[package]\nname = "game"\n\n'
            '[dependencies]\nleafwing-input-manager = "0.22"\n\n'
            '[features]\nagent = ["dep:agent_view"]\n')})
        self.assertEqual(self.named(root), {"leafwing-input-manager"})

    def test_dev_and_build_dependencies_count(self):
        root = self.tree(**{"Cargo.toml": (
            '[package]\nname = "game"\n\n'
            '[dev-dependencies]\nbevy_pkv = "0.17"\n\n'
            '[build-dependencies]\ncc = "1"\n')})
        self.assertEqual(self.named(root), {"bevy_pkv", "cc"})

    def test_a_workspace_member_is_not_third_party(self):
        root = self.tree(**{
            "Cargo.toml": '[workspace]\nmembers = ["crates/game"]\n',
            "crates__game__Cargo.toml": (
                '[package]\nname = "game"\n\n'
                '[dependencies]\ngame_core = { path = "../game_core" }\nbevy = "0.20"\n'),
            "crates__game_core__Cargo.toml": '[package]\nname = "game_core"\n',
        })
        self.assertEqual(self.named(root), set())


if __name__ == "__main__":
    unittest.main(verbosity=1)
