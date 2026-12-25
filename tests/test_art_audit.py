"""Tests for the art gate itself.

A gate nobody tests stops catching things while still being counted as coverage,
which is the specific failure the audit profile exists to prevent. Each case here
plants exactly one fault in a hand-built .glb and asserts the run fails naming the
rule, so a rule that silently degrades into "always passes" shows up as a test
failure rather than as a clean report.

Fixtures are assembled as minimal glTF - a JSON chunk plus a packed BIN chunk -
because Blender is an optional dependency of this toolkit and is absent in CI.
Only the one case that audits a real export needs it, and it skips when it is
missing.
"""

import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "scripts" / "art" / "audit.py"
PROFILE = ROOT / "scripts" / "art" / "profile.greybox.json"
GREYBOX = ROOT / "scripts" / "art" / "greybox.py"
BLENDER_SH = ROOT / "scripts" / "art" / "blender.sh"
KIT = ROOT / "templates" / "game" / "assets" / "greybox" / "kit.example.json"

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942
FLOAT = 5126
UINT = 5125


class Glb:
    """The smallest glTF writer that can express a fault worth testing."""

    def __init__(self):
        self.doc = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": []}],
            "nodes": [],
            "meshes": [],
            "materials": [],
            "accessors": [],
            "bufferViews": [],
            "buffers": [],
        }
        self.blob = bytearray()

    def _view(self, data: bytes) -> int:
        while len(self.blob) % 4:
            self.blob.append(0)
        offset = len(self.blob)
        self.blob += data
        self.doc["bufferViews"].append(
            {"buffer": 0, "byteOffset": offset, "byteLength": len(data)})
        return len(self.doc["bufferViews"]) - 1

    def accessor(self, values, kind, component=FLOAT) -> int:
        comps = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[kind]
        flat = []
        for item in values:
            flat.extend(item if comps > 1 else (item,))
        code = {FLOAT: "f", UINT: "I"}[component]
        acc = {
            "bufferView": self._view(struct.pack("<" + code * len(flat), *flat)),
            "componentType": component,
            "count": len(values),
            "type": kind,
        }
        if kind == "VEC3" and component == FLOAT:
            # glTF requires bounds on POSITION, and the auditor reads dimensions
            # from them rather than from the vertex buffer.
            acc["min"] = [min(v[i] for v in values) for i in range(3)]
            acc["max"] = [max(v[i] for v in values) for i in range(3)]
        self.doc["accessors"].append(acc)
        return len(self.doc["accessors"]) - 1

    def material(self, name: str) -> int:
        self.doc["materials"].append({"name": name})
        return len(self.doc["materials"]) - 1

    def mesh(self, name, positions, indices, uvs=None, material=0) -> int:
        attributes = {"POSITION": self.accessor(positions, "VEC3")}
        if uvs is not None:
            attributes["TEXCOORD_0"] = self.accessor(uvs, "VEC2")
        primitive = {"attributes": attributes,
                     "indices": self.accessor(indices, "SCALAR", UINT)}
        if material is not None:
            primitive["material"] = material
        self.doc["meshes"].append({"name": name, "primitives": [primitive]})
        return len(self.doc["meshes"]) - 1

    def node(self, name=None, root=True, **fields) -> int:
        node = dict(fields)
        if name is not None:
            node["name"] = name
        self.doc["nodes"].append(node)
        index = len(self.doc["nodes"]) - 1
        if root:
            self.doc["scenes"][0]["nodes"].append(index)
        return index

    def animate(self, name, node, times=(0.0, 1.0)) -> None:
        sampler = {
            "input": self.accessor(list(times), "SCALAR"),
            "output": self.accessor([(0.0, 0.0, 0.0)] * len(times), "VEC3"),
            "interpolation": "LINEAR",
        }
        self.doc.setdefault("animations", []).append({
            "name": name,
            "samplers": [sampler],
            "channels": [{"sampler": 0, "target": {"node": node, "path": "translation"}}],
        })

    def write(self, path: Path) -> Path:
        for key in ("materials", "meshes", "accessors", "bufferViews"):
            if not self.doc[key]:
                del self.doc[key]
        self.doc["buffers"] = [{"byteLength": len(self.blob)}]
        body = json.dumps(self.doc, separators=(",", ":")).encode("utf-8")
        body += b" " * (-len(body) % 4)
        blob = bytes(self.blob) + b"\0" * (-len(self.blob) % 4)
        total = 12 + 8 + len(body) + (8 + len(blob) if blob else 0)
        out = struct.pack("<III", GLB_MAGIC, 2, total)
        out += struct.pack("<II", len(body), CHUNK_JSON) + body
        if blob:
            out += struct.pack("<II", len(blob), CHUNK_BIN) + blob
        path.write_bytes(out)
        return path


def grid(cells: int, uv_scale: float = 1.0, mirror: bool = False):
    """A 1 m zigzag plane with a planar UV unwrap: 2*cells^2 triangles, UV shells
    tiling the unit square exactly once.

    The y zigzag only exists so the asset has three non-zero extents. The default
    winding gives every UV triangle a negative signed area, which is what a
    non-mirrored mapping looks like once glTF's top-left UV origin is accounted
    for; `mirror` flips it, which is the fault the inverted-UV rule names.
    """
    side = cells + 1
    positions, uvs = [], []
    for j in range(side):
        for i in range(side):
            positions.append((i / cells - 0.5, 0.05 if (i + j) % 2 else -0.05, j / cells - 0.5))
            uvs.append((i / cells * uv_scale, j / cells * uv_scale))
    indices = []
    for j in range(cells):
        for i in range(cells):
            a = j * side + i
            b, c, d = a + 1, a + side + 1, a + side
            quad = [(a, c, b), (a, d, c)] if not mirror else [(a, b, c), (a, c, d)]
            indices.extend(v for tri in quad for v in tri)
    return positions, indices, uvs


def prop(path: Path, cells=4, uv_scale=1.0, mirror=False, socket=(0.0, 0.3, 0.0),
         socket_rotation=None, duplicate_shell=False) -> Path:
    """A fixture that passes every applicable rule unless an argument breaks it."""
    glb = Glb()
    glb.material("prop_mat")
    positions, indices, uvs = grid(cells, uv_scale, mirror)
    mesh = glb.mesh("prop_mesh", positions, indices, uvs)
    if duplicate_shell:
        # A second shell over the same UV space: every triangle is overlapped.
        shifted = [(x, y + 0.2, z) for x, y, z in positions]
        glb.doc["meshes"][mesh]["primitives"].append({
            "attributes": {"POSITION": glb.accessor(shifted, "VEC3"),
                           "TEXCOORD_0": glb.accessor(uvs, "VEC2")},
            "indices": glb.accessor(indices, "SCALAR", UINT),
            "material": 0,
        })
    children = []
    if socket is not None:
        fields = {"translation": list(socket)}
        if socket_rotation is not None:
            fields["rotation"] = list(socket_rotation)
        children.append(glb.node("Socket_top", root=False, **fields))
    glb.node("prop", mesh=mesh, children=children)
    return glb.write(path)


def rig(path: Path, bone="Bone_arm_L", animated=True) -> Path:
    glb = Glb()
    glb.material("rig_mat")
    positions, indices, uvs = grid(2)
    mesh = glb.mesh("rig_mesh", positions, indices, uvs)
    bone_node = glb.node(bone, root=False)
    root_bone = glb.node("Bone_root", root=False, children=[bone_node])
    glb.node("rig", mesh=mesh, children=[root_bone])
    if animated:
        glb.animate("idle", bone_node)
    return glb.write(path)


def run(*paths, profile=None):
    cmd = [sys.executable, str(AUDIT), "--profile", str(profile or PROFILE)]
    cmd += [str(p) for p in paths]
    return subprocess.run(cmd, capture_output=True, text=True)


def profile_with(tmp: Path, assets: dict, **sections) -> Path:
    """The shipped profile plus per-asset contract entries, which is how an export
    contract is declared for an asset class that is not the greybox kit."""
    data = json.loads(PROFILE.read_text())
    data.setdefault("assets", {}).update(assets)
    for key, value in sections.items():
        data.setdefault(key, {}).update(value)
    path = tmp / "profile.json"
    path.write_text(json.dumps(data))
    return path


def blender_command() -> list[str] | None:
    """Mirrors the resolution order in scripts/art/blender.sh."""
    if os.environ.get("BLENDER"):
        return os.environ["BLENDER"].split()
    if shutil.which("blender"):
        return ["blender"]
    if shutil.which("flatpak"):
        found = subprocess.run(["flatpak", "info", "org.blender.Blender"],
                               capture_output=True, text=True)
        if found.returncode == 0:
            return ["flatpak", "run", "org.blender.Blender"]
    return None


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def assertRuleFails(self, result, rule):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        failures = [l for l in result.stdout.splitlines() if l.startswith("FAIL ")]
        self.assertTrue(any(l.startswith(f"FAIL {rule}:") for l in failures),
                        f"expected {rule} to fail, got:\n" + "\n".join(failures))

    def assertAllPass(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("FAIL", result.stdout)


class ProfileTest(AuditTest):
    def test_clean_asset_passes_and_exercises_the_uv_rules(self):
        result = run(prop(self.dir / "prop.glb"))
        self.assertAllPass(result)
        # The UV rules must report a measurement, not a skip, when UVs exist:
        # a profile where they can only skip is coverage that is not there.
        for rule in ("uv_range", "uv_inverted", "uv_overlap", "texel_density"):
            self.assertIn(f"pass {rule}:", result.stdout)

    def test_triangle_budget_exceeded(self):
        # 2 * 17^2 = 578 triangles against the profile's budget of 512.
        result = run(prop(self.dir / "dense.glb", cells=17))
        self.assertRuleFails(result, "triangle_budget")
        self.assertIn("578 triangles, budget 512", result.stdout)

    def test_uvs_outside_the_unit_square(self):
        result = run(prop(self.dir / "tiled.glb", uv_scale=2.0))
        self.assertRuleFails(result, "uv_range")
        self.assertIn("outside [0, 1]", result.stdout)

    def test_mirrored_uvs(self):
        result = run(prop(self.dir / "mirrored.glb", mirror=True))
        self.assertRuleFails(result, "uv_inverted")
        self.assertIn("32/32 triangles mirrored", result.stdout)

    def test_overlapping_uv_shells(self):
        result = run(prop(self.dir / "overlap.glb", duplicate_shell=True))
        self.assertRuleFails(result, "uv_overlap")
        self.assertIn("64/64 triangles overlap", result.stdout)

    def test_texel_density_out_of_range(self):
        # A 10 m prop with the same unit-square unwrap is a tenth of the texel
        # density, which nothing else in the file records.
        profile = profile_with(self.dir, {}, dimensions={"max_extent": 100.0})
        glb = Glb()
        glb.material("big_mat")
        positions, indices, uvs = grid(4)
        positions = [(x * 10, y, z * 10) for x, y, z in positions]
        glb.node("big", mesh=glb.mesh("big_mesh", positions, indices, uvs), children=[])
        result = run(glb.write(self.dir / "big.glb"), profile=profile)
        self.assertRuleFails(result, "texel_density")
        self.assertIn("texels/m", result.stdout)

    def test_material_budget(self):
        glb = Glb()
        glb.material("a")
        glb.material("b")
        positions, indices, uvs = grid(2)
        glb.node("prop", mesh=glb.mesh("prop_mesh", positions, indices, uvs))
        self.assertRuleFails(run(glb.write(self.dir / "two.glb")), "material_count")

    def test_root_transform_and_scale(self):
        glb = Glb()
        glb.material("m")
        positions, indices, uvs = grid(2)
        glb.node("prop", mesh=glb.mesh("prop_mesh", positions, indices, uvs),
                 translation=[0.0, 1.5, 0.0], scale=[2.0, 2.0, 2.0])
        result = run(glb.write(self.dir / "moved.glb"))
        self.assertRuleFails(result, "root_transform")
        self.assertRuleFails(result, "node_scale")

    def test_dimensions_out_of_range(self):
        glb = Glb()
        glb.material("m")
        positions, indices, uvs = grid(2)
        glb.node("huge", mesh=glb.mesh("huge_mesh", [(x * 20, y, z * 20) for x, y, z in positions],
                                       indices, uvs))
        result = run(glb.write(self.dir / "huge.glb"))
        self.assertRuleFails(result, "dimensions")
        self.assertIn("over limit 4", result.stdout)


class ExportContractTest(AuditTest):
    """The socket contract of docs/decisions/2026-12-24-blender-greybox-assets.md,
    asserted rather than assumed."""

    def test_missing_required_socket(self):
        profile = profile_with(self.dir, {"prop": {"required_sockets": ["top", "base"]}})
        result = run(prop(self.dir / "prop.glb"), profile=profile)
        self.assertRuleFails(result, "sockets")
        self.assertIn("Socket_base", result.stdout)

    def test_socket_pointing_into_the_body(self):
        # 180 degrees about X: the socket's local +Y out axis now aims back down
        # through the asset, which is what an axis-convention mix-up produces and
        # which no amount of correct socket *position* reveals.
        result = run(prop(self.dir / "inward.glb", socket_rotation=(1.0, 0.0, 0.0, 0.0)))
        self.assertRuleFails(result, "socket_orientation")
        self.assertIn("points inward", result.stdout)

    def test_socket_carrying_geometry(self):
        glb = Glb()
        glb.material("m")
        positions, indices, uvs = grid(2)
        mesh = glb.mesh("prop_mesh", positions, indices, uvs)
        socket = glb.node("Socket_top", root=False, mesh=mesh, translation=[0.0, 0.3, 0.0])
        glb.node("prop", mesh=mesh, children=[socket])
        self.assertRuleFails(run(glb.write(self.dir / "fat.glb")), "sockets")

    def test_exporter_mangled_node_name(self):
        # `Cube.001` is the exporter's dedupe suffix; Bevy looks a node up by the
        # name it was given, so the rename is a silent unbind.
        glb = Glb()
        glb.material("m")
        positions, indices, uvs = grid(2)
        glb.node("prop.001", mesh=glb.mesh("prop_mesh", positions, indices, uvs))
        result = run(glb.write(self.dir / "mangled.glb"))
        self.assertRuleFails(result, "node_names")
        self.assertIn("prop.001", result.stdout)


class AnimationBindingTest(AuditTest):
    """Bevy builds AnimationTargetId from the node name path, so a bone renamed
    after export binds to nothing and reports nothing: a rest pose and silence."""

    def test_declared_rig_passes(self):
        profile = profile_with(self.dir, {"rig": {"animated_nodes": ["Bone_arm_L"],
                                                  "required_nodes": ["Bone_root", "Bone_arm_L"]}})
        result = run(rig(self.dir / "rig.glb"), profile=profile)
        self.assertAllPass(result)
        self.assertIn("pass animation_targets:", result.stdout)

    def test_renamed_bone(self):
        profile = profile_with(self.dir, {"rig": {"animated_nodes": ["Bone_arm_L"],
                                                  "required_nodes": ["Bone_root", "Bone_arm_L"]}})
        result = run(rig(self.dir / "rig.glb", bone="Bone_arm_Left"), profile=profile)
        self.assertRuleFails(result, "animation_targets")
        self.assertIn("Bone_arm_Left", result.stdout)
        self.assertRuleFails(result, "required_nodes")

    def test_nameless_animation_target(self):
        glb = Glb()
        glb.material("m")
        positions, indices, uvs = grid(2)
        bone = glb.node(None, root=False)
        glb.node("rig", mesh=glb.mesh("rig_mesh", positions, indices, uvs), children=[bone])
        glb.animate("idle", bone)
        profile = profile_with(self.dir, {"rig": {"animated_nodes": ["Bone_arm_L"]}})
        result = run(glb.write(self.dir / "rig.glb"), profile=profile)
        self.assertRuleFails(result, "animation_targets")

    def test_missing_animation_against_a_declared_rig(self):
        profile = profile_with(self.dir, {"rig": {"animated_nodes": ["Bone_arm_L"]}})
        result = run(rig(self.dir / "rig.glb", animated=False), profile=profile)
        self.assertRuleFails(result, "animation_targets")


class ContainerTest(AuditTest):
    def test_not_a_glb(self):
        path = self.dir / "text.glb"
        path.write_text("this is not a container")
        result = run(path)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("not a GLB", result.stderr)

    def test_compressed_geometry_is_refused_not_skipped(self):
        glb = Glb()
        glb.material("m")
        positions, indices, uvs = grid(2)
        glb.node("prop", mesh=glb.mesh("prop_mesh", positions, indices, uvs))
        glb.doc["extensionsRequired"] = ["KHR_draco_mesh_compression"]
        result = run(glb.write(self.dir / "draco.glb"))
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("KHR_draco_mesh_compression", result.stderr)

    def test_json_output(self):
        result = run("--json", prop(self.dir / "prop.glb"))
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload[0]["profile"], "greybox")
        statuses = {r["rule"]: r["status"] for r in payload[0]["results"]}
        self.assertEqual(statuses["triangle_budget"], "pass")
        self.assertEqual(statuses["uv_overlap"], "pass")


class GreyboxKitTest(unittest.TestCase):
    """The kit the pipeline actually produces has to pass the profile it ships
    with, otherwise the profile is describing an asset class nobody exports."""

    @classmethod
    def setUpClass(cls):
        cls.command = blender_command()
        if cls.command is None:
            return
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.export = subprocess.run(
            [str(BLENDER_SH), "--require", "GREYBOX ok", str(GREYBOX), "--",
             "--spec", str(KIT), "--out", str(cls.out)],
            capture_output=True, text=True, cwd=ROOT,
            env={**os.environ, "BLENDER_FLATPAK_FILESYSTEMS": str(cls.out)})

    @classmethod
    def tearDownClass(cls):
        if cls.command is not None:
            cls.tmp.cleanup()

    def test_exported_kit_passes_the_profile(self):
        if self.command is None:
            self.skipTest("Blender is an optional dependency and is not installed; "
                          "scripts/art/blender.sh found neither $BLENDER, a `blender` on PATH, "
                          "nor the org.blender.Blender flatpak")
        self.assertEqual(self.export.returncode, 0, self.export.stdout + self.export.stderr)
        parts = sorted(self.out.glob("*.glb"))
        self.assertEqual([p.stem for p in parts], ["beacon", "crate", "pillar", "turret_base"])
        result = run(*parts)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("FAIL", result.stdout)
        # Every part declares its sockets in the profile, so this rule measuring
        # something is what distinguishes a pass from an unexercised check.
        self.assertEqual(result.stdout.count("pass sockets:"), 4)


if __name__ == "__main__":
    unittest.main()
