"""Shared helpers for showcase cases — runs inside blender_run(kind="headless").

A case script uses the blender-modeling runtime for hero geometry + materials + audit
(geo / sweep / material / audit), then runs mgkit ops for motion-graphics treatment
(particles / plexus / lines / carousel / camera / DOF) and renders stills via mgkit.render.
"""
import hashlib
import json
import math
import os
import struct
import sys
import time

import bpy
from mathutils import Vector

CASE_ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(CASE_ROOT, "..", ".."))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from dsh_blender_runtime.kernel import kit  # noqa: E402
from mgkit import core, render  # noqa: E402
from mgkit.ops import load_ops  # noqa: E402


# --------------------------------------------------------------------------- APIs
def api(addr):
    return kit.api(addr)


def geo():
    return api("geometry.geo")


def mat():
    return api("render.material")


def sweep():
    return api("geometry.sweep")


def audit():
    return api("workflow.audit")


# --------------------------------------------------------------------------- scene
def reset_scene():
    """Empty factory scene + register all mgkit ops (call once at script start)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    load_ops()
    return bpy.context.scene


def build_material(name, preset, **params):
    r = mat()("build", {"name": name, "preset": preset, "params": params})
    if not r.get("ok"):
        raise RuntimeError("material_build failed: %r" % (r,))
    return r


def apply_material(name, objects):
    if isinstance(objects, str):
        objects = [objects]
    r = mat()("apply", {"material": name, "objects": list(objects), "replace": True})
    bad = [o for o in r.get("objects", []) if not o.get("ok")]
    if bad:
        raise RuntimeError("material_apply failed: %r" % (bad,))
    return r


def look_at(obj, target=(0.0, 0.0, 0.0)):
    direction = Vector(target) - obj.location
    if direction.length > 1e-8:
        obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return obj


def add_area(name, loc, target, power=800.0, size=4.0, color=(1.0, 1.0, 1.0)):
    data = bpy.data.lights.new(name, type="AREA")
    data.energy = float(power)
    data.size = float(size)
    data.color = color
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = loc
    look_at(obj, target)
    return obj


def add_spot(name, loc, target, power=1200.0, size=0.6, color=(1.0, 1.0, 1.0), spot_size=45.0, blend=0.4):
    data = bpy.data.lights.new(name, type="SPOT")
    data.energy = float(power)
    data.color = color
    data.spot_size = math.radians(spot_size)
    data.spot_blend = blend
    data.shadow_soft_size = size
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = loc
    look_at(obj, target)
    return obj


def add_world(color=(0.008, 0.010, 0.018), strength=0.35):
    world = bpy.data.worlds.get("Case_World") or bpy.data.worlds.new("Case_World")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs[0].default_value = (float(color[0]), float(color[1]), float(color[2]), 1.0)
        bg.inputs[1].default_value = float(strength)
    bpy.context.scene.world = world
    return world


def add_plane(name, xr, yr, z=0.0, material=None):
    """Simple ground/backdrop plane via bpy (audit-friendly single quad)."""
    me = bpy.data.meshes.new(name)
    verts = [(xr[0], yr[0], z), (xr[1], yr[0], z), (xr[1], yr[1], z), (xr[0], yr[1], z)]
    me.from_pydata(verts, [], [(0, 1, 2, 3)])
    me.update()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    if material is not None:
        obj.data.materials.append(bpy.data.materials[material])
    return obj


# --------------------------------------------------------------------------- mgkit
def run_mgkit(steps, options=None):
    """Run mgkit ops in the current scene. steps=[{"op": ..., "params": {...}}, ...]."""
    opts = {
        "seed": 0, "fps": 30, "frames": [1, 150], "resolution": [1280, 720],
        "engine": "eevee", "samples": 32, "glare": True,
        "view_transform": "AgX", "transparent": False,
    }
    opts.update(options or {})
    sc = bpy.context.scene
    sc.render.fps = int(opts["fps"])
    sc.frame_start, sc.frame_end = int(opts["frames"][0]), int(opts["frames"][1])
    sc.frame_set(int(opts["frames"][0]))
    rt = core.Runtime(opts)
    results = []
    for step in steps:
        spec = core.get_op(step["op"])
        params = core.resolve_params(spec, step.get("params") or {})
        t0 = time.time()
        summary = spec.fn(rt, **params) or {}
        results.append({"op": step["op"], "params": params, "summary": summary,
                        "seconds": round(time.time() - t0, 2)})
    return results


def render_stills(path_template, frames, **options):
    """Render PNG stills through mgkit.render (EEVEE + compositor bloom by default)."""
    sc = bpy.context.scene
    opts = {"engine": "eevee", "samples": 32, "resolution": [1280, 720],
            "glare": True, "view_transform": "AgX", "transparent": False}
    opts.update(options)
    return render.render_frames(sc, path_template, frames, **opts)


# --------------------------------------------------------------------------- audit / manifest
def audit_objects(objects, **kw):
    """blender-modeling audit_mesh receipt for the modeled hero objects."""
    return audit()("mesh", {"objects": list(objects), **kw})


def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _png_size(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return list(struct.unpack(">II", head[16:24]))


def finish(case_dir, case_name, ops, modeled, audit_receipt=None, renders=None,
           notes="", save_blend=True, extra=None):
    """Save case.blend + case.json manifest; returns the manifest dict."""
    os.makedirs(case_dir, exist_ok=True)
    sc = bpy.context.scene
    manifest = {
        "case": case_name,
        "title": (extra or {}).get("title", case_name),
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "blender": bpy.app.version_string,
        "units": {"system": sc.unit_settings.system, "scale_length": sc.unit_settings.scale_length},
        "modeled_objects": list(modeled),
        "mgkit_ops": [{"op": r["op"], "params": r["params"], "summary": r["summary"]} for r in ops],
        "scene": {
            "fps": sc.render.fps,
            "frame_start": sc.frame_start,
            "frame_end": sc.frame_end,
            "objects": len(sc.objects),
            "collections": sorted(c.name for c in bpy.data.collections),
        },
        "notes": notes,
    }
    if audit_receipt is not None:
        keep = {k: audit_receipt.get(k) for k in ("ok", "verdict", "state", "summary", "top_defects", "failures", "warnings") if k in audit_receipt}
        manifest["audit_mesh"] = keep
    blend = os.path.join(case_dir, "case.blend")
    if save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=blend, check_existing=False)
        manifest["blend"] = {"path": os.path.relpath(blend, REPO).replace("\\", "/"), "md5": _md5(blend), "bytes": os.path.getsize(blend)}
    files = []
    for path in renders or []:
        if not os.path.exists(path):
            continue
        files.append({
            "path": os.path.relpath(path, REPO).replace("\\", "/"),
            "md5": _md5(path),
            "bytes": os.path.getsize(path),
            "size": _png_size(path),
        })
    manifest["renders"] = files
    if extra:
        for k, v in extra.items():
            if k not in ("title",):
                manifest[k] = v
    out = os.path.join(case_dir, "case.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    print("CASE_DONE", json.dumps({"case": case_name, "renders": len(files), "manifest": out}, ensure_ascii=False))
    return manifest
