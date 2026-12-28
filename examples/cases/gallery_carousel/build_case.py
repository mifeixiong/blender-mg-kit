"""Gallery Carousel V2 — museum opening key visual (旋转画廊 / 美术馆开幕主视觉).

blender-modeling runtime builds the portico gallery: dark stone floor + two-tier circular
plinth, four slender metal columns with gold capitals, an arc ring beam with a cyan
light line, inlaid light rings and a soft gradient backdrop wall. mgkit adds the six-card
art carousel (bespoke generated artworks), restrained dust, handheld shake and shallow DOF.
Re-runnable headless via blender_run(kind="headless", script_file=...).
"""
import math
import os
import sys

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(CASE_DIR))
sys.path.insert(0, CASE_DIR)
from _case_lib import *  # noqa: E402,F401,F403

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
import card_art  # noqa: E402

sc = reset_scene()


# ---------------------------------------------------------------- helpers
def enable_eevee_raytracing():
    ee = sc.eevee
    for attr, val in (("use_raytracing", True), ("use_ssr", True), ("use_gtao", True),
                      ("use_shadows", True), ("shadow_ray_count", 2), ("shadow_step_count", 8)):
        try:
            setattr(ee, attr, val)
        except Exception:
            pass
    try:
        ro = ee.ray_tracing_options
        for attr, val in (("resolution_scale", "1"), ("screen_trace_quality", 0.85),
                          ("screen_trace_thickness", 0.15), ("use_denoise", True)):
            try:
                setattr(ro, attr, val)
            except Exception:
                pass
    except Exception as exc:
        print("EEVEE_RT_OPT", exc)
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception as exc:
        print("LOOK", exc)


enable_eevee_raytracing()
g = geo()
sw = sweep()

COLL = "GalleryCarousel"
P = "GEO_GalleryCarousel_"
M = "M_GalleryCarousel_"

# ---------------------------------------------------------------- dimensions (m)
CARD_COUNT = 6
CARD_R = 2.55
CARD_W, CARD_H = 1.633, 2.45            # 2:3 portrait cards
CARD_Z = 2.00                           # card centre height above floor
STAGE_ROT = math.radians(-4.0)          # resting rotation offset of the carousel
STEP1_H, STEP2_H = 0.12, 0.18
TOP = STEP1_H + STEP2_H                 # 0.30 — top of the circular plinth
PLINTH_R1, PLINTH_R2 = 3.85, 3.30
COL_RING = 5.00
COL_AZ = [28.0, 56.0, -28.0, -56.0]     # front portico: inner pair + outer pair
COL_H = 3.33                            # top of abacus
ARCH_Z = 3.46                           # centreline of the arc ring beam
ARCH_AZ = 56.0
BACKDROP_Y = 17.0

modeled = []


def keep(ob):
    name = ob.name if hasattr(ob, "name") else str(ob)
    modeled.append(name)
    return name


def add_geo(op, args):
    name = args["name"]
    res = g(op, args)
    if isinstance(res, dict) and res.get("ok") is False:
        raise RuntimeError("geo.%s failed for %s: %r" % (op, name, res))
    if bpy.data.objects.get(name) is None:
        raise RuntimeError("geo.%s did not create %s: %r" % (op, name, res))
    modeled.append(name)
    return name


def cyl(name, p0, p1, r, r2=None, segs=48, bevel_mm=0.0, smooth=36.0, coll=COLL):
    kw = {"name": P + name, "p0": p0, "p1": p1, "r": r, "segs": segs,
          "coll": coll, "smooth_angle": smooth}
    if r2 is not None:
        kw["r2"] = r2
    if bevel_mm:
        kw["bevel_mm"] = bevel_mm
    return add_geo("cyl", kw)


def box(name, xr, yr, zr, bevel_mm=0.0, seg=2, coll=COLL):
    return add_geo("box", {"name": P + name, "xr": xr, "yr": yr, "zr": zr,
                           "bevel_mm": bevel_mm, "seg": seg, "smooth_angle": 35, "coll": coll})


def weld_closed_sweep(name, merge_mm=1.0):
    """sweep close_path=True duplicates the first ring; weld it and clean degenerate faces."""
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
    weld_closed_sweep(r["name"], 1.0)
    modeled.append(r["name"])
    return r["name"]


def arc(name, radius, z, minor, az0, az1, pts=97, pseg=16):
    """Open arc beam springing from the outer capitals; cap=True, no duplicate first point."""
    path = []
    for i in range(pts):
        a = math.radians(az0 + (az1 - az0) * i / float(pts - 1))
        path.append([radius * math.sin(a), -radius * math.cos(a), z])
    r = sw("build", {"name": P + name, "path": path,
                     "profile": {"type": "circle", "radius": minor, "segments": pseg},
                     "close_path": False, "cap": True, "collection": COLL})
    if not r.get("ok"):
        raise RuntimeError("sweep failed for %s: %r" % (name, r))
    ob = bpy.data.objects[r["name"]]
    for p in ob.data.polygons:
        p.use_smooth = True
    modeled.append(r["name"])
    return r["name"]


def set_emission(name, color, strength, mix=None):
    """material_build emission preset leaves node sockets at defaults; write them directly."""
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


def add_strip(name, loc, target, power=200.0, sx=0.8, sy=2.0, color=(1.0, 1.0, 1.0), diffuse=1.0):
    data = bpy.data.lights.new(name, type="AREA")
    data.energy = float(power)
    data.color = color
    try:
        data.diffuse_factor = float(diffuse)
    except Exception:
        pass
    try:
        data.shape = "RECTANGLE"
        data.size = float(sx)
        data.size_y = float(sy)
    except Exception:
        data.size = float(max(sx, sy))
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = loc
    look_at(obj, target)
    return obj


def build_backdrop_material(name, cx=0.0, cz=4.9, sx=12.0, sz=9.4):
    """unlit radial gradient: warm amber core behind the carousel -> deep teal-black edges."""
    m = bpy.data.materials[name]
    nt = m.node_tree
    em = next((n for n in nt.nodes if n.type == "EMISSION"), None)
    if em is None:
        raise RuntimeError("backdrop: no Emission node")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    dx = nt.nodes.new("ShaderNodeMath"); dx.operation = "SUBTRACT"
    nt.links.new(sep.outputs["X"], dx.inputs[0]); dx.inputs[1].default_value = float(cx)
    dxd = nt.nodes.new("ShaderNodeMath"); dxd.operation = "DIVIDE"
    nt.links.new(dx.outputs[0], dxd.inputs[0]); dxd.inputs[1].default_value = float(sx)
    dz = nt.nodes.new("ShaderNodeMath"); dz.operation = "SUBTRACT"
    nt.links.new(sep.outputs["Z"], dz.inputs[0]); dz.inputs[1].default_value = float(cz)
    dzd = nt.nodes.new("ShaderNodeMath"); dzd.operation = "DIVIDE"
    nt.links.new(dz.outputs[0], dzd.inputs[0]); dzd.inputs[1].default_value = float(sz)
    x2 = nt.nodes.new("ShaderNodeMath"); x2.operation = "MULTIPLY"
    nt.links.new(dxd.outputs[0], x2.inputs[0]); nt.links.new(dxd.outputs[0], x2.inputs[1])
    z2 = nt.nodes.new("ShaderNodeMath"); z2.operation = "MULTIPLY"
    nt.links.new(dzd.outputs[0], z2.inputs[0]); nt.links.new(dzd.outputs[0], z2.inputs[1])
    add = nt.nodes.new("ShaderNodeMath"); add.operation = "ADD"
    nt.links.new(x2.outputs[0], add.inputs[0]); nt.links.new(z2.outputs[0], add.inputs[1])
    r = nt.nodes.new("ShaderNodeMath"); r.operation = "SQRT"
    nt.links.new(add.outputs[0], r.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    while len(el) > 1:
        el.remove(el[-1])
    el[0].position = 0.0
    el[0].color = (0.52, 0.23, 0.088, 1.0)
    e1 = el.new(0.30); e1.color = (0.16, 0.072, 0.038, 1.0)
    e2 = el.new(0.60); e2.color = (0.040, 0.056, 0.066, 1.0)
    e3 = el.new(0.90); e3.color = (0.020, 0.044, 0.062, 1.0)
    e4 = el.new(1.20); e4.color = (0.014, 0.030, 0.046, 1.0)
    nt.links.new(r.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = 1.15
    return m


# ================================================================== geometry
# dark polished stone floor (closed slab)
add_geo("box", {"name": P + "Floor", "xr": (-18.0, 18.0), "yr": (-14.0, 24.0),
                "zr": (-0.12, 0.0), "bevel_mm": 0, "coll": COLL})

# two-tier circular plinth
add_geo("cyl", {"name": P + "PlinthLower", "p0": (0.0, 0.0, 0.0), "p1": (0.0, 0.0, STEP1_H),
                "r": PLINTH_R1, "r2": PLINTH_R1 - 0.02, "segs": 160, "bevel_mm": 10,
                "smooth_angle": 35, "coll": COLL})
add_geo("cyl", {"name": P + "PlinthUpper", "p0": (0.0, 0.0, STEP1_H), "p1": (0.0, 0.0, TOP),
                "r": PLINTH_R2, "r2": PLINTH_R2 - 0.02, "segs": 160, "bevel_mm": 10,
                "smooth_angle": 35, "coll": COLL})

# inlaid rings: gold hairlines + cyan light strips (the ground light band)
ring("RingGoldTop", PLINTH_R2 - 0.08, TOP + 0.004, 0.013, pts=160, pseg=12)
ring("RingCyanStep", 3.62, STEP1_H + 0.004, 0.020, pts=160, pseg=14)
ring("RingGoldStep", PLINTH_R1 - 0.045, STEP1_H + 0.004, 0.012, pts=160, pseg=12)
ring("RingTrackCyan", CARD_R, TOP + 0.004, 0.017, pts=144, pseg=14)
ring("RingTrackGold", CARD_R - 0.12, TOP + 0.003, 0.007, pts=144, pseg=10)

# front portico: four columns (inner pair + outer pair)
for i, az_deg in enumerate(COL_AZ):
    az = math.radians(az_deg)
    sx, sy = math.sin(az), -math.cos(az)
    cx, cy = COL_RING * sx, COL_RING * sy
    t = "%02d" % i
    cyl("ColBase_" + t, (cx, cy, 0.0), (cx, cy, 0.10), 0.215, r2=0.205, segs=48, bevel_mm=6.0)
    cyl("ColBaseRing_" + t, (cx, cy, 0.10), (cx, cy, 0.135), 0.168, segs=48, bevel_mm=3.0)
    cyl("ColShaft_" + t, (cx, cy, 0.135), (cx, cy, 3.14), 0.118, r2=0.094, segs=48)
    cyl("ColBandLo_" + t, (cx, cy, 0.55), (cx, cy, 0.59), 0.119, segs=48, bevel_mm=2.0)
    cyl("ColBandHi_" + t, (cx, cy, 2.86), (cx, cy, 2.90), 0.104, segs=48, bevel_mm=2.0)
    cyl("ColNeck_" + t, (cx, cy, 3.14), (cx, cy, 3.205), 0.103, segs=48, bevel_mm=2.5)
    cyl("ColEchinus_" + t, (cx, cy, 3.205), (cx, cy, 3.27), 0.103, r2=0.168, segs=48, bevel_mm=3.0)
    box("ColAbacus_" + t, (cx - 0.19, cx + 0.19), (cy - 0.19, cy + 0.19), (3.27, COL_H), bevel_mm=4.0)

# arc ring beam + slim cyan light line under it
arc("ArchBeam", COL_RING, ARCH_Z, 0.080, -ARCH_AZ, ARCH_AZ, pts=97, pseg=16)
arc("ArchLight", COL_RING - 0.012, ARCH_Z - 0.098, 0.011, -(ARCH_AZ - 1.5), ARCH_AZ - 1.5, pts=89, pseg=10)

# soft gradient backdrop wall behind everything (closed slab)
add_geo("box", {"name": P + "Backdrop", "xr": (-22.0, 22.0), "yr": (BACKDROP_Y, BACKDROP_Y + 0.25),
                "zr": (0.0, 17.0), "bevel_mm": 0, "coll": COLL})

# ================================================================== materials
build_material(M + "Floor", "metal_paint", base_color=[0.006, 0.007, 0.009, 1.0],
               metallic=0.0, roughness=0.16, bump=0.012, scale=18, variation=0.0)
build_material(M + "Stone", "metal_paint", base_color=[0.016, 0.017, 0.020, 1.0],
               metallic=0.32, roughness=0.24, bump=0.06, scale=16, variation=0.0)
build_material(M + "StoneTop", "metal_paint", base_color=[0.010, 0.011, 0.013, 1.0],
               metallic=0.45, roughness=0.24, bump=0.035, scale=24, variation=0.0)
build_material(M + "Shaft", "metal_paint", base_color=[0.030, 0.030, 0.034, 1.0],
               metallic=0.92, roughness=0.22, bump=0.0, variation=0.0)
build_material(M + "Gold", "metal_paint", base_color=[0.88, 0.60, 0.25, 1.0],
               metallic=1.0, roughness=0.17, bump=0.0, variation=0.0)
build_material(M + "GoldSatin", "metal_paint", base_color=[0.74, 0.48, 0.19, 1.0],
               metallic=1.0, roughness=0.30, bump=0.015, scale=200, variation=0.0)
build_material(M + "Cyan", "emission", color=[0.06, 0.62, 0.95, 1.0], strength=3.4, mix=0.95)
build_material(M + "CyanSoft", "emission", color=[0.05, 0.50, 0.85, 1.0], strength=2.2, mix=0.95)
build_material(M + "Backdrop", "unlit", base_color=[0.01, 0.01, 0.012, 1.0], strength=1.0)

set_emission(M + "Cyan", (0.06, 0.62, 0.95), 3.4, mix=0.95)
set_emission(M + "CyanSoft", (0.05, 0.50, 0.85), 2.2, mix=0.95)
build_backdrop_material(M + "Backdrop")

apply_material(M + "Floor", [P + "Floor"])
apply_material(M + "Stone", [P + "PlinthLower"] + [P + "ColBase_%02d" % i for i in range(len(COL_AZ))])
apply_material(M + "StoneTop", [P + "PlinthUpper"])
apply_material(M + "Shaft", [P + "ColShaft_%02d" % i for i in range(len(COL_AZ))])
gold_objs = [P + "RingGoldTop", P + "RingGoldStep", P + "RingTrackGold", P + "ArchBeam"]
for i in range(len(COL_AZ)):
    t = "%02d" % i
    gold_objs += [P + "ColBaseRing_" + t, P + "ColNeck_" + t, P + "ColEchinus_" + t, P + "ColAbacus_" + t]
apply_material(M + "Gold", gold_objs)
apply_material(M + "GoldSatin", [P + "ColBandLo_%02d" % i for i in range(len(COL_AZ))] +
               [P + "ColBandHi_%02d" % i for i in range(len(COL_AZ))])
apply_material(M + "Cyan", [P + "RingCyanStep", P + "ArchLight"])
apply_material(M + "CyanSoft", [P + "RingTrackCyan"])
apply_material(M + "Backdrop", [P + "Backdrop"])

# polished stone, not a mirror: tame the dielectric specular so big softbox reflections
# do not bloom on the foreground floor, while emissive rings still reflect softly
floor_m = bpy.data.materials.get(M + "Floor")
if floor_m is not None and floor_m.node_tree is not None:
    for nd in floor_m.node_tree.nodes:
        if nd.type == "BSDF_PRINCIPLED":
            sp = nd.inputs.get("Specular IOR Level")
            if sp is not None:
                sp.default_value = 0.10

# ================================================================== camera (low + wide)
cam_data = bpy.data.cameras.new("MG_Camera")
cam_data.lens = 24.0
cam_data.sensor_width = 36.0
cam = bpy.data.objects.new("MG_Camera", cam_data)
sc.collection.objects.link(cam)
cam.location = (0.0, -9.8, 0.95)
look_at(cam, (0.0, 0.5, 2.20))
sc.camera = cam

# ================================================================== lighting
add_world((0.003, 0.005, 0.008), 0.30)
# warm key softbox, high camera-left
add_area("L_Gal_KeyWarm", (-5.4, -7.4, 6.6), (0.0, 0.0, 2.1), power=760, size=4.5, color=(1.0, 0.80, 0.58))
# soft warm spot from high front -> card faces only, no foreground floor spill
add_spot("L_Gal_CardFill", (0.0, -6.2, 5.2), (0.0, 0.0, 2.2), power=560, size=0.8, color=(1.0, 0.80, 0.58),
         spot_size=28.0, blend=0.7)
# cool cyan rims from back-right / back-left
add_area("L_Gal_RimCyanR", (6.4, 5.2, 5.0), (0.0, 0.3, 2.3), power=2000, size=2.6, color=(0.28, 0.70, 1.0))
add_area("L_Gal_RimCyanL", (-6.8, 4.8, 4.0), (0.0, 0.3, 2.1), power=1000, size=2.2, color=(0.26, 0.64, 1.0))
# narrow vertical strips -> fine specular highlights along the metal shafts
add_strip("L_Gal_ColStripL", (-4.4, -6.4, 4.2), (-2.35, -4.4, 2.2), power=300, sx=0.26, sy=3.4, color=(1.0, 0.82, 0.60), diffuse=0.0)
add_strip("L_Gal_ColStripR", (4.6, -6.2, 4.2), (2.35, -4.4, 2.2), power=460, sx=0.28, sy=3.6, color=(0.42, 0.74, 1.0), diffuse=0.0)
# top pool over the plinth and card tops
add_spot("L_Gal_TopPool", (0.0, -0.6, 8.4), (0.0, 0.0, 2.5), power=340, size=0.6, color=(1.0, 0.86, 0.66),
         spot_size=36.0, blend=0.90)
# warm back glow behind the carousel + cool top light on the arch
add_area("L_Gal_BackWarm", (0.0, 9.0, 4.0), (0.0, 0.0, 2.4), power=620, size=5.0, color=(1.0, 0.58, 0.28))
add_area("L_Gal_ArchCool", (0.0, 6.2, 8.6), (0.0, 0.0, 3.7), power=900, size=4.0, color=(0.36, 0.72, 1.0))

# environment lights: diffuse fill only (specular=0). Otherwise their big softboxes reflect as
# bright blobs on the polished floor and blow out the card faces. Highlights come from the key
# and the two narrow specular-only column strips.
for nm in ("L_Gal_RimCyanR", "L_Gal_RimCyanL", "L_Gal_BackWarm", "L_Gal_ArchCool",
           "L_Gal_CardFill", "L_Gal_TopPool"):
    ob = bpy.data.objects.get(nm)
    if ob is not None and ob.type == "LIGHT":
        ob.data.specular_factor = 0.0

# ================================================================== audit (modeled hero geometry)
a = audit_objects(modeled)
print("AUDIT verdict=%s state=%s count=%s totals=%s" % (a.get("verdict"), a.get("state"), a.get("count"), a.get("totals")))
for row in a.get("objects", []):
    if row.get("state") != "pass":
        print("AUDIT_BAD", row.get("name"), row.get("state"), "boundary", row.get("boundary_edges"),
              "nonmanifold", row.get("nonmanifold_edges"), "degenerate", row.get("degenerate_faces"),
              "selfint", row.get("self_intersections"), "normals", row.get("normals_outward"), row.get("normals_state"))

# ================================================================== bespoke artworks + mgkit layer
art_paths = card_art.generate(os.path.join(CASE_DIR, "_cards"))
print("ART", [os.path.basename(p) for p in art_paths])

ops = run_mgkit([
    {"op": "carousel", "params": {
        "count": CARD_COUNT, "radius": CARD_R, "card_width": CARD_W, "card_height": CARD_H,
        "corner_radius": 0.035, "images": art_paths,
        "colors": ["#d9a25c", "#3fd2e4", "#e2662a", "#d9a25c", "#cf4a34", "#7a6ce0"],
        "rotation_speed": 0.10, "tilt": 6.0, "camera_distance": 9.8, "camera_height": 0.95,
        "camera_lens": 24.0, "labels": False, "glow": 0.08, "bg": "#03070a", "seed": 7}},
    {"op": "particle_field", "params": {
        "count": 110, "emitter": "ring", "spread": 3.0, "size": 0.0075, "shape": "sphere",
        "colors": ["#ffd9a8", "#ffc98a", "#fff1dc", "#7fe0ee"],
        "emission": 1.3, "turbulence": 0.28, "swirl": 0.10, "speed": 0.42,
        "wind": [0.06, 0.0, 0.03], "gravity": 0.012, "seed": 11}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.012, "rotation": 0.07, "seed": 5}},
    {"op": "dof", "params": {"focus_distance": 7.7, "fstop": 3.2, "blades": 0}},
], options={"frames": [1, 150], "fps": 30, "resolution": [1280, 720], "seed": 0})
for r in ops:
    print("OP", r["op"], r["seconds"], "s", r["summary"])

# carousel helper objects (its own floor / ring / backdrop) are replaced by the modeled gallery
for nm in ("Carousel_Floor", "Carousel_Ring", "Carousel_Backdrop"):
    ob = bpy.data.objects.get(nm)
    if ob is not None:
        me = ob.data if ob.type == "MESH" else None
        bpy.data.objects.remove(ob, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)

# lift the card ring onto the plinth and apply the resting rotation offset
stage = bpy.data.objects.new("Carousel_Stage", None)
stage.empty_display_size = 0.4
bpy.context.scene.collection.objects.link(stage)
stage.location = (0.0, 0.0, CARD_Z)
stage.rotation_euler = (0.0, 0.0, STAGE_ROT)
pivot = bpy.data.objects.get("Carousel_Pivot")
if pivot is not None:
    pivot.parent = stage
    pivot.matrix_parent_inverse = Matrix.Identity(4)
bpy.context.view_layer.update()
print("STAGE cards lifted to z=%.2f, rot=%.1f deg" % (CARD_Z, math.degrees(STAGE_ROT)))

# particle_field resets the World; restore the custom dark world afterwards
add_world((0.003, 0.005, 0.008), 0.30)
# float the sparse dust around the carousel (GN cloud is centred on the origin)
pf = bpy.data.objects.get("Particles_Field")
if pf is not None:
    pf.location = (0.0, 0.4, 2.50)
    pf.scale = (1.10, 0.90, 0.80)
    print("PARTICLES at", tuple(round(v, 2) for v in pf.location), "scale", tuple(round(v, 2) for v in pf.scale))

# subtle highlight roll-off: keep the artworks glowing but not blown out
for m in bpy.data.materials:
    if m.name.startswith("Spatial_Carousel_Img_"):
        nt = m.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is not None:
            img = next((n.image for n in nt.nodes if n.type == "TEX_IMAGE" and n.image is not None), None)
            bright = img is not None and "art_05" in img.name
            try:
                bsdf.inputs["Roughness"].default_value = 0.36
                bsdf.inputs["Coat Weight"].default_value = 0.10
                sp = bsdf.inputs.get("Specular IOR Level")
                if sp is not None:
                    sp.default_value = 0.05
                es = bsdf.inputs.get("Emission Strength")
                if es is not None:
                    es.default_value = 0.25 if bright else 0.68
            except Exception:
                pass

try:
    sc.view_settings.look = "AgX - Medium High Contrast"
except Exception as exc:
    print("LOOK not set:", exc)
try:
    sc.view_settings.exposure = 0.15
except Exception as exc:
    print("EXPOSURE not set:", exc)
print("LOOK", sc.view_settings.view_transform, "|", sc.view_settings.look, "| exposure", sc.view_settings.exposure)

# ================================================================== render stills
FRAMES = [1, 55, 110]
renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), FRAMES, samples=64)
print("RENDERS", renders)

finish(CASE_DIR, "gallery_carousel", ops, modeled, a, renders,
       notes="Gallery Carousel V2 (museum opening key visual): low wide 24mm camera; four-column front portico with gold capitals and an arc ring beam + cyan light line framing the six-card art carousel; dark polished stone floor with reflections, two-tier plinth with gold inlays and cyan light rings; bespoke numpy-generated exhibition artworks; warm key + cyan rim lighting; soft gradient backdrop; restrained dust, handheld shake, f/3.2 DOF.",
       extra={"title": "旋转画廊 / Gallery Carousel",
              "renders_frames": FRAMES,
              "artworks": [os.path.relpath(p, REPO).replace("\\", "/") for p in art_paths],
              "lights": sorted(o.name for o in bpy.data.objects if o.type == "LIGHT"),
              "materials": sorted(m.name for m in bpy.data.materials if m.name.startswith("M_GalleryCarousel_"))})
print("ALL_OK")
