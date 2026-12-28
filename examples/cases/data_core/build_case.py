"""Data Core / 数据核心 — showcase case.

blender-modeling runtime builds the hero: a levitating 6-tier data core with emissive rings,
a glowing central axis, 3 tilted orbital rings and a low base. mgkit adds plexus network,
orbit camera move, handheld shake and DOF, then renders three stills.
"""
import math
import os
import re
import sys

import bpy
from mathutils import Euler, Matrix, Vector

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(CASE_DIR))
from _case_lib import *  # noqa: E402

CASE = "DataCore"
P = "GEO_DataCore_"
M = "M_DataCore_"
FLOOR_Z = 0.62
PLEXUS_Z = 2.45
PLEXUS_SZ = 0.80

sc = reset_scene()
g = geo()
modeled = []


def _ob(res):
    if isinstance(res, str):
        m = re.search(r'Object\("([^"]+)"\)', res)
        if m:
            return bpy.data.objects.get(m.group(1))
        return bpy.data.objects.get(res)
    if hasattr(res, "name"):
        return res
    if isinstance(res, dict):
        for k in ("object", "name", "obj"):
            v = res.get(k)
            if isinstance(v, str):
                o = bpy.data.objects.get(v)
                if o:
                    return o
            elif hasattr(v, "name"):
                return v
    return None


def cyl(name, p0, p1, r, r2=None, segs=96, bevel=12.0, material=None, angle=35.0, collect=True):
    args = {"name": name, "p0": p0, "p1": p1, "r": r, "segs": segs, "bevel_mm": bevel, "smooth_angle": angle}
    if r2 is not None:
        args["r2"] = r2
    o = _ob(g("cyl", args))
    if o is None:
        raise RuntimeError("cyl failed: %s" % name)
    if material:
        apply_material(material, [o.name])
    if collect:
        modeled.append(o.name)
    return o


def box(name, xr, yr, zr, bevel=6.0, material=None):
    o = _ob(g("box", {"name": name, "xr": xr, "yr": yr, "zr": zr, "bevel_mm": bevel, "smooth_angle": 35}))
    if o is None:
        raise RuntimeError("box failed: %s" % name)
    if material:
        apply_material(material, [o.name])
    modeled.append(o.name)
    return o


def ring(name, radius, tube, z=0.0, segs=256, psegs=10, rot=(0.0, 0.0, 0.0), loc=None, material=None, collect=True):
    """Swept ring. Open path (no repeated first point) + caps: watertight and audit-clean;
    the one-segment seam (~2-4 cm) is hidden at this scale."""
    path = [[radius * math.cos(2 * math.pi * i / segs), radius * math.sin(2 * math.pi * i / segs), 0.0] for i in range(segs)]
    res = sweep()("build", {"name": name, "path": path,
                            "profile": {"type": "circle", "radius": tube, "segments": psegs},
                            "close_path": False, "cap": True})
    if not res.get("ok"):
        raise RuntimeError("sweep failed for %s: %r" % (name, res))
    o = _ob(res)
    if o is None:
        raise RuntimeError("sweep object missing for %s" % name)
    o.rotation_euler = Euler(rot, "XYZ")
    o.location = loc if loc is not None else (0.0, 0.0, z)
    if material:
        apply_material(material, [o.name])
    if collect:
        modeled.append(o.name)
    return o


# ------------------------------------------------------------------ materials
build_material(M + "Gunmetal", "metal_paint", base_color=[0.032, 0.038, 0.050, 1.0], metallic=0.9, roughness=0.30, variation=0.0, bump=0.0)
build_material(M + "Steel", "metal_paint", base_color=[0.22, 0.25, 0.30, 1.0], metallic=0.95, roughness=0.24, variation=0.0, bump=0.0)
build_material(M + "DarkSteel", "metal_paint", base_color=[0.060, 0.068, 0.084, 1.0], metallic=0.88, roughness=0.36, variation=0.0, bump=0.0)
build_material(M + "Plinth", "metal_paint", base_color=[0.085, 0.092, 0.110, 1.0], metallic=0.45, roughness=0.50, variation=0.0, bump=0.04)
build_material(M + "Floor", "plastic", base_color=[0.012, 0.014, 0.020, 1.0], roughness=0.46, variation=0.0, bump=0.0)
build_material(M + "Cyan", "emission", color=[0.0, 0.60, 1.0, 1.0], strength=5.5)
build_material(M + "Purple", "emission", color=[0.42, 0.05, 1.0, 1.0], strength=6.0)
build_material(M + "Axis", "emission", color=[0.20, 0.78, 1.0, 1.0], strength=8.0)


# The emission preset ignores color/strength (its node input names differ), so set them explicitly.
def set_emission(name, color, strength, mix=0.95):
    m = bpy.data.materials[name]
    em = next(n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeEmission")
    em.inputs["Color"].default_value = (color[0], color[1], color[2], 1.0)
    em.inputs["Strength"].default_value = float(strength)
    mx = next((n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeMixShader"), None)
    if mx is not None:
        mx.inputs[0].default_value = float(mix)


set_emission(M + "Cyan", (0.0, 0.62, 1.0), 6.0)
set_emission(M + "Purple", (0.45, 0.05, 1.0), 7.0)
set_emission(M + "Axis", (0.25, 0.80, 1.0), 10.0)

# ------------------------------------------------------------------ base (low plinth on the stage floor)
Z0 = FLOOR_Z
cyl(P + "Base", (0, 0, Z0), (0, 0, Z0 + 0.14), 1.44, r2=1.32, segs=96, bevel=16, material=M + "Plinth")
cyl(P + "BaseDeck", (0, 0, Z0 + 0.14), (0, 0, Z0 + 0.24), 1.20, r2=1.14, segs=96, bevel=10, material=M + "DarkSteel")
cyl(P + "BaseCollar", (0, 0, Z0 + 0.24), (0, 0, Z0 + 0.36), 0.30, r2=0.17, segs=48, bevel=10, material=M + "DarkSteel")
ring(P + "BaseGlowOuter", 1.08, 0.014, z=Z0 + 0.245, segs=256, material=M + "Cyan")
ring(P + "BaseGlowInner", 0.46, 0.012, z=Z0 + 0.38, segs=192, material=M + "Purple")
for i in range(12):
    a = 2 * math.pi * i / 12 + math.pi / 12
    bx, by = 1.29 * math.cos(a), 1.29 * math.sin(a)
    cyl(P + "BaseBolt%02d" % i, (bx, by, Z0 + 0.14), (bx, by, Z0 + 0.20), 0.045, segs=16, bevel=6, material=M + "Steel")

# ------------------------------------------------------------------ glowing axis / sleeve
cyl(P + "AxisSleeve", (0, 0, Z0 + 0.34), (0, 0, 1.20), 0.085, r2=0.055, segs=32, bevel=8, material=M + "Steel")
cyl(P + "Axis", (0, 0, Z0 + 0.34), (0, 0, 3.58), 0.028, segs=24, bevel=0, material=M + "Axis", angle=60)

# ------------------------------------------------------------------ 6 levitating discs
layers = [
    (1.20, 1.33, 1.30),
    (1.62, 1.75, 1.08),
    (2.04, 2.17, 0.88),
    (2.46, 2.58, 0.72),
    (2.87, 2.99, 0.60),
    (3.27, 3.39, 0.50),
]
for i, (z0, z1, r) in enumerate(layers, start=1):
    cyl(P + "Disc%d" % i, (0, 0, z0), (0, 0, z1), r, segs=96, bevel=14, material=M + "Gunmetal")
    cyl(P + "Plate%d" % i, (0, 0, z1), (0, 0, z1 + 0.022), r * 0.74, segs=72, bevel=6,
        material=M + ("Steel" if i % 2 else "DarkSteel"))
    cyl(P + "Hub%d" % i, (0, 0, z1 + 0.022), (0, 0, z1 + 0.060), min(0.22, r * 0.28), segs=48, bevel=6,
        material=M + "DarkSteel")
    ring(P + "Rim%d" % i, r + 0.004, 0.016, z=(z0 + z1) / 2.0, segs=256,
         material=M + ("Cyan" if i % 2 else "Purple"))
    if i >= 2:
        ring(P + "Under%d" % i, r * 0.86, 0.012, z=z0 - 0.022, segs=192,
             material=M + ("Purple" if i % 2 else "Cyan"))

# top beacon + floating crown rings
cyl(P + "Beacon", (0, 0, 3.45), (0, 0, 3.60), 0.10, r2=0.045, segs=32, bevel=6, material=M + "Axis")
ring(P + "CrownA", 0.32, 0.010, z=3.64, segs=192, material=M + "Purple")
ring(P + "CrownB", 0.46, 0.008, z=3.585, segs=192, material=M + "Cyan")

# ------------------------------------------------------------------ 3 tilted orbital rings (+ pods)
def orbit(name, radius, tube, center, rot_deg, material, pods=3, pod_material=None, pod_size=(0.09, 0.045, 0.036)):
    rot = Euler(tuple(math.radians(v) for v in rot_deg), "XYZ")
    o = ring(name, radius, tube, segs=320, psegs=10, rot=rot, loc=center, material=material)
    R = rot.to_matrix().to_4x4()
    for k in range(pods):
        t = 2 * math.pi * k / pods + 0.5 + 0.37 * len(name)
        local = Vector((radius * math.cos(t), radius * math.sin(t), 0.0))
        pos = Vector(center) + (R @ local)
        pod = box(P + name.replace(P, "") + "Pod%d" % k,
                  (-pod_size[0], pod_size[0]), (-pod_size[1], pod_size[1]), (-pod_size[2], pod_size[2]),
                  bevel=6, material=pod_material or material)
        pod.matrix_world = Matrix.Translation(pos) @ R @ Matrix.Rotation(t, 4, "Z")
    return o


orbit(P + "OrbitA", 1.92, 0.028, (0, 0, 2.42), (22, 6, 0), M + "Steel", pods=4, pod_material=M + "DarkSteel")
orbit(P + "OrbitB", 2.20, 0.020, (0, 0, 2.50), (-18, -14, 0), M + "DarkSteel", pods=3, pod_material=M + "Steel")
orbit(P + "OrbitC", 1.55, 0.016, (0, 0, 2.15), (50, 16, 0), M + "Purple", pods=3, pod_material=M + "Cyan")

# ------------------------------------------------------------------ stage floor + lights
floor = add_plane(P + "Floor", (-30, 30), (-30, 30), z=FLOOR_Z, material=M + "Floor")

add_world((0.006, 0.008, 0.016), 0.35)
add_area("L_Key", (5.0, -5.5, 5.2), (0, 0, 2.4), power=850, size=4.5, color=(0.86, 0.93, 1.0))
add_area("L_Rim", (-4.5, 4.5, 5.0), (0, 0, 2.5), power=1500, size=3.0, color=(0.50, 0.72, 1.0))
add_area("L_Fill", (-4.5, -4.5, 1.8), (0, 0, 1.8), power=380, size=5.0, color=(1.0, 0.55, 0.85))
add_spot("L_Top", (0.3, 0.3, 7.2), (0, 0, 1.3), power=500, size=0.5, color=(0.7, 0.9, 1.0), spot_size=38, blend=0.5)

# ------------------------------------------------------------------ mgkit overlay
ops = run_mgkit([
    {"op": "plexus", "params": {"shape": "sphere", "count": 88, "size": 2.35, "max_distance": 0.95, "max_links": 3,
                               "node_size": 0.030, "line_width": 0.009, "color_a": "#27e0ff", "color_b": "#ff3bd4",
                               "glow": 3.0, "pulse_speed": 0.4, "seed": 4}},
    {"op": "camera_move", "params": {"move": "orbit_right", "origin": "default", "target": [0, 0, 2.4],
                                     "distance": 10.5, "height": 1.2, "azimuth": 28, "angle": 34,
                                     "duration": 3.2, "ease": "in_out", "lens": 50}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.025, "rotation": 0.18, "seed": 3}},
    {"op": "dof", "params": {"focus_distance": 10.4, "fstop": 2.8, "blades": 7}},
])

plex_coll = bpy.data.collections.get("Plexus")
if plex_coll is not None:
    for o in plex_coll.objects:
        o.location.z += PLEXUS_Z
        o.scale.z = PLEXUS_SZ  # squash the network slightly so it stays inside the 50mm frame
    print("PLEXUS_OBJECTS", [o.name for o in plex_coll.objects])

# ------------------------------------------------------------------ audit + renders
a = audit_objects(modeled)
print("AUDIT_SUMMARY", {k: a.get(k) for k in ("ok", "clean", "verdict", "state", "reason", "count", "totals") if k in a})
print("AUDIT_VERDICT", a.get("verdict"), "count", len(modeled))

# EEVEE shadow quality: the default 1 ray / 6 steps leaves salt-and-pepper noise on the dark metal tops.
sc.eevee.shadow_ray_count = 4
sc.eevee.shadow_step_count = 24
for _o in bpy.data.objects:
    if _o.type == "LIGHT":
        _o.data.use_shadow = True
        _o.data.use_shadow_jitter = False

renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), [12, 54, 96], samples=128)
print("RENDERS", renders)

finish(CASE_DIR, "data_core", ops, modeled, a, renders,
       notes="Data Core: 6 levitating discs (diam 1.0-2.6 m, z 1.20-3.39) + emissive rims + glowing axis + 3 tilted orbits + low plinth (r 1.44, dark painted metal) on a stage floor at z=0.62; plexus network shifted to z=2.45 and z-scaled 0.80 to stay in frame; orbit_right 34 deg, handheld shake, f/2.8 DOF.",
       extra={"title": "数据核心 / Data Core",
              "description": "A levitating sci-fi data core: six gunmetal discs with cyan/purple emissive rims, a glowing central axis, three tilted orbital rings and a low dark-metal plinth, wrapped in a cyan-to-magenta plexus network.",
              "render_frames": [12, 54, 96],
              "audit_totals": a.get("totals"),
              "plexus_z_offset": PLEXUS_Z,
              "plexus_z_scale": PLEXUS_SZ})
print("ALL_OK")
