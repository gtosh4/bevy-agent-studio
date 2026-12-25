#!/usr/bin/env python3
"""Fail a .glb that violates a checked-in art profile, naming the rule.

    scripts/art/audit.py [--profile <path>] [--json] <file.glb> [more.glb ...]

Art is otherwise judged by looking at it, which is the one acceptance test an
agent can talk its way past. A profile is data in this repo, so a violation is a
rule name and two numbers rather than an opinion. Modelled on the Khronos glTF
Asset Auditor's machine-readable audit profile (Apache-2.0); the rule set here is
the subset computable from a .glb alone, and rules whose inputs are absent report
NOT TESTED rather than passing - a check that cannot fail is counted as coverage
it does not provide.

Parsing is stdlib: a .glb is a 12-byte header plus length-prefixed JSON and BIN
chunks, and accessor data is plain typed arrays, so `json` and `struct` reach
everything. Draco or meshopt compression is refused loudly instead of being
silently skipped.

Exit status: 0 all rules passed or were not tested, 1 at least one violation,
2 the file or profile could not be read.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_PROFILE = HERE / "profile.greybox.json"

GLB_MAGIC = 0x46546C67
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

# (struct code, byte size, value range used to de-normalise integer accessors)
COMPONENT = {
    5120: ("b", 1, 127.0),
    5121: ("B", 1, 255.0),
    5122: ("h", 2, 32767.0),
    5123: ("H", 2, 65535.0),
    5125: ("I", 4, None),
    5126: ("f", 4, None),
}
COMPONENTS_PER = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
TRIANGLE_MODES = (4, 5, 6)
# Compression extensions move vertex data out of the plain accessors this script
# reads; the Khronos auditor has the same blind spot (its issue #2).
UNSUPPORTED = ("KHR_draco_mesh_compression", "EXT_meshopt_compression")

PASS, FAIL, SKIP = "pass", "fail", "skip"


class Problem(Exception):
    """A condition the caller has to resolve; reported without a traceback."""


# ------------------------------------------------------------------ container


def read_glb(path: Path) -> tuple[dict, bytes | None]:
    raw = path.read_bytes()
    if len(raw) < 12:
        raise Problem(f"{path}: too short to be a GLB")
    magic, version, length = struct.unpack_from("<III", raw, 0)
    if magic != GLB_MAGIC:
        raise Problem(f"{path}: not a GLB (magic {magic:#010x}); .gltf+.bin is not supported")
    if version != 2:
        raise Problem(f"{path}: GLB version {version}, expected 2")
    if length != len(raw):
        raise Problem(f"{path}: header length {length} but file is {len(raw)} bytes")

    doc: dict | None = None
    binary: bytes | None = None
    offset = 12
    while offset + 8 <= len(raw):
        chunk_len, chunk_type = struct.unpack_from("<II", raw, offset)
        body = raw[offset + 8: offset + 8 + chunk_len]
        if len(body) != chunk_len:
            raise Problem(f"{path}: chunk at {offset} claims {chunk_len} bytes, file ends early")
        if chunk_type == CHUNK_JSON and doc is None:
            doc = json.loads(body.decode("utf-8"))
        elif chunk_type == CHUNK_BIN and binary is None:
            binary = body
        offset += 8 + chunk_len + (-chunk_len % 4)
    if doc is None:
        raise Problem(f"{path}: no JSON chunk")
    return doc, binary


# ------------------------------------------------------------------- geometry
# Row-major 4x4. glTF stores matrices column-major, so reading one transposes.


IDENTITY = ((1.0, 0.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0), (0.0, 0.0, 1.0, 0.0), (0.0, 0.0, 0.0, 1.0))


def mat_mul(a, b):
    return tuple(
        tuple(sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)) for r in range(4)
    )


def mat_point(m, p):
    return tuple(m[r][0] * p[0] + m[r][1] * p[1] + m[r][2] * p[2] + m[r][3] for r in range(3))


def mat_direction(m, d):
    return tuple(m[r][0] * d[0] + m[r][1] * d[1] + m[r][2] * d[2] for r in range(3))


def mat_from_trs(node: dict):
    t = node.get("translation", (0.0, 0.0, 0.0))
    x, y, z, w = node.get("rotation", (0.0, 0.0, 0.0, 1.0))
    s = node.get("scale", (1.0, 1.0, 1.0))
    rot = (
        (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
        (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
        (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)),
    )
    return tuple(
        tuple(rot[r][c] * s[c] for c in range(3)) + (t[r],) for r in range(3)
    ) + ((0.0, 0.0, 0.0, 1.0),)


def mat_of(node: dict):
    if "matrix" in node:
        m = node["matrix"]
        return tuple(tuple(m[c * 4 + r] for c in range(4)) for r in range(4))
    return mat_from_trs(node)


def scale_of(m) -> tuple[float, float, float]:
    return tuple(math.sqrt(sum(m[r][c] ** 2 for r in range(3))) for c in range(3))


def rotation_angle_of(m) -> float:
    """Degrees of rotation in a matrix whose scale has been divided out."""
    sx, sy, sz = scale_of(m)
    if min(sx, sy, sz) <= 0.0:
        return 180.0
    trace = m[0][0] / sx + m[1][1] / sy + m[2][2] / sz
    return math.degrees(math.acos(max(-1.0, min(1.0, (trace - 1.0) / 2.0))))


def norm(v) -> float:
    return math.sqrt(sum(c * c for c in v))


# ----------------------------------------------------------------------- model


class Model:
    """A .glb with its node hierarchy resolved to world space."""

    def __init__(self, path: Path):
        self.path = path
        self.doc, self.binary = read_glb(path)
        used = set(self.doc.get("extensionsRequired", [])) | set(self.doc.get("extensionsUsed", []))
        for ext in UNSUPPORTED:
            if ext in used:
                raise Problem(f"{path}: uses {ext}; vertex data is not readable without it")
        self.nodes: list[dict] = self.doc.get("nodes", [])
        self._buffers: dict[int, bytes] = {}
        self._accessors: dict[int, list[tuple]] = {}
        self.parent: list[int | None] = [None] * len(self.nodes)
        for i, node in enumerate(self.nodes):
            for child in node.get("children", []):
                self.parent[child] = i
        scene = self.doc.get("scenes", [{}])[self.doc.get("scene", 0)] if self.doc.get("scenes") else {}
        self.roots: list[int] = list(scene.get("nodes", []))
        if not self.roots:
            self.roots = [i for i in range(len(self.nodes)) if self.parent[i] is None]
        self.world = [None] * len(self.nodes)
        for root in self.roots:
            self._resolve(root, IDENTITY)

    def _resolve(self, index: int, parent_world) -> None:
        node = self.nodes[index]
        world = mat_mul(parent_world, mat_of(node))
        self.world[index] = world
        for child in node.get("children", []):
            self._resolve(child, world)

    def name_path(self, index: int) -> str:
        parts, cursor = [], index
        while cursor is not None:
            parts.append(self.nodes[cursor].get("name") or f"<node {cursor}>")
            cursor = self.parent[cursor]
        return "/".join(reversed(parts))

    def buffer(self, index: int) -> bytes:
        if index not in self._buffers:
            spec = self.doc["buffers"][index]
            uri = spec.get("uri")
            if uri is None:
                if self.binary is None:
                    raise Problem(f"{self.path}: buffer {index} wants the BIN chunk, which is absent")
                data = self.binary
            elif uri.startswith("data:"):
                data = base64.b64decode(uri.split(",", 1)[1])
            else:
                sibling = self.path.parent / uri
                if not sibling.is_file():
                    raise Problem(f"{self.path}: buffer {index} refers to missing {uri}")
                data = sibling.read_bytes()
            self._buffers[index] = data
        return self._buffers[index]

    def accessor(self, index: int) -> list[tuple]:
        if index in self._accessors:
            return self._accessors[index]
        acc = self.doc["accessors"][index]
        if "sparse" in acc:
            raise Problem(f"{self.path}: accessor {index} is sparse, which this reader does not apply")
        comps = COMPONENTS_PER[acc["type"]]
        code, size, limit = COMPONENT[acc["componentType"]]
        count = acc["count"]
        if "bufferView" not in acc:
            values = [(0.0,) * comps] * count
            self._accessors[index] = values
            return values
        view = self.doc["bufferViews"][acc["bufferView"]]
        data = self.buffer(view.get("buffer", 0))
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = view.get("byteStride") or comps * size
        unpack = struct.Struct("<" + code * comps).unpack_from
        values = [unpack(data, start + i * stride) for i in range(count)]
        if acc.get("normalized") and limit is not None:
            values = [tuple(max(-1.0, v / limit) for v in item) for item in values]
        self._accessors[index] = values
        return values

    def mesh_nodes(self):
        for i, node in enumerate(self.nodes):
            if "mesh" in node and self.world[i] is not None:
                yield i, self.doc["meshes"][node["mesh"]]

    def primitives(self):
        for index, mesh in self.mesh_nodes():
            for order, prim in enumerate(mesh.get("primitives", [])):
                yield index, mesh, order, prim

    def vertex_count(self, prim: dict) -> int:
        attr = prim.get("attributes", {})
        if "POSITION" not in attr:
            return 0
        return self.doc["accessors"][attr["POSITION"]]["count"]

    def triangles_of(self, prim: dict) -> list[tuple[int, int, int]]:
        """Index triples, with strips and fans expanded."""
        mode = prim.get("mode", 4)
        if mode not in TRIANGLE_MODES:
            return []
        if "indices" in prim:
            flat = [v[0] for v in self.accessor(prim["indices"])]
        else:
            flat = list(range(self.vertex_count(prim)))
        if mode == 4:
            return [tuple(flat[i: i + 3]) for i in range(0, len(flat) - 2, 3)]
        if mode == 5:
            return [
                (flat[i + 1], flat[i], flat[i + 2]) if i % 2 else (flat[i], flat[i + 1], flat[i + 2])
                for i in range(len(flat) - 2)
            ]
        return [(flat[0], flat[i], flat[i + 1]) for i in range(1, len(flat) - 1)]

    def triangle_count(self, prim: dict) -> int:
        mode = prim.get("mode", 4)
        if mode not in TRIANGLE_MODES:
            return 0
        count = self.doc["accessors"][prim["indices"]]["count"] if "indices" in prim else self.vertex_count(prim)
        return count // 3 if mode == 4 else max(0, count - 2)

    def bounds(self) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
        """World-space AABB, from each primitive's declared POSITION min/max.

        glTF requires those bounds on POSITION accessors, so the whole vertex
        buffer never has to be read to answer a dimension question.
        """
        lo = [math.inf] * 3
        hi = [-math.inf] * 3
        for index, _mesh, _order, prim in self.primitives():
            attr = prim.get("attributes", {})
            if "POSITION" not in attr:
                continue
            acc = self.doc["accessors"][attr["POSITION"]]
            if "min" not in acc or "max" not in acc:
                continue
            amin, amax = acc["min"], acc["max"]
            for bits in range(8):
                corner = tuple(amax[axis] if bits >> axis & 1 else amin[axis] for axis in range(3))
                point = mat_point(self.world[index], corner)
                for axis in range(3):
                    lo[axis] = min(lo[axis], point[axis])
                    hi[axis] = max(hi[axis], point[axis])
        if lo[0] == math.inf:
            return None
        return tuple(lo), tuple(hi)


# ----------------------------------------------------------------------- rules


class Result:
    __slots__ = ("rule", "status", "message")

    def __init__(self, rule: str, status: str, message: str):
        self.rule, self.status, self.message = rule, status, message


def conf(profile: dict, section: str) -> dict:
    return {k: v for k, v in profile.get(section, {}).items() if not k.startswith("_")}


def rule_root_transform(model: Model, profile: dict, _asset: dict) -> Result:
    limits = conf(profile, "root_transform")
    max_t = limits.get("max_translation", 1e-4)
    max_r = limits.get("max_rotation_degrees", 0.01)
    max_s = limits.get("max_scale_deviation", 1e-4)
    worst = None
    for root in model.roots:
        m = model.world[root]
        translation = max(abs(m[r][3]) for r in range(3))
        angle = rotation_angle_of(m)
        scale = max(abs(s - 1.0) for s in scale_of(m))
        for measured, limit, what in ((translation, max_t, "translation"),
                                      (angle, max_r, "rotation deg"),
                                      (scale, max_s, "scale deviation")):
            if measured > limit and (worst is None or measured / limit > worst[0]):
                worst = (measured / limit, model.name_path(root), what, measured, limit)
    if worst:
        _, name, what, measured, limit = worst
        return Result("root_transform", FAIL,
                      f"root node {name!r} has {what} {measured:.5g}, limit {limit:.5g}")
    return Result("root_transform", PASS, f"{len(model.roots)} root node(s) at identity")


def rule_dimensions(model: Model, profile: dict, asset: dict) -> Result:
    limits = {**conf(profile, "dimensions"), **conf(asset, "dimensions")}
    box = model.bounds()
    if box is None:
        return Result("dimensions", SKIP, "no POSITION bounds in the file")
    lo, hi = box
    size = tuple(hi[a] - lo[a] for a in range(3))
    shown = " x ".join(f"{v:.4g}" for v in size)
    largest, smallest = max(size), min(size)
    if "max_extent" in limits and largest > limits["max_extent"]:
        return Result("dimensions", FAIL,
                      f"bbox {shown} m, largest extent {largest:.4g} over limit {limits['max_extent']:.4g}")
    if "min_extent" in limits and smallest < limits["min_extent"]:
        return Result("dimensions", FAIL,
                      f"bbox {shown} m, smallest extent {smallest:.4g} under limit {limits['min_extent']:.4g}")
    return Result("dimensions", PASS, f"bbox {shown} m")


def rule_pivot(model: Model, profile: dict, asset: dict) -> Result:
    limits = {**conf(profile, "dimensions"), **conf(asset, "dimensions")}
    pivot = limits.get("pivot")
    if not pivot:
        return Result("pivot", SKIP, "profile declares no pivot convention")
    box = model.bounds()
    if box is None:
        return Result("pivot", SKIP, "no POSITION bounds in the file")
    lo, hi = box
    tolerance = limits.get("max_pivot_offset", 1e-3)
    if pivot == "center":
        want = (0.0, 0.0, 0.0)
        have = tuple((lo[a] + hi[a]) / 2.0 for a in range(3))
    elif pivot == "ground":
        # Up is +Y by the orientation section; a ground pivot sits the asset on y=0
        # with x and z centred.
        want = (0.0, 0.0, 0.0)
        have = ((lo[0] + hi[0]) / 2.0, lo[1], (lo[2] + hi[2]) / 2.0)
    else:
        raise Problem(f"profile dimensions.pivot: unknown convention {pivot!r}")
    offset = max(abs(have[a] - want[a]) for a in range(3))
    where = ", ".join(f"{v:.4g}" for v in have)
    if offset > tolerance:
        return Result("pivot", FAIL,
                      f"{pivot} pivot at ({where}), off by {offset:.4g} m, tolerance {tolerance:.4g}")
    return Result("pivot", PASS, f"{pivot} pivot at ({where})")


def rule_node_scale(model: Model, profile: dict, _asset: dict) -> Result:
    limits = conf(profile, "node_scale")
    tolerance = limits.get("max_deviation", 1e-4)
    uniform_ok = limits.get("allow_uniform", False)
    worst = None
    for i, _node in enumerate(model.nodes):
        if model.world[i] is None:
            continue
        s = scale_of(model.world[i])
        spread = max(s) - min(s)
        deviation = max(abs(v - 1.0) for v in s)
        measured = spread if uniform_ok else deviation
        if measured > tolerance and (worst is None or measured > worst[0]):
            worst = (measured, model.name_path(i), s)
    if worst:
        measured, name, s = worst
        kind = "non-uniform" if uniform_ok else "non-unit"
        shown = ", ".join(f"{v:.4g}" for v in s)
        return Result("node_scale", FAIL,
                      f"node {name!r} has {kind} world scale ({shown}): {measured:.4g} over tolerance {tolerance:.4g}")
    return Result("node_scale", PASS, f"{len(model.nodes)} node(s) at unit scale")


def rule_triangle_budget(model: Model, profile: dict, asset: dict) -> Result:
    limits = {**conf(profile, "triangles"), **conf(asset, "triangles")}
    budget = limits.get("max")
    if budget is None:
        return Result("triangle_budget", SKIP, "profile sets no triangle budget")
    total = 0
    worst = (0, "")
    for index, mesh, order, prim in model.primitives():
        count = model.triangle_count(prim)
        total += count
        if count > worst[0]:
            worst = (count, f"{mesh.get('name') or model.name_path(index)}[{order}]")
    if total > budget:
        return Result("triangle_budget", FAIL,
                      f"{total} triangles, budget {budget} (largest primitive {worst[1]}: {worst[0]})")
    return Result("triangle_budget", PASS, f"{total} triangles, budget {budget}")


def rule_material_count(model: Model, profile: dict, asset: dict) -> Result:
    limits = {**conf(profile, "materials"), **conf(asset, "materials")}
    budget = limits.get("max")
    if budget is None:
        return Result("material_count", SKIP, "profile sets no material budget")
    count = len(model.doc.get("materials", []))
    if count > budget:
        names = ", ".join(m.get("name", "<unnamed>") for m in model.doc["materials"])
        return Result("material_count", FAIL, f"{count} materials, limit {budget} ({names})")
    return Result("material_count", PASS, f"{count} materials, limit {budget}")


def uv_sets(model: Model):
    """(node index, mesh, primitive order, primitive, uv list) for every primitive
    carrying TEXCOORD_0."""
    for index, mesh, order, prim in model.primitives():
        attr = prim.get("attributes", {})
        if "TEXCOORD_0" in attr:
            yield index, mesh, order, prim, model.accessor(attr["TEXCOORD_0"])


def rule_uv_present(model: Model, profile: dict, asset: dict) -> Result:
    limits = {**conf(profile, "uvs"), **conf(asset, "uvs")}
    with_uv = [p for p in model.primitives() if "TEXCOORD_0" in p[3].get("attributes", {})]
    total = list(model.primitives())
    if not limits.get("required", False):
        if with_uv:
            return Result("uv_present", PASS, f"{len(with_uv)}/{len(total)} primitives carry TEXCOORD_0")
        return Result("uv_present", SKIP,
                      "no TEXCOORD_0 and the profile does not require UVs (untextured class)")
    if len(with_uv) < len(total):
        missing = [f"{m.get('name') or model.name_path(i)}[{o}]"
                   for i, m, o, prim in total if "TEXCOORD_0" not in prim.get("attributes", {})]
        return Result("uv_present", FAIL,
                      f"{len(total) - len(with_uv)}/{len(total)} primitives lack TEXCOORD_0: {', '.join(missing)}")
    return Result("uv_present", PASS, f"all {len(total)} primitives carry TEXCOORD_0")


def rule_uv_range(model: Model, profile: dict, asset: dict) -> Result:
    limits = {**conf(profile, "uvs"), **conf(asset, "uvs")}
    lo_limit = limits.get("min", 0.0)
    hi_limit = limits.get("max", 1.0)
    tolerance = limits.get("tolerance", 1e-4)
    seen = False
    worst = None
    for index, mesh, order, _prim, uvs in uv_sets(model):
        seen = True
        for u, v in uvs:
            for value in (u, v):
                excess = max(lo_limit - value, value - hi_limit)
                if excess > tolerance and (worst is None or excess > worst[0]):
                    worst = (excess, value, f"{mesh.get('name') or model.name_path(index)}[{order}]")
    if not seen:
        return Result("uv_range", SKIP, "no TEXCOORD_0 to test")
    if worst:
        _, value, where = worst
        return Result("uv_range", FAIL,
                      f"UV {value:.5g} outside [{lo_limit:g}, {hi_limit:g}] in {where}")
    return Result("uv_range", PASS, f"all UVs within [{lo_limit:g}, {hi_limit:g}]")


def signed_uv_area(a, b, c) -> float:
    return 0.5 * ((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]))


def rule_uv_inverted(model: Model, profile: dict, asset: dict) -> Result:
    """glTF puts the UV origin at the top left, so v grows downward, and front
    faces wind counter-clockwise in 3D. A face mapped without mirroring therefore
    traces a negative signed area in raw UV coordinates; a positive one is
    mirrored, which flips normal maps and text.

    Judging each triangle against the file's own dominant winding was rejected:
    it cannot fail for a wholly mirrored asset, which is the case worth catching.
    """
    limits = {**conf(profile, "uvs"), **conf(asset, "uvs")}
    allowed = limits.get("max_inverted_fraction")
    if allowed is None:
        return Result("uv_inverted", SKIP, "profile sets no inverted-UV limit")
    total = 0
    inverted = 0
    example = ""
    for index, mesh, order, prim, uvs in uv_sets(model):
        for tri in model.triangles_of(prim):
            area = signed_uv_area(uvs[tri[0]], uvs[tri[1]], uvs[tri[2]])
            if area == 0.0:
                continue
            total += 1
            if area > 0.0:
                inverted += 1
                example = example or f"{mesh.get('name') or model.name_path(index)}[{order}] tri {tri}"
    if total == 0:
        return Result("uv_inverted", SKIP, "no UV-mapped triangles to test")
    fraction = inverted / total
    if fraction > allowed:
        return Result("uv_inverted", FAIL,
                      f"{inverted}/{total} triangles mirrored ({fraction:.3f}), "
                      f"limit {allowed:.3f} (first: {example})")
    return Result("uv_inverted", PASS, f"{inverted}/{total} triangles mirrored, limit {allowed:.3f}")


def triangles_overlap(p, q) -> bool:
    """Separating-axis test in UV space. Intervals that merely touch count as
    separated, so triangles sharing an edge or a vertex are not an overlap."""
    for tri in (p, q):
        for i in range(3):
            ax, ay = tri[i]
            bx, by = tri[(i + 1) % 3]
            nx, ny = -(by - ay), bx - ax
            if nx == 0.0 and ny == 0.0:
                continue
            pa = [nx * v[0] + ny * v[1] for v in p]
            qa = [nx * v[0] + ny * v[1] for v in q]
            if min(pa) >= max(qa) or min(qa) >= max(pa):
                return False
    return True


def rule_uv_overlap(model: Model, profile: dict, asset: dict) -> Result:
    """Exact pairwise overlap, with a uniform grid so the usual case is linear in
    triangles rather than quadratic. Dense meshes are refused by the profile's
    `overlap_triangle_limit` instead of being allowed to run for minutes, which is
    the same cost the Khronos auditor documents for this check.
    """
    limits = {**conf(profile, "uvs"), **conf(asset, "uvs")}
    allowed = limits.get("max_overlapping_fraction")
    if allowed is None:
        return Result("uv_overlap", SKIP, "profile sets no UV overlap limit")
    cap = limits.get("overlap_triangle_limit", 200000)

    tris: list[tuple[tuple, tuple, tuple]] = []
    labels: list[str] = []
    for index, mesh, order, prim, uvs in uv_sets(model):
        where = f"{mesh.get('name') or model.name_path(index)}[{order}]"
        for tri in model.triangles_of(prim):
            corners = (uvs[tri[0]][:2], uvs[tri[1]][:2], uvs[tri[2]][:2])
            if signed_uv_area(*corners) == 0.0:
                continue
            tris.append(corners)
            labels.append(f"{where} tri {tri}")
    if not tris:
        return Result("uv_overlap", SKIP, "no UV-mapped triangles to test")
    if len(tris) > cap:
        return Result("uv_overlap", SKIP,
                      f"{len(tris)} triangles over the profile's overlap_triangle_limit {cap}")

    boxes = [(min(c[0] for c in t), min(c[1] for c in t),
              max(c[0] for c in t), max(c[1] for c in t)) for t in tris]
    mean_side = sum((b[2] - b[0]) + (b[3] - b[1]) for b in boxes) / (2 * len(boxes))
    cell = max(mean_side, 1e-6)
    grid: dict[tuple[int, int], list[int]] = {}
    overlapping: set[int] = set()
    example = ""
    for i, box in enumerate(boxes):
        keys = [
            (gx, gy)
            for gx in range(int(math.floor(box[0] / cell)), int(math.floor(box[2] / cell)) + 1)
            for gy in range(int(math.floor(box[1] / cell)), int(math.floor(box[3] / cell)) + 1)
        ]
        candidates = {j for key in keys for j in grid.get(key, ())}
        for j in candidates:
            other = boxes[j]
            if box[0] >= other[2] or other[0] >= box[2] or box[1] >= other[3] or other[1] >= box[3]:
                continue
            if triangles_overlap(tris[i], tris[j]):
                overlapping.add(i)
                overlapping.add(j)
                example = example or f"{labels[i]} over {labels[j]}"
        for key in keys:
            grid.setdefault(key, []).append(i)

    fraction = len(overlapping) / len(tris)
    if fraction > allowed:
        return Result("uv_overlap", FAIL,
                      f"{len(overlapping)}/{len(tris)} triangles overlap in UV space "
                      f"({fraction:.3f}), limit {allowed:.3f} (first: {example})")
    return Result("uv_overlap", PASS,
                  f"{len(overlapping)}/{len(tris)} triangles overlap, limit {allowed:.3f}")


def rule_texel_density(model: Model, profile: dict, asset: dict) -> Result:
    """Texels per metre at the profile's declared texture size: an asset whose UV
    shells are half the size of its neighbour's reads as half the resolution, and
    nothing else in the file records that."""
    limits = {**conf(profile, "uvs"), **conf(asset, "uvs")}
    lo_limit = limits.get("texel_density_min")
    hi_limit = limits.get("texel_density_max")
    size = limits.get("texture_size")
    if lo_limit is None and hi_limit is None:
        return Result("texel_density", SKIP, "profile sets no texel density range")
    if size is None:
        raise Problem("profile uvs: texel_density limits need a texture_size")
    worst = None
    measured_any = False
    for index, mesh, order, prim, uvs in uv_sets(model):
        positions = model.accessor(prim["attributes"]["POSITION"])
        world = model.world[index]
        uv_area = 0.0
        surface = 0.0
        for tri in model.triangles_of(prim):
            uv_area += abs(signed_uv_area(uvs[tri[0]], uvs[tri[1]], uvs[tri[2]]))
            a, b, c = (mat_point(world, positions[i][:3]) for i in tri)
            ab = tuple(b[k] - a[k] for k in range(3))
            ac = tuple(c[k] - a[k] for k in range(3))
            cross = (ab[1] * ac[2] - ab[2] * ac[1],
                     ab[2] * ac[0] - ab[0] * ac[2],
                     ab[0] * ac[1] - ab[1] * ac[0])
            surface += 0.5 * norm(cross)
        if uv_area <= 0.0 or surface <= 0.0:
            continue
        measured_any = True
        density = size * math.sqrt(uv_area / surface)
        where = f"{mesh.get('name') or model.name_path(index)}[{order}]"
        excess = max((lo_limit - density) if lo_limit is not None else -math.inf,
                     (density - hi_limit) if hi_limit is not None else -math.inf)
        if excess > 0 and (worst is None or excess > worst[0]):
            worst = (excess, density, where)
    if not measured_any:
        return Result("texel_density", SKIP, "no UV-mapped surface area to measure")
    if worst:
        _, density, where = worst
        span = f"[{lo_limit if lo_limit is not None else '-'}, {hi_limit if hi_limit is not None else '-'}]"
        return Result("texel_density", FAIL,
                      f"{where} at {density:.1f} texels/m on a {size}px texture, allowed {span}")
    return Result("texel_density", PASS, f"within [{lo_limit}, {hi_limit}] texels/m at {size}px")


def rule_node_names(model: Model, profile: dict, _asset: dict) -> Result:
    """Bevy's glTF loader turns node names into `Name` components, and animation
    binds by the name path. A node whose name the exporter mangled (`Cube.001`) or
    that is nameless binds to nothing, silently."""
    limits = conf(profile, "nodes")
    pattern = limits.get("name_pattern")
    if not pattern:
        return Result("node_names", SKIP, "profile sets no node name pattern")
    regex = re.compile(pattern)
    bad = []
    seen: dict[str, int] = {}
    duplicates = []
    for i, node in enumerate(model.nodes):
        if model.world[i] is None:
            continue
        name = node.get("name")
        if not name or not regex.match(name):
            bad.append(f"{name!r} (node {i})")
            continue
        path = model.name_path(i)
        if path in seen:
            duplicates.append(path)
        seen[path] = i
    if bad:
        return Result("node_names", FAIL,
                      f"{len(bad)} node name(s) fail {pattern}: {', '.join(bad[:4])}")
    if duplicates:
        return Result("node_names", FAIL,
                      f"{len(duplicates)} duplicate name path(s), which make an animation target "
                      f"ambiguous: {', '.join(duplicates[:4])}")
    return Result("node_names", PASS, f"{len(seen)} node name(s) match {pattern}")


def socket_nodes(model: Model, prefix: str):
    for i, node in enumerate(model.nodes):
        if model.world[i] is not None and (node.get("name") or "").startswith(prefix):
            yield i, node["name"]


def rule_sockets(model: Model, profile: dict, asset: dict) -> Result:
    """The socket contract from docs/decisions/2026-12-24-blender-greybox-assets.md:
    attachment points are empties named Socket_<name>, read via Gltf.named_nodes."""
    limits = conf(profile, "sockets")
    prefix = limits.get("prefix")
    if not prefix:
        return Result("sockets", SKIP, "profile declares no socket prefix")
    found = list(socket_nodes(model, prefix))
    pattern = limits.get("name_pattern")
    if pattern:
        regex = re.compile(pattern)
        bad = [name for _i, name in found if not regex.match(name)]
        if bad:
            return Result("sockets", FAIL, f"socket name(s) fail {pattern}: {', '.join(bad)}")
    carrying = [name for i, name in found if "mesh" in model.nodes[i]]
    if carrying:
        return Result("sockets", FAIL,
                      f"socket node(s) carry geometry instead of being empties: {', '.join(carrying)}")
    cap = limits.get("max")
    if cap is not None and len(found) > cap:
        return Result("sockets", FAIL, f"{len(found)} sockets, limit {cap}")
    required = asset.get("required_sockets")
    if required is not None:
        names = {name for _i, name in found}
        missing = [f"{prefix}{n}" for n in required if f"{prefix}{n}" not in names]
        if missing:
            return Result("sockets", FAIL,
                          f"missing required socket(s): {', '.join(missing)} (have: "
                          f"{', '.join(sorted(names)) or 'none'})")
    if not found:
        return Result("sockets", SKIP, f"no {prefix}* nodes and the asset requires none")
    return Result("sockets", PASS, f"{len(found)} socket(s): {', '.join(sorted(n for _i, n in found))}")


def rule_socket_orientation(model: Model, profile: dict, _asset: dict) -> Result:
    """A socket's position survives any axis convention; its forward vector does
    not, and glTF and Bevy disagree about forward (glTF +Z, Bevy -Z). The profile
    therefore declares which local axis points out of the asset, and the check is
    that it does: a socket's out axis must not point back into the body.
    """
    orientation = conf(profile, "orientation")
    axis_name = orientation.get("socket_out_axis")
    prefix = conf(profile, "sockets").get("prefix")
    if not axis_name or not prefix:
        return Result("socket_orientation", SKIP, "profile declares no socket out axis")
    axes = {"+X": (1.0, 0.0, 0.0), "-X": (-1.0, 0.0, 0.0), "+Y": (0.0, 1.0, 0.0),
            "-Y": (0.0, -1.0, 0.0), "+Z": (0.0, 0.0, 1.0), "-Z": (0.0, 0.0, -1.0)}
    if axis_name not in axes:
        raise Problem(f"profile orientation.socket_out_axis: unknown axis {axis_name!r}")
    local = axes[axis_name]
    min_cos = orientation.get("min_outward_cos", 0.0)
    box = model.bounds()
    if box is None:
        return Result("socket_orientation", SKIP, "no geometry to measure an outward direction against")
    centre = tuple((box[0][a] + box[1][a]) / 2.0 for a in range(3))

    tested = 0
    worst = None
    tightest = (2.0, "")
    for i, name in socket_nodes(model, prefix):
        world = model.world[i]
        out = mat_direction(world, local)
        length = norm(out)
        position = tuple(world[r][3] for r in range(3))
        away = tuple(position[a] - centre[a] for a in range(3))
        reach = norm(away)
        if length == 0.0 or reach < 1e-6:
            continue
        tested += 1
        cosine = sum(out[a] * away[a] for a in range(3)) / (length * reach)
        tightest = min(tightest, (cosine, name))
        if cosine < min_cos and (worst is None or cosine < worst[0]):
            worst = (cosine, name)
    if tested == 0:
        return Result("socket_orientation", SKIP, "no socket offset from the asset centre")
    if worst:
        cosine, name = worst
        return Result("socket_orientation", FAIL,
                      f"socket {name!r} local {axis_name} points inward: cos {cosine:.3f} "
                      f"to its own offset, minimum {min_cos:.3f}")
    return Result("socket_orientation", PASS,
                  f"{tested} socket(s) with local {axis_name} pointing outward; tightest is "
                  f"{tightest[1]!r} at cos {tightest[0]:.3f}, minimum {min_cos:.3f}")


def rule_required_nodes(model: Model, _profile: dict, asset: dict) -> Result:
    required = asset.get("required_nodes")
    if not required:
        return Result("required_nodes", SKIP, "the profile declares no node manifest for this asset")
    present = {node.get("name") for i, node in enumerate(model.nodes) if model.world[i] is not None}
    missing = [name for name in required if name not in present]
    if missing:
        return Result("required_nodes", FAIL,
                      f"{len(missing)} manifest node(s) absent: {', '.join(missing)}")
    return Result("required_nodes", PASS, f"all {len(required)} manifest node(s) present")


def rule_animation_targets(model: Model, profile: dict, asset: dict) -> Result:
    """Bevy computes AnimationTargetId from the node name path, so a bone renamed
    after export binds to nothing and reports no error at all: a rest pose and
    silence. The asset's declared bone manifest is what turns that into a failure.
    """
    animations = model.doc.get("animations", [])
    manifest = asset.get("animated_nodes")
    limits = conf(profile, "animations")
    if not animations:
        if limits.get("required", False) or manifest:
            return Result("animation_targets", FAIL,
                          "no animations, but the profile declares an animated node manifest")
        return Result("animation_targets", SKIP, "file carries no animations")
    pattern = conf(profile, "nodes").get("name_pattern")
    regex = re.compile(pattern) if pattern else None

    targeted: dict[str, str] = {}
    for animation in animations:
        label = animation.get("name", "<unnamed>")
        for channel in animation.get("channels", []):
            node = channel.get("target", {}).get("node")
            if node is None or node >= len(model.nodes):
                return Result("animation_targets", FAIL,
                              f"animation {label!r} targets missing node index {node}")
            name = model.nodes[node].get("name")
            if not name or (regex and not regex.match(name)):
                return Result("animation_targets", FAIL,
                              f"animation {label!r} targets node {node} named {name!r}, which "
                              f"Bevy cannot bind by name")
            targeted.setdefault(name, label)
    if manifest is not None:
        unknown = sorted(n for n in targeted if n not in manifest)
        if unknown:
            return Result("animation_targets", FAIL,
                          f"{len(unknown)} animated node(s) outside the manifest, so the clip binds "
                          f"to nothing: {', '.join(unknown)} (manifest: {', '.join(manifest)})")
        unbound = [n for n in manifest if n not in targeted]
        if unbound:
            return Result("animation_targets", FAIL,
                          f"{len(unbound)} manifest node(s) never animated: {', '.join(unbound)}")
    return Result("animation_targets", PASS,
                  f"{len(animations)} animation(s) bind {len(targeted)} named node(s)")


RULES = (
    rule_root_transform,
    rule_dimensions,
    rule_pivot,
    rule_node_scale,
    rule_triangle_budget,
    rule_material_count,
    rule_uv_present,
    rule_uv_range,
    rule_uv_inverted,
    rule_uv_overlap,
    rule_texel_density,
    rule_node_names,
    rule_sockets,
    rule_socket_orientation,
    rule_required_nodes,
    rule_animation_targets,
)


# ------------------------------------------------------------------- reporting


def load_profile(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Problem(f"no such profile: {path}")
    except json.JSONDecodeError as exc:
        raise Problem(f"{path}: invalid JSON: {exc}")
    if raw.get("schema") != "art-profile/1":
        raise Problem(f"{path}: schema {raw.get('schema')!r}, expected 'art-profile/1'")
    known = {f.__name__[len("rule_"):] for f in RULES}
    for rule in raw.get("disabled", []):
        if rule not in known:
            raise Problem(f"{path}: disables unknown rule {rule!r}")
    return raw


def audit(path: Path, profile: dict) -> list[Result]:
    model = Model(path)
    asset = {k: v for k, v in profile.get("assets", {}).get(path.stem, {}).items()
             if not k.startswith("_")}
    disabled = set(profile.get("disabled", []))
    results = []
    for rule in RULES:
        name = rule.__name__[len("rule_"):]
        if name in disabled:
            results.append(Result(name, SKIP, "disabled by the profile"))
            continue
        results.append(rule(model, profile, asset))
    return results


def report(path: Path, results: list[Result], stream) -> None:
    for result in results:
        mark = {PASS: "pass", FAIL: "FAIL", SKIP: "----"}[result.status]
        print(f"{mark} {result.rule}: {result.message}", file=stream)
    counts = {status: sum(1 for r in results if r.status == status) for status in (PASS, FAIL, SKIP)}
    verdict = "FAIL" if counts[FAIL] else "ok"
    print(f"{verdict} {path}: {counts[PASS]} passed, {counts[FAIL]} failed, "
          f"{counts[SKIP]} not tested", file=stream)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Check a .glb against a checked-in art profile.",
        epilog="Exit 1 means a rule failed; exit 2 means a file or profile could not be read.")
    parser.add_argument("files", nargs="+", metavar="file.glb", type=Path)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE,
                        help=f"profile to check against (default: {DEFAULT_PROFILE.name})")
    parser.add_argument("--json", action="store_true", help="emit results as JSON on stdout")
    args = parser.parse_args(argv)

    profile = load_profile(args.profile)
    failed = False
    payload = []
    for path in args.files:
        results = audit(path, profile)
        failed = failed or any(r.status == FAIL for r in results)
        if args.json:
            payload.append({"file": str(path), "profile": profile.get("name", args.profile.stem),
                            "results": [{"rule": r.rule, "status": r.status, "detail": r.message}
                                        for r in results]})
        else:
            report(path, results, sys.stdout)
    if args.json:
        json.dump(payload, sys.stdout, indent=2)
        print()
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as exc:
        print(f"audit.py: {exc}", file=sys.stderr)
        sys.exit(2)
