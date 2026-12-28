import math
import os
import sys

import bmesh

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(CASE_DIR))
from _case_lib import *


def superellipse(a, b, n=3.2, count=64):
    pts = []
    for i in range(count):
        t = 2.0 * math.pi * i / count
        c, s = math.cos(t), math.sin(t)
        x = a * (1 if c >= 0 else -1) * (abs(c) ** (2.0 / n))
        y = b * (1 if s >= 0 else -1) * (abs(s) ** (2.0 / n))
        pts.append((x, y))
    return pts


def circle_xz(cx, cy, cz, radius, count=120):
    return [[cx + radius * math.cos(2.0 * math.pi * i / count), cy,
             cz + radius * math.sin(2.0 * math.pi * i / count)] for i in range(count)]


def circle_xy(cx, cy, cz, radius, count=96):
    return [[cx + radius * math.cos(2.0 * math.pi * i / count),
             cy + radius * math.sin(2.0 * math.pi * i / count), cz] for i in range(count)]


def weld_closed_sweep(name, merge_mm=1.0):
    """sweep close_path=True 会复制起点环形成闭合缝；焊接重复点并清退化面，得到干净环面。"""
    ob = bpy.data.objects.get(name)
    if ob is None or ob.type != "MESH":
        raise RuntimeError("weld: missing mesh %s" % name)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=float(merge_mm) / 1000.0)
    bmesh.ops.dissolve_degenerate(bm, dist=float(merge_mm) / 1000.0, edges=bm.edges[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def set_emission(name, color, strength, mix=None):
    """material_build 的 emission 预设未写入 Emission 节点的 Color/Strength（节点保持白色/1.0），
    这里在本地把参数写进节点输入，不改共享运行时。"""
    m = bpy.data.materials.get(name)
    if m is None or m.node_tree is None:
        raise RuntimeError("set_emission: missing material %s" % name)
    nt = m.node_tree
    for nd in nt.nodes:
        if nd.type == "EMISSION":
            nd.inputs["Color"].default_value = (float(color[0]), float(color[1]), float(color[2]), 1.0)
            nd.inputs["Strength"].default_value = float(strength)
        elif nd.type == "MIX_SHADER" and mix is not None:
            nd.inputs[0].default_value = float(mix)
    return m


sc = reset_scene()
g = geo()
sw = sweep()
modeled = []

STAGE_COLL = "COL_Launch_Stage"
HERO_COLL = "COL_Launch_Hero"
TRIM_COLL = "COL_Launch_Trim"
ARCH_COLL = "COL_Launch_Arch"


def add_geo(op, args):
    name = args["name"]
    res = g(op, args)
    if isinstance(res, dict) and res.get("ok") is False:
        raise RuntimeError("geo.%s failed for %s: %r" % (op, name, res))
    if bpy.data.objects.get(name) is None:
        raise RuntimeError("geo.%s did not create %s: %r" % (op, name, res))
    modeled.append(name)
    return name


def add_ring(name, path, radius, segs, coll, merge_mm=1.0):
    rr = sw("build", {"name": name, "path": path,
                      "profile": {"type": "circle", "radius": radius, "segments": segs},
                      "close_path": True, "cap": False, "collection": coll})
    if not rr.get("ok"):
        raise RuntimeError("sweep failed for %s: %r" % (name, rr))
    weld_closed_sweep(rr["name"], merge_mm)
    modeled.append(rr["name"])
    print("RING", rr["name"], "faces", len(bpy.data.objects[rr["name"]].data.polygons))
    return rr["name"]


# ------------------------------------------------------------------ stage geometry
# dark glossy floor: closed slab so audit_mesh sees a watertight solid
add_geo("box", {"name": "GEO_Launch_Ground", "xr": (-16.0, 16.0), "yr": (-16.0, 16.0),
                "zr": (-0.06, 0.0), "bevel_mm": 0, "coll": STAGE_COLL})

# three-tier circular dais: diameters 4.4 / 3.6 / 2.8 m, heights 0.15 / 0.30 / 0.45 m
tiers = [
    ("GEO_Launch_Tier1", 2.2, 0.0, 0.15),
    ("GEO_Launch_Tier2", 1.8, 0.15, 0.30),
    ("GEO_Launch_Tier3", 1.4, 0.30, 0.45),
]
for name, r, z0, z1 in tiers:
    add_geo("cyl", {"name": name, "p0": (0.0, 0.0, z0), "p1": (0.0, 0.0, z1), "r": r,
                    "segs": 128, "bevel_mm": 14, "smooth_angle": 35, "coll": STAGE_COLL})

# thin gold light trim on the top outer edge of each tier
for i, (name, r, z0, z1) in enumerate(tiers):
    add_ring("GEO_Launch_Trim%d" % (i + 1), circle_xy(0.0, 0.0, z1 + 0.002, r - 0.004, 112),
             0.016, 12, TRIM_COLL)

# gold plinth plate the bottle stands on (top tier surface is z=0.45)
add_geo("cyl", {"name": "GEO_Launch_Plinth", "p0": (0.0, 0.0, 0.45), "p1": (0.0, 0.0, 0.474),
                "r": 0.29, "r2": 0.275, "segs": 96, "bevel_mm": 5, "smooth_angle": 35, "coll": HERO_COLL})

# ------------------------------------------------------------------ hero bottle
# lacquer body: loft of superellipse rings, z 0.474 -> 0.995 (tall serum flacon)
BODY_Z = [0.474, 0.486, 0.830, 0.900, 0.955, 0.985, 0.995]
BODY_AB = [(0.200, 0.132), (0.218, 0.144), (0.218, 0.144), (0.208, 0.138),
           (0.165, 0.115), (0.095, 0.078), (0.070, 0.064)]
rings = []
for z, (a, b) in zip(BODY_Z, BODY_AB):
    rings.append([(x, y, z) for (x, y) in superellipse(a, b, 3.2, 64)])
add_geo("loft", {"name": "GEO_Launch_BottleBody", "rings": rings, "coll": HERO_COLL,
                 "bevel_mm": 12, "seg": 3, "angle_deg": 42, "smooth_angle": 38})

# neck, collar, faceted gold cap
add_geo("cyl", {"name": "GEO_Launch_Neck", "p0": (0.0, 0.0, 0.990), "p1": (0.0, 0.0, 1.052),
                "r": 0.052, "segs": 64, "bevel_mm": 3, "smooth_angle": 35, "coll": HERO_COLL})
add_geo("cyl", {"name": "GEO_Launch_Collar", "p0": (0.0, 0.0, 1.020), "p1": (0.0, 0.0, 1.064),
                "r": 0.076, "r2": 0.071, "segs": 96, "bevel_mm": 4, "smooth_angle": 35, "coll": HERO_COLL})
add_geo("cyl", {"name": "GEO_Launch_Cap", "p0": (0.0, 0.0, 1.064), "p1": (0.0, 0.0, 1.292),
                "r": 0.083, "r2": 0.074, "segs": 12, "bevel_mm": 5, "smooth_angle": None, "coll": HERO_COLL})

# gold emblem on the front face (front = -Y)
add_geo("box", {"name": "GEO_Launch_LabelPlate", "xr": (-0.085, 0.085), "yr": (-0.150, -0.142),
                "zr": (0.620, 0.832), "bevel_mm": 2, "seg": 2, "coll": HERO_COLL})
add_geo("box", {"name": "GEO_Launch_LabelLineV", "xr": (-0.006, 0.006), "yr": (-0.156, -0.148),
                "zr": (0.648, 0.772), "bevel_mm": 1, "coll": HERO_COLL})
add_geo("cyl", {"name": "GEO_Launch_LabelDot", "p0": (0.0, -0.158, 0.800), "p1": (0.0, -0.146, 0.800),
                "r": 0.017, "segs": 32, "bevel_mm": 1, "smooth_angle": 35, "coll": HERO_COLL})

# ------------------------------------------------------------------ halo arch (full circle in XZ, lower half below floor)
ARCH_X, ARCH_Y, ARCH_Z = -0.90, 2.60, -0.10
add_ring("GEO_Launch_ArchMain", circle_xz(ARCH_X, ARCH_Y, ARCH_Z, 2.72, 128), 0.048, 16, ARCH_COLL, 5.0)
add_ring("GEO_Launch_ArchInner", circle_xz(ARCH_X, ARCH_Y, ARCH_Z, 2.50, 128), 0.018, 12, ARCH_COLL, 1.0)
add_ring("GEO_Launch_ArchOuter", circle_xz(ARCH_X, ARCH_Y, ARCH_Z, 2.94, 128), 0.014, 12, ARCH_COLL, 1.0)
# faint cyan floor ring anchoring the arch base
add_ring("GEO_Launch_FloorRing", circle_xy(ARCH_X, ARCH_Y, 0.005, 2.94, 112), 0.012, 12, TRIM_COLL, 1.0)

# ------------------------------------------------------------------ materials
build_material("M_Launch_Ground", "metal_paint", base_color=[0.006, 0.007, 0.010, 1.0],
               metallic=0.90, roughness=0.13, bump=0.015, scale=60)
build_material("M_Launch_Stage", "metal_paint", base_color=[0.010, 0.011, 0.016, 1.0],
               metallic=0.88, roughness=0.36, bump=0.02, scale=90)
build_material("M_Launch_Gold", "metal_paint", base_color=[0.92, 0.58, 0.20, 1.0],
               metallic=1.0, roughness=0.20, bump=0.02, scale=120)
build_material("M_Launch_GoldCap", "metal_paint", base_color=[0.80, 0.46, 0.12, 1.0],
               metallic=1.0, roughness=0.31, bump=0.035, scale=150)
build_material("M_Launch_GoldGlow", "emission", base_color=[0.20, 0.10, 0.03, 1.0],
               color=[1.0, 0.58, 0.18, 1.0], strength=2.4, mix=0.85)
build_material("M_Launch_CyanGlow", "emission", base_color=[0.005, 0.02, 0.04, 1.0],
               color=[0.08, 0.62, 1.0, 1.0], strength=3.4, mix=0.95)
build_material("M_Launch_Lacquer", "metal_paint", base_color=[0.010, 0.016, 0.045, 1.0],
               metallic=0.65, roughness=0.08, bump=0.0)
build_material("M_Launch_Emblem", "emission", base_color=[0.3, 0.2, 0.08, 1.0],
               color=[1.0, 0.80, 0.45, 1.0], strength=1.4, mix=0.50)

# workaround: emission preset leaves Color=white / Strength=1.0 -> write them explicitly
set_emission("M_Launch_GoldGlow", (1.0, 0.58, 0.18), 1.8, mix=0.85)
set_emission("M_Launch_CyanGlow", (0.12, 0.68, 1.0), 4.6, mix=0.95)
set_emission("M_Launch_Emblem", (1.0, 0.80, 0.45), 1.6, mix=0.50)

apply_material("M_Launch_Ground", ["GEO_Launch_Ground"])
apply_material("M_Launch_Stage", ["GEO_Launch_Tier1", "GEO_Launch_Tier2", "GEO_Launch_Tier3"])
apply_material("M_Launch_Gold", ["GEO_Launch_Plinth", "GEO_Launch_ArchMain"])
apply_material("M_Launch_GoldCap", ["GEO_Launch_Neck", "GEO_Launch_Collar", "GEO_Launch_Cap"])
apply_material("M_Launch_Lacquer", ["GEO_Launch_BottleBody", "GEO_Launch_LabelPlate"])
apply_material("M_Launch_GoldGlow", ["GEO_Launch_Trim1", "GEO_Launch_Trim2", "GEO_Launch_Trim3",
                                     "GEO_Launch_ArchOuter"])
apply_material("M_Launch_CyanGlow", ["GEO_Launch_ArchInner", "GEO_Launch_FloorRing"])
apply_material("M_Launch_Emblem", ["GEO_Launch_LabelLineV", "GEO_Launch_LabelDot"])

# ------------------------------------------------------------------ lighting
add_world((0.004, 0.006, 0.014), 0.30)
add_area("L_Launch_Key", (-5.8, -5.0, 6.4), (0.0, 0.0, 1.15), power=800, size=4.5, color=(1.0, 0.86, 0.72))
add_area("L_Launch_Fill", (5.5, -5.0, 2.2), (0.0, 0.0, 0.95), power=400, size=5.0, color=(0.48, 0.70, 1.0))
add_area("L_Launch_Rim", (3.2, 5.2, 4.6), (0.0, 0.2, 1.55), power=1600, size=3.5, color=(0.50, 0.80, 1.0))
add_area("L_Launch_Kick", (-3.6, 4.2, 3.0), (0.0, 0.0, 1.1), power=750, size=2.5, color=(1.0, 0.72, 0.42))
add_area("L_Launch_Top", (0.0, 0.5, 7.5), (0.0, 0.5, 0.45), power=110, size=5.0, color=(0.95, 0.90, 0.85))
add_area("L_Launch_Front", (0.0, -6.5, 1.0), (0.0, 0.0, 1.0), power=320, size=3.0, color=(0.90, 0.92, 1.0))

# ------------------------------------------------------------------ audit
a = audit_objects(modeled)
print("AUDIT verdict", a.get("verdict"), "state", a.get("state"), "reason", a.get("reason"))
if a.get("verdict") != "pass":
    print("AUDIT_TOTALS", json.dumps(a.get("totals"), ensure_ascii=False))
    for o in a.get("objects", []):
        if o.get("state") != "pass":
            print("AUDIT_BAD", o.get("name"), "state", o.get("state"), "boundary", o.get("boundary_edges"),
                  "nonmanifold", o.get("nonmanifold_edges"), "degen", o.get("degenerate_faces"),
                  "selfint", o.get("self_intersections"), "normals", o.get("normals_state"))

# ------------------------------------------------------------------ mgkit motion-graphics layer
ops = run_mgkit([
    {"op": "particle_field", "params": {
        "count": 400, "emitter": "sphere", "spread": 2.9, "size": 0.014, "shape": "sphere",
        "colors": ["#ffd27a", "#ffc15a", "#ffe2b0", "#7fe7ff"],
        "emission": 1.9, "turbulence": 0.5, "swirl": 0.40, "speed": 0.9,
        "wind": [0.20, 0.0, 0.10], "gravity": 0.10, "seed": 7}},
    {"op": "camera_move", "params": {
        "move": "orbit_right", "origin": "default", "target": [0.0, 0.0, 1.25],
        "distance": 8.2, "height": 1.55, "azimuth": 18.0, "angle": 10.0,
        "duration": 3.2, "ease": "in_out", "lens": 48.0, "start_frame": 0}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.03, "rotation": 0.22, "seed": 3}},
    {"op": "dof", "params": {"focus_distance": 8.1, "fstop": 2.0, "blades": 0}},
], options={"frames": [1, 96], "fps": 30, "resolution": [1280, 720], "samples": 32, "glare": True})
for r in ops:
    print("OP", r["op"], r["summary"])

# lift the dust cloud so it hangs around the arch instead of under the floor
pf = bpy.data.objects.get("Particles_Field")
if pf is not None:
    pf.location.z += 1.85
    print("PARTICLES shifted to z=%.2f" % pf.location.z)

# ------------------------------------------------------------------ render stills
FRAMES = [18, 50, 88]
renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), FRAMES, samples=48)
print("RENDERS", renders)

finish(CASE_DIR, "launch_stage", ops, modeled, a, renders,
       notes="Launch Stage: three-tier dark metal dais, faceted lacquer serum flacon with faceted gold cap, full-circle gold/cyan halo arch; mgkit particle dust + slow orbit + handheld shake + f/2.0 DOF.",
       extra={"title": "发布会舞台 / Launch Stage",
              "renders_frames": FRAMES,
              "lights": sorted(o.name for o in bpy.data.objects if o.type == "LIGHT"),
              "materials": sorted(m.name for m in bpy.data.materials if m.name.startswith("M_Launch_"))})
print("ALL_OK")