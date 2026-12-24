#!/usr/bin/env python3
"""Generate greybox placeholder meshes from a JSON kit spec. Runs INSIDE Blender.

    scripts/art/blender.sh scripts/art/greybox.py -- --spec kit.json --out assets/greybox
    scripts/art/blender.sh scripts/art/greybox.py -- --spec kit.json --out x --list

One `.glb` per part. Attachment points are exported as empty nodes named
`Socket_<name>` parented to the part, so Bevy reads them straight out of
`Gltf.named_nodes` and no table in game data has to be kept in step with the art.

Spec coordinates are glTF/Bevy space (right-handed, +Y up, -Z forward), not
Blender's Z-up: whoever writes the spec is reading Bevy transforms, so the one
conversion lives here. Meshes are built from plain maths rather than
`bpy.ops.mesh.primitive_*` because the operators read scene context (cursor,
units, last-used settings) that a spec cannot pin down.

Nothing here uses randomness or time, so the same spec yields byte-identical
`.glb` files; `assets/*.glb` is gitignored and regenerated, never committed.
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

MARKER = "GREYBOX ok"

# Spec (glTF, Y-up) -> Blender (Z-up). Its own inverse-transpose is what the
# exporter applies with export_yup=True, so values survive the round trip.
G2B = Matrix(((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))

PRIMITIVES = ("box", "cylinder", "sphere", "capsule")
DEFAULT_SEGMENTS = 16
DEFAULT_RINGS = 8


class SpecError(Exception):
    pass


def _fields(obj, path):
    """Spec keys starting with `_` are comments; everything else must be known."""
    if not isinstance(obj, dict):
        raise SpecError(f"{path}: expected an object, got {type(obj).__name__}")
    return {k: v for k, v in obj.items() if not k.startswith("_")}


def _name(value, path):
    if not isinstance(value, str) or not value:
        raise SpecError(f"{path}: name must be a non-empty string")
    # Node names become glTF node names and (for parts) file names.
    if not all(c.isalnum() or c in "_-" for c in value):
        raise SpecError(f"{path}: name {value!r} must be [A-Za-z0-9_-]+")
    return value


def _num(value, path):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SpecError(f"{path}: expected a number, got {value!r}")
    return float(value)


def _vec3(value, path, default=None):
    if value is None:
        if default is None:
            raise SpecError(f"{path}: required")
        return list(default)
    if not isinstance(value, list) or len(value) != 3:
        raise SpecError(f"{path}: expected [x, y, z]")
    return [_num(v, f"{path}[{i}]") for i, v in enumerate(value)]


def _positive(value, path):
    n = _num(value, path)
    if n <= 0:
        raise SpecError(f"{path}: must be > 0, got {n}")
    return n


def _take(fields, key, path, required=True, default=None):
    if key in fields:
        return fields.pop(key)
    if required:
        raise SpecError(f"{path}: missing {key!r}")
    return default


def _reject_leftovers(fields, path):
    if fields:
        raise SpecError(f"{path}: unknown key(s): {', '.join(sorted(fields))}")


def parse_spec(raw, path):
    fields = _fields(raw, path)
    schema = _take(fields, "schema", path)
    if schema != "greybox/1":
        raise SpecError(f"{path}: schema must be 'greybox/1', got {schema!r}")
    parts_raw = _take(fields, "parts", path)
    _reject_leftovers(fields, path)
    if not isinstance(parts_raw, list) or not parts_raw:
        raise SpecError(f"{path}: 'parts' must be a non-empty list")

    parts, seen = [], set()
    for i, part_raw in enumerate(parts_raw):
        part = parse_part(part_raw, f"{path}: parts[{i}]")
        if part["name"] in seen:
            raise SpecError(f"{path}: duplicate part name {part['name']!r}")
        seen.add(part["name"])
        parts.append(part)
    return parts


def parse_part(raw, path):
    fields = _fields(raw, path)
    name = _name(_take(fields, "name", path), path)
    path = f"{path} ({name})"
    primitive = _take(fields, "primitive", path)
    if primitive not in PRIMITIVES:
        raise SpecError(f"{path}: primitive must be one of {', '.join(PRIMITIVES)}")

    part = {"name": name, "primitive": primitive}
    if primitive == "box":
        part["size"] = [_positive(v, f"{path}: size") for v in _vec3(_take(fields, "size", path), f"{path}: size")]
    else:
        part["radius"] = _positive(_take(fields, "radius", path), f"{path}: radius")
        part["segments"] = int(_positive(_take(fields, "segments", path, required=False, default=DEFAULT_SEGMENTS), f"{path}: segments"))
        if part["segments"] < 3:
            raise SpecError(f"{path}: segments must be >= 3")
        if primitive in ("cylinder", "capsule"):
            part["height"] = _positive(_take(fields, "height", path), f"{path}: height")
        if primitive in ("sphere", "capsule"):
            rings = int(_positive(_take(fields, "rings", path, required=False, default=DEFAULT_RINGS), f"{path}: rings"))
            if rings < 2 or rings % 2:
                raise SpecError(f"{path}: rings must be an even number >= 2")
            part["rings"] = rings
        if primitive == "capsule" and part["height"] <= 2 * part["radius"]:
            raise SpecError(f"{path}: capsule height ({part['height']}) must exceed 2*radius ({2 * part['radius']})")

    # Linear RGB, straight into baseColorFactor; greybox art gets a flat tint,
    # not authored PBR.
    part["color"] = _vec3(_take(fields, "color", path, required=False), f"{path}: color", default=(0.5, 0.5, 0.5))
    sockets_raw = _take(fields, "sockets", path, required=False, default=[])
    _reject_leftovers(fields, path)
    if not isinstance(sockets_raw, list):
        raise SpecError(f"{path}: 'sockets' must be a list")

    sockets, seen = [], set()
    for i, socket_raw in enumerate(sockets_raw):
        socket = parse_socket(socket_raw, f"{path}: sockets[{i}]")
        if socket["name"] in seen:
            raise SpecError(f"{path}: duplicate socket name {socket['name']!r}")
        seen.add(socket["name"])
        sockets.append(socket)
    part["sockets"] = sockets
    return part


def parse_socket(raw, path):
    fields = _fields(raw, path)
    name = _name(_take(fields, "name", path), path)
    position = _vec3(_take(fields, "position", path), f"{path}: position")
    rotation = _vec3(_take(fields, "rotation", path, required=False), f"{path}: rotation", default=(0.0, 0.0, 0.0))
    _reject_leftovers(fields, f"{path} ({name})")
    return {"name": name, "position": position, "rotation": rotation}


# --- geometry ---------------------------------------------------------------
# Built in Blender's Z-up space; the height axis becomes +Y in the exported glTF.


def _lathe(rings, segments):
    """rings: (radius, z) top -> bottom. radius 0 makes a pole fan, otherwise the
    open end is closed with an n-gon cap."""
    verts, bands = [], []
    for radius, z in rings:
        if radius == 0.0:
            verts.append((0.0, 0.0, z))
            bands.append([len(verts) - 1])
            continue
        band = []
        for s in range(segments):
            angle = 2.0 * math.pi * s / segments
            verts.append((radius * math.cos(angle), radius * math.sin(angle), z))
            band.append(len(verts) - 1)
        bands.append(band)

    faces = []
    for upper, lower in zip(bands, bands[1:]):
        if len(upper) == 1:
            faces += [(upper[0], lower[s], lower[(s + 1) % segments]) for s in range(segments)]
        elif len(lower) == 1:
            faces += [(upper[s], upper[(s + 1) % segments], lower[0]) for s in range(segments)]
        else:
            faces += [
                (upper[s], upper[(s + 1) % segments], lower[(s + 1) % segments], lower[s])
                for s in range(segments)
            ]
    if len(bands[0]) > 1:
        faces.append(tuple(bands[0]))
    if len(bands[-1]) > 1:
        faces.append(tuple(reversed(bands[-1])))
    return verts, faces


def _box(size):
    # Spec size is glTF [x, y, z]; Blender's Y and Z swap roles.
    hx, hz, hy = (v / 2.0 for v in size)
    verts = [
        (-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
        (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz),
    ]
    faces = [
        (0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1),
        (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0),
    ]
    return verts, faces


def _cylinder(radius, height, segments):
    half = height / 2.0
    return _lathe([(radius, half), (radius, -half)], segments)


def _sphere(radius, segments, rings):
    descriptors = []
    for i in range(rings + 1):
        theta = math.pi * i / rings
        descriptors.append((radius * math.sin(theta), radius * math.cos(theta)))
    descriptors[0] = (0.0, radius)
    descriptors[-1] = (0.0, -radius)
    return _lathe(descriptors, segments)


def _capsule(radius, height, segments, rings):
    # Hemispherical caps separated by a cylinder; the equator ring is emitted
    # twice, at +/- the cylinder half-height, and the band between them is the
    # cylinder wall.
    offset = (height - 2.0 * radius) / 2.0
    descriptors = []
    for i in range(rings + 1):
        theta = math.pi * i / rings
        r, z = radius * math.sin(theta), radius * math.cos(theta)
        if i <= rings // 2:
            descriptors.append((r, z + offset))
        if i >= rings // 2:
            descriptors.append((r, z - offset))
    descriptors[0] = (0.0, radius + offset)
    descriptors[-1] = (0.0, -radius - offset)
    return _lathe(descriptors, segments)


def mesh_for(part):
    if part["primitive"] == "box":
        return _box(part["size"])
    if part["primitive"] == "cylinder":
        return _cylinder(part["radius"], part["height"], part["segments"])
    if part["primitive"] == "sphere":
        return _sphere(part["radius"], part["segments"], part["rings"])
    return _capsule(part["radius"], part["height"], part["segments"], part["rings"])


# --- scene ------------------------------------------------------------------


def reset_scene():
    """Drop every datablock, so part N cannot inherit geometry, a material or a
    `.001` name suffix from part N-1."""
    for collection in (bpy.data.objects, bpy.data.meshes, bpy.data.materials):
        for datablock in list(collection):
            collection.remove(datablock, do_unlink=True)


def make_material(part):
    material = bpy.data.materials.new(f"{part['name']}_mat")
    # `use_nodes` is deprecated in 5.3 and goes away in 6.0, where a new
    # material already owns a node tree; only toggle it if one is missing.
    if material.node_tree is None:
        material.use_nodes = True
    bsdf = material.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*part["color"], 1.0)
    bsdf.inputs["Roughness"].default_value = 0.9
    bsdf.inputs["Metallic"].default_value = 0.0
    return material


def build_part(part):
    verts, faces = mesh_for(part)
    mesh = bpy.data.meshes.new(f"{part['name']}_mesh")
    bm = bmesh.new()
    bm_verts = [bm.verts.new(v) for v in verts]
    for face in faces:
        bm.faces.new([bm_verts[i] for i in face])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(make_material(part))

    obj = bpy.data.objects.new(part["name"], mesh)
    bpy.context.scene.collection.objects.link(obj)

    created = [obj]
    for socket in part["sockets"]:
        empty = bpy.data.objects.new(f"Socket_{socket['name']}", None)
        empty.empty_display_type = "PLAIN_AXES"
        empty.empty_display_size = 0.1
        bpy.context.scene.collection.objects.link(empty)
        empty.parent = obj
        empty.matrix_parent_inverse = Matrix.Identity(4)
        rotation = Euler([math.radians(a) for a in socket["rotation"]], "XYZ").to_matrix()
        empty.matrix_basis = Matrix.Translation(G2B @ Vector(socket["position"])) @ (
            G2B @ rotation @ G2B.transposed()
        ).to_4x4()
        created.append(empty)
    return created


def export_part(objects, path):
    for obj in bpy.context.scene.objects:
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.export_scene.gltf(
        filepath=path,
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=True,
        # Blender custom properties would leak the machine's state into `extras`.
        export_extras=False,
        export_cameras=False,
        export_animations=False,
        export_materials="EXPORT",
        export_image_format="NONE",
        check_existing=False,
    )


# --- entry point ------------------------------------------------------------


def parse_args(argv):
    args = {"spec": None, "out": None, "list": False}
    it = iter(argv)
    for arg in it:
        if arg in ("--spec", "--out"):
            value = next(it, None)
            if value is None:
                raise SpecError(f"{arg} needs a value")
            args[arg[2:]] = value
        elif arg == "--list":
            args["list"] = True
        else:
            raise SpecError(f"unknown argument: {arg}")
    if not args["spec"]:
        raise SpecError("--spec is required")
    # --list only reports what would be built, so it needs no output directory.
    if not args["out"] and not args["list"]:
        raise SpecError("--out is required")
    return args


def main(argv):
    # The flatpak launcher starts Blender in its own prefix, so relative paths
    # are resolved against the directory scripts/art/blender.sh was invoked from.
    if os.environ.get("BLENDER_WRAPPER_CWD"):
        os.chdir(os.environ["BLENDER_WRAPPER_CWD"])
    args = parse_args(argv)
    spec_path = os.path.abspath(args["spec"])
    out_dir = os.path.abspath(args["out"]) if args["out"] else "(not writing)"
    try:
        with open(spec_path, encoding="utf-8") as handle:
            raw = json.load(handle)
    except FileNotFoundError:
        raise SpecError(f"no such spec: {spec_path}")
    except json.JSONDecodeError as exc:
        raise SpecError(f"{spec_path}: invalid JSON: {exc}")

    parts = parse_spec(raw, os.path.basename(spec_path))

    if args["list"]:
        for part in parts:
            sockets = ",".join(s["name"] for s in part["sockets"]) or "-"
            print(f"part {part['name']} {part['primitive']} sockets={sockets} -> {out_dir}/{part['name']}.glb")
    else:
        os.makedirs(out_dir, exist_ok=True)
        for part in parts:
            reset_scene()
            export_part(build_part(part), os.path.join(out_dir, f"{part['name']}.glb"))

    print(f"{MARKER} parts={len(parts)} out={out_dir}")
    return 0


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    try:
        sys.exit(main(argv))
    except SpecError as exc:
        # Blender swallows exceptions in some versions; exit explicitly.
        print(f"greybox: {exc}", file=sys.stderr)
        sys.exit(1)
