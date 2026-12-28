"""Gallery Carousel — 旋转画廊 showcase case.

blender-modeling runtime builds the ring gallery (stepped circular plinth, 10 slender
columns, gold ring beam, cyan glow inlays), then mgkit adds the rotating image carousel,
handheld camera shake and shallow DOF. Re-runnable headless via blender_run.
"""
import math
import os
import sys

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(CASE_DIR))
from _case_lib import *  # noqa: E402,F401,F403

import bmesh  # noqa: E402
import bpy  # noqa: E402

sc = reset_scene()
g = geo()
sw = sweep()

COLL = "GalleryCarousel"
P = "GEO_GalleryCarousel_"
M = "M_GalleryCarousel_"

# ---------------------------------------------------------------- dimensions (m)
COUNT = 8
RADIUS = 2.35
CARD_W, CARD_H = 1.18, 1.65
FLOOR_Z = -CARD_H * 0.5 - 0.62          # must match carousel op floor height
STEP1_H, STEP2_H = 0.09, 0.10
TOP = FLOOR_Z + STEP1_H + STEP2_H
COL_RING = 5.08
N_COL = 10
COL_H = 3.60
COL_AZ0 = 18.0
SHAFT_BOT = 0.09
SHAFT_TOP = COL_H - 0.09

modeled = []


def keep(ob):
    name = ob.name if hasattr(ob, "name") else str(ob)
    modeled.append(name)
    return name


def cyl(name, p0, p1, r, r2=None, segs=40, bevel_mm=0.0, smooth=32.0):
    kw = {"name": P + name, "p0": p0, "p1": p1, "r": r, "segs": segs,
          "coll": COLL, "smooth_angle": smooth}
    if r2 is not None:
        kw["r2"] = r2
    if bevel_mm:
        kw["bevel_mm"] = bevel_mm
    g("cyl", kw)
    return P + name


def ring(name, radius, z, minor, pts=144, pseg=14):
    path = []
    for i in range(pts):
        a = 2.0 * math.pi * i / pts
        path.append([radius * math.sin(a), -radius * math.cos(a), z])
    r = sw("build", {"name": P + name, "path": path,
                     "profile": {"type": "circle", "radius": minor, "segments": pseg},
                     "close_path": True, "cap": False, "collection": COLL})
    if not r.get("ok"):
        raise RuntimeError("sweep failed for %s: %r" % (name, r))
    ob = bpy.data.objects[r["name"]]
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.004)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(ob.data)
    bm.free()
    for poly in ob.data.polygons:
        poly.use_smooth = True
    ob.data.update()
    return ob.name


# ---------------------------------------------------------------- materials (linear RGBA)
build_material(M + "DarkMetal", "metal_paint", base_color=[0.040, 0.046, 0.060, 1.0],
               metallic=0.88, roughness=0.30, bump=0.06)
build_material(M + "Shaft", "metal_paint", base_color=[0.030, 0.035, 0.050, 1.0],
               metallic=0.92, roughness=0.25, bump=0.04)
build_material(M + "Gold", "metal_paint", base_color=[0.58, 0.36, 0.12, 1.0],
               metallic=0.95, roughness=0.27, bump=0.03)
build_material(M + "Cyan", "emission", base_color=[0.03, 0.22, 0.34, 1.0],
               color=[0.00, 0.45, 1.0, 1.0], strength=2.0, mix=0.95)

# ---------------------------------------------------------------- stepped plinth
keep(cyl("StepLower", (0, 0, FLOOR_Z), (0, 0, FLOOR_Z + STEP1_H), 5.90, segs=96,
         bevel_mm=8.0, smooth=30.0))
keep(cyl("StepUpper", (0, 0, FLOOR_Z + STEP1_H), (0, 0, TOP), 5.52, segs=96,
         bevel_mm=8.0, smooth=30.0))
# inlays on the plinth top / step ledge
keep(ring("GlowRing", 4.35, TOP + 0.004, 0.018, pts=144, pseg=12))
keep(ring("GoldRingTop", 5.46, TOP + 0.004, 0.014, pts=144, pseg=12))
keep(ring("GoldRingStep", 5.74, FLOOR_Z + STEP1_H + 0.004, 0.012, pts=144, pseg=12))

# ---------------------------------------------------------------- colonnade
for i in range(N_COL):
    az = math.radians(COL_AZ0 + i * 360.0 / N_COL)
    sx, sy = math.sin(az), -math.cos(az)
    cx, cy = COL_RING * sx, COL_RING * sy
    tag = "%02d" % i
    keep(cyl("ColPlinth_" + tag, (cx, cy, TOP), (cx, cy, TOP + 0.06), 0.158,
             segs=40, bevel_mm=5.0))
    keep(cyl("ColCollar_" + tag, (cx, cy, TOP + 0.06), (cx, cy, TOP + 0.095), 0.118,
             segs=40, bevel_mm=3.0))
    keep(cyl("ColShaft_" + tag, (cx, cy, TOP + SHAFT_BOT), (cx, cy, TOP + SHAFT_TOP),
             0.085, r2=0.064, segs=40))
    keep(cyl("ColBand_" + tag, (cx, cy, TOP + 1.24), (cx, cy, TOP + 1.295), 0.0945,
             segs=40, bevel_mm=3.0))
    keep(cyl("ColNeck_" + tag, (cx, cy, TOP + SHAFT_TOP), (cx, cy, TOP + COL_H - 0.045),
             0.100, segs=40, bevel_mm=3.0))
    keep(cyl("ColCapital_" + tag, (cx, cy, TOP + COL_H - 0.045), (cx, cy, TOP + COL_H),
             0.162, segs=40, bevel_mm=5.0))
    g("box", {"name": P + "ColGlow_" + tag, "xr": (-0.012, 0.012),
              "yr": (-0.012, 0.0), "zr": (0.0, 1.62), "coll": COLL,
              "bevel_mm": 2.0, "seg": 1})
    strip = bpy.data.objects[P + "ColGlow_" + tag]
    r0 = COL_RING - 0.078
    strip.location = (r0 * sx, r0 * sy, TOP + 0.42)
    strip.rotation_euler = (0.0, 0.0, az)
    keep(P + "ColGlow_" + tag)
    keep(ring("ColBaseGlow_" + tag, COL_RING, TOP + 0.006, 0.011, pts=72, pseg=10))

keep(ring("RingBeam", COL_RING, TOP + COL_H + 0.045, 0.062, pts=144, pseg=16))

# ---------------------------------------------------------------- materials on geometry
apply_material(M + "DarkMetal", [P + "StepLower", P + "StepUpper"])
apply_material(M + "Cyan", [P + "GlowRing"] + [P + "ColGlow_%02d" % i for i in range(N_COL)] +
               [P + "ColBaseGlow_%02d" % i for i in range(N_COL)])
gold_objs = [P + "GoldRingTop", P + "GoldRingStep", P + "RingBeam"]
for i in range(N_COL):
    t = "%02d" % i
    gold_objs += [P + "ColCollar_" + t, P + "ColBand_" + t, P + "ColNeck_" + t, P + "ColCapital_" + t]
apply_material(M + "Gold", gold_objs)
apply_material(M + "Shaft", [P + "ColPlinth_%02d" % i for i in range(N_COL)] +
               [P + "ColShaft_%02d" % i for i in range(N_COL)])

# ---------------------------------------------------------------- lighting (own rig; carousel keeps it)
add_world((0.010, 0.014, 0.028), 0.30)
add_area("L_GalleryKey", (5.2, -6.2, 5.2), (0.0, 0.0, 0.3), power=620, size=4.5, color=(1.0, 0.88, 0.74))
add_area("L_GalleryFill", (-6.0, -4.5, 2.6), (0.0, 0.0, 0.5), power=240, size=6.0, color=(0.60, 0.76, 1.0))
add_area("L_GalleryRim", (0.5, 7.2, 6.4), (0.0, 1.0, 1.0), power=900, size=4.0, color=(0.72, 0.84, 1.0))
add_area("L_GalleryBackFill", (0.0, -9.0, 6.0), (0.0, 3.0, 0.8), power=620, size=8.0, color=(0.80, 0.88, 1.0))
add_area("L_GalleryInner", (0.0, -3.5, 4.8), (0.0, 4.6, 1.0), power=380, size=5.0, color=(0.78, 0.86, 1.0))
add_spot("L_GalleryGrazeL", (-7.5, 2.0, 4.6), (0.0, 3.2, 0.6), power=460, size=0.5, color=(1.0, 0.82, 0.60), spot_size=40.0, blend=0.6)
add_spot("L_GalleryGrazeR", (7.5, 2.0, 4.6), (0.0, 3.2, 0.6), power=460, size=0.5, color=(1.0, 0.82, 0.60), spot_size=40.0, blend=0.6)

# ---------------------------------------------------------------- audit (modeled hero geometry)
a = audit_objects(modeled)
print("AUDIT verdict=%s state=%s count=%s totals=%s" % (a.get("verdict"), a.get("state"), a.get("count"), a.get("totals")))
for row in a.get("objects", []):
    if row.get("state") != "pass":
        print("AUDIT_BAD", row.get("name"), row.get("state"), "boundary", row.get("boundary_edges"),
              "nonmanifold", row.get("nonmanifold_edges"), "degenerate", row.get("degenerate_faces"),
              "selfint", row.get("self_intersections"), "normals", row.get("normals_outward"), row.get("normals_state"))

# ---------------------------------------------------------------- mgkit motion-graphics layer
images = ["examples/assets/spatial_sample_%02d.png" % k for k in (1, 2, 3, 4, 5, 6, 1, 4)]
ops = run_mgkit([
    {"op": "carousel", "params": {
        "count": COUNT, "radius": RADIUS, "card_width": CARD_W, "card_height": CARD_H,
        "corner_radius": 0.09, "images": images,
        "colors": ["#ffc56b", "#ff8a3d", "#ffd23d", "#38e8b0", "#2fb7ff", "#7a5cff"],
        "rotation_speed": 0.06, "tilt": 7.0, "camera_distance": 9.8, "camera_height": 3.1,
        "camera_lens": 50.0, "labels": True, "glow": 2.5, "bg": "#05070d", "seed": 3}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.035, "rotation": 0.28, "seed": 5}},
    {"op": "dof", "params": {"focus_distance": 7.45, "fstop": 2.8, "blades": 7}},
], options={"frames": [1, 150], "fps": 30, "resolution": [1280, 720], "seed": 0})
for r in ops:
    print("OP", r["op"], r["seconds"], "s", r["summary"])

# dim the carousel's built-in backdrop so it sits quietly behind the gallery
bd = bpy.data.materials.get("Spatial_Carousel_Backdrop_Mat")
if bd is not None and bd.use_nodes:
    nt = bd.node_tree
    for node in nt.nodes:
        if node.type == "BSDF_PRINCIPLED":
            sock = node.inputs.get("Emission Strength")
            if sock is not None:
                sock.default_value = float(sock.default_value) * 0.70
            base = node.inputs.get("Base Color")
            if base is not None:
                for link in list(base.links):
                    nt.links.remove(link)
                base.default_value = (0.006, 0.008, 0.016, 1.0)

try:
    sc.view_settings.look = "AgX - Punchy"
except Exception as exc:  # noqa: BLE001
    print("LOOK not set:", exc)
print("LOOK", sc.view_settings.view_transform, "|", sc.view_settings.look)

renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), [1, 40, 80], samples=48)
print("RENDERS", renders)

finish(CASE_DIR, "gallery_carousel", ops, modeled, a, renders,
       notes="环形画廊：blender-modeling 建模阶梯圆台/10 柱柱廊/金色环梁/青色地面光环，mgkit carousel(8 张图卡) + camera_shake(handheld) + dof(f/2.8)。",
       extra={"title": "旋转画廊 / Gallery Carousel"})
print("ALL_OK")