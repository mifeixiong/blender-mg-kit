import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(CASE_DIR))
from _case_lib import *

PREVIEW = os.environ.get("LIQUID_PREVIEW", "") == "1"
_fr = os.environ.get("LIQUID_FRAMES", "")
FRAMES = [int(x) for x in _fr.split(",") if x.strip()] if _fr else [16, 55, 96]
SAMPLES = int(os.environ.get("LIQUID_SAMPLES", "64"))


# ------------------------------------------------------------------ helpers
def hex_lin(h):
    h = h.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return [((c / 12.92) if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) for c in rgb]


def add_geo(op, args):
    name = args["name"]
    res = g(op, args)
    if isinstance(res, dict) and res.get("ok") is False:
        raise RuntimeError("geo.%s failed for %s: %r" % (op, name, res))
    if bpy.data.objects.get(name) is None:
        raise RuntimeError("geo.%s did not create %s: %r" % (op, name, res))
    modeled.append(name)
    return name


def weld_closed_sweep(name, merge_mm=1.0):
    """sweep close_path=True 会复制起点环形成闭合缝；焊接重复点并清退化面，得到干净环面。"""
    ob = bpy.data.objects.get(name)
    if ob is None or ob.type != "MESH":
        raise RuntimeError("weld: missing mesh %s" % name)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=float(merge_mm) / 1000.0)
    # seam quads collapse to 2 unique verts after welding -> drop them explicitly
    degen = [f for f in bm.faces if len(set(f.verts)) < len(f.verts)]
    if degen:
        bmesh.ops.delete(bm, geom=degen, context="FACES_ONLY")
    bmesh.ops.dissolve_degenerate(bm, dist=float(merge_mm) / 1000.0, edges=bm.edges[:])
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def add_sweep(name, path, profile, coll, close=False, cap=True):
    rr = sw("build", {"name": name, "path": path, "profile": profile,
                      "close_path": close, "cap": cap, "collection": coll})
    if not rr.get("ok"):
        raise RuntimeError("sweep failed for %s: %r" % (name, rr))
    if close:
        weld_closed_sweep(rr["name"], 4.0)
    modeled.append(rr["name"])
    return rr["name"]


def circle_xy(cx, cy, cz, radius, count=112):
    return [[cx + radius * math.cos(2.0 * math.pi * i / count),
             cy + radius * math.sin(2.0 * math.pi * i / count), cz] for i in range(count)]


def arch_points(W, H, y, inset=0.0, n=44, drop=0.06):
    pts = []
    for i in range(n + 1):
        t = math.pi * i / n
        x = -(W / 2.0 - inset) * math.cos(t)
        z = (H - inset) * math.sin(t) - drop
        pts.append([x, y, z])
    return pts


def arch_band_profile(W_out, H_out, W_in, H_in, n=36):
    outer = [(-(W_out / 2.0) * math.cos(math.pi * i / n), H_out * math.sin(math.pi * i / n)) for i in range(n + 1)]
    inner = [(-(W_in / 2.0) * math.cos(math.pi * i / n), H_in * math.sin(math.pi * i / n)) for i in range(n + 1)]
    return outer + list(reversed(inner))


def _gradient_chain(nt, em_input, axis, lo, hi, stops, y_loc=-220):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-980, y_loc)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-780, y_loc)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (-580, y_loc)
    mr.clamp = True
    mr.inputs["From Min"].default_value = float(lo)
    mr.inputs["From Max"].default_value = float(hi)
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-360, y_loc)
    els = ramp.color_ramp.elements
    while len(els) > 1:
        els.remove(els[-1])
    els[0].position = stops[0][0]
    els[0].color = (stops[0][1][0], stops[0][1][1], stops[0][1][2], 1.0)
    for pos, col in stops[1:]:
        e = els.new(pos)
        e.color = (col[0], col[1], col[2], 1.0)
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    nt.links.new(sep.outputs[axis], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em_input)
    return ramp


def make_unlit_gradient(name, stops, strength, axis="X", lo=-2.4, hi=2.4):
    """unlit 纯 Emission 材质 + Object 坐标渐变（沿世界 X/Y 从深青到蓝紫）。"""
    c0 = stops[0][1]
    build_material(name, "unlit", base_color=[c0[0], c0[1], c0[2], 1.0], strength=strength)
    m = bpy.data.materials[name]
    nt = m.node_tree
    em = next(n for n in nt.nodes if n.type == "EMISSION")
    em.inputs["Strength"].default_value = float(strength)
    _gradient_chain(nt, em.inputs["Color"], axis, lo, hi, stops)
    return m


def add_hologram_gradient(name, stops, strength, axis="X", lo=-2.8, hi=2.8):
    m = bpy.data.materials[name]
    nt = m.node_tree
    em = next(n for n in nt.nodes if n.type == "EMISSION")
    em.inputs["Strength"].default_value = float(strength)
    _gradient_chain(nt, em.inputs["Color"], axis, lo, hi, stops, y_loc=-420)
    return m


def add_principled_gradient(name, stops, strength, axis="X", lo=-6.0, hi=6.0):
    m = bpy.data.materials[name]
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Emission Strength"].default_value = float(strength)
    ramp = _gradient_chain(nt, bsdf.inputs["Emission Color"], axis, lo, hi, stops, y_loc=-420)
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def build_world_volume(color, strength, fog_color, fog_density, aniso=0.55):
    world = add_world(color, strength)
    world.use_nodes = True
    nt = world.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_WORLD")
    scat = next((n for n in nt.nodes if n.type == "VOLUME_SCATTER"), None)
    if scat is None:
        scat = nt.nodes.new("ShaderNodeVolumeScatter")
        nt.links.new(scat.outputs["Volume"], out.inputs["Volume"])
    scat.inputs["Color"].default_value = (fog_color[0], fog_color[1], fog_color[2], 1.0)
    scat.inputs["Density"].default_value = float(fog_density)
    scat.inputs["Anisotropy"].default_value = float(aniso)
    return world


# ------------------------------------------------------------------ scene
sc = reset_scene()
g = geo()
sw = sweep()
modeled = []

CORRIDOR = "COL_Liquid_Corridor"
HERO = "COL_Liquid_Hero"
STAGE = "COL_Liquid_Stage"

# palette: molten gold -> champagne -> rose (warm "liquid gold" lounge, no blue/purple)
EMBER = hex_lin("#ff8a1f")
GOLD = hex_lin("#ffc24a")
ROSE = hex_lin("#ff4f7e")
BLUSH = hex_lin("#ff9ab8")

STOPS_X = [(0.0, EMBER), (0.42, GOLD), (0.78, ROSE), (1.0, BLUSH)]
STOPS_Y = [(0.0, EMBER), (0.45, GOLD), (0.80, ROSE), (1.0, BLUSH)]

# corridor layout (metres): arches along +Y, orb between arch 3 and 4
ARCH_W, ARCH_H = 4.4, 3.6
ARCH_Y = [0.4, 3.0, 5.6, 8.2, 10.8, 13.4]
ORB_Y = 6.2

# ------------------------------------------------------------------ materials
build_material("M_Liquid_Floor", "metal_paint", base_color=[0.020, 0.012, 0.010, 1.0],
               metallic=0.92, roughness=0.060, bump=0.006, scale=30)
build_material("M_Liquid_Pool", "metal_paint", base_color=[0.028, 0.016, 0.012, 1.0],
               metallic=0.92, roughness=0.028, bump=0.003, scale=14)
build_material("M_Liquid_Rib", "metal_paint", base_color=[0.075, 0.042, 0.026, 1.0],
               metallic=0.90, roughness=0.240, bump=0.015, scale=60)
build_material("M_Liquid_Shoe", "metal_paint", base_color=[0.040, 0.024, 0.016, 1.0],
               metallic=0.88, roughness=0.320, bump=0.020, scale=80)
build_material("M_Liquid_Drop", "metal_paint", base_color=[0.60, 0.34, 0.18, 1.0],
               metallic=0.95, roughness=0.050, bump=0.0)
build_material("M_Liquid_Plinth", "metal_paint", base_color=[0.050, 0.030, 0.020, 1.0],
               metallic=0.90, roughness=0.180, bump=0.010, scale=70)

make_unlit_gradient("M_Liquid_RibGlow", STOPS_X, 2.2, "X", -2.2, 2.2)
make_unlit_gradient("M_Liquid_Halo", STOPS_X, 2.8, "X", -1.35, 1.35)
make_unlit_gradient("M_Liquid_Rim", STOPS_X, 2.0, "X", -2.3, 2.3)
make_unlit_gradient("M_Liquid_Line", STOPS_Y, 1.6, "Y", 0.4, 13.4)
make_unlit_gradient("M_Liquid_Portal", [(0.0, ROSE), (0.5, GOLD), (1.0, EMBER)], 0.72, "Z", 0.0, 2.9)
build_material("M_Liquid_Veil", "hologram", base_color=[0.95, 0.55, 0.30, 1.0], alpha=0.09, strength=0.26)
add_hologram_gradient("M_Liquid_Veil", STOPS_X, 0.26, "X", -2.6, 2.6)

# ------------------------------------------------------------------ stage floor + pool
add_geo("box", {"name": "GEO_Liquid_Floor", "xr": (-12.0, 12.0), "yr": (-11.0, 22.0),
                "zr": (-0.08, 0.0), "bevel_mm": 0, "coll": STAGE})
add_geo("cyl", {"name": "GEO_Liquid_Pool", "p0": (0.0, ORB_Y, -0.02), "p1": (0.0, ORB_Y, 0.010),
                "r": 2.30, "segs": 128, "bevel_mm": 3, "smooth_angle": 35, "coll": STAGE})
add_sweep("GEO_Liquid_PoolRim", circle_xy(0.0, ORB_Y, 0.018, 2.30, 112),
          {"type": "circle", "radius": 0.020, "segments": 10}, STAGE, close=True, cap=False)

# thin floor guide lines (leading lines to the vanishing point)
for side, sx in (("L", -1.0), ("R", 1.0)):
    add_geo("box", {"name": "GEO_Liquid_Guide" + side,
                    "xr": (sx * 2.58 - 0.026, sx * 2.58 + 0.026), "yr": (0.4, 13.4),
                    "zr": (0.0, 0.016), "bevel_mm": 3, "seg": 2, "smooth_angle": 40, "coll": STAGE})

# ------------------------------------------------------------------ arch corridor
for i, y in enumerate(ARCH_Y):
    k = i + 1
    rib = "GEO_Liquid_Rib%d" % k
    add_sweep(rib, arch_points(ARCH_W, ARCH_H, y, inset=0.0, n=44, drop=0.05),
              {"type": "rect", "width": 0.14, "height": 0.26}, CORRIDOR, close=False, cap=True)
    # inlaid glow line on the front face of the rib
    add_sweep("GEO_Liquid_RibGlow%d" % k,
              arch_points(ARCH_W, ARCH_H, y - 0.148, inset=0.085, n=44, drop=0.02),
              {"type": "circle", "radius": 0.028, "segments": 10}, CORRIDOR, close=False, cap=True)
    # frosted luminous membrane wrapping the rib (arch band, thin prism along Y)
    add_geo("prism", {"name": "GEO_Liquid_Veil%d" % k,
                      "profile": arch_band_profile(ARCH_W + 0.56, ARCH_H + 0.22, ARCH_W - 0.06, ARCH_H - 0.05, 36),
                      "axis": "Y", "a0": y + 0.16, "a1": y + 0.20, "coll": CORRIDOR,
                      "bevel_mm": 0, "smooth_angle": 55})
    # base shoes
    for side, sx in (("L", -1.0), ("R", 1.0)):
        add_geo("box", {"name": "GEO_Liquid_Shoe%d%s" % (k, side),
                        "xr": (sx * (ARCH_W / 2.0) - 0.30, sx * (ARCH_W / 2.0) + 0.30),
                        "yr": (y - 0.30, y + 0.30), "zr": (0.0, 0.15),
                        "bevel_mm": 10, "seg": 2, "smooth_angle": 40, "coll": CORRIDOR})

# ------------------------------------------------------------------ hero: plinth + liquid drop + halo rings
add_geo("cyl", {"name": "GEO_Liquid_Plinth", "p0": (0.0, ORB_Y, 0.010), "p1": (0.0, ORB_Y, 0.160),
                "r": 0.72, "r2": 0.60, "segs": 72, "bevel_mm": 10, "smooth_angle": 35, "coll": HERO})
add_sweep("GEO_Liquid_PlinthRing", circle_xy(0.0, ORB_Y, 0.168, 0.635, 72),
          {"type": "circle", "radius": 0.016, "segments": 10}, HERO, close=True, cap=False)

DROP_Z = [1.00, 1.02, 1.10, 1.24, 1.44, 1.66, 1.90, 2.14, 2.38, 2.60, 2.80, 2.95, 3.05, 3.10, 3.12]
DROP_R = [0.022, 0.21, 0.36, 0.52, 0.64, 0.70, 0.68, 0.60, 0.50, 0.38, 0.26, 0.16, 0.085, 0.035, 0.012]
rings = []
for z, r in zip(DROP_Z, DROP_R):
    rings.append([(r * math.cos(2.0 * math.pi * j / 64), ORB_Y + r * math.sin(2.0 * math.pi * j / 64), z)
                  for j in range(64)])
add_geo("loft", {"name": "GEO_Liquid_Drop", "rings": rings, "coll": HERO,
                 "bevel_mm": 0, "smooth_angle": 62})

HALOS = [
    ("GEO_Liquid_Halo1", 0.98, 1.52, (12.0, -8.0, 0.0)),
    ("GEO_Liquid_Halo2", 1.18, 2.02, (-10.0, 9.0, 0.0)),
    ("GEO_Liquid_Halo3", 1.36, 2.48, (15.0, 12.0, 0.0)),
]
for name, radius, z, rot in HALOS:
    add_sweep(name, circle_xy(0.0, 0.0, 0.0, radius, 112),
              {"type": "circle", "radius": 0.020, "segments": 10}, HERO, close=True, cap=False)
    ob = bpy.data.objects[name]
    ob.rotation_euler = (math.radians(rot[0]), math.radians(rot[1]), math.radians(rot[2]))
    ob.location = (0.0, ORB_Y, z)

# luminous arch-shaped portal filling the last arch opening (light at the end of the corridor)
portal_profile = [(-(1.7) * math.cos(math.pi * i / 30), 2.9 * math.sin(math.pi * i / 30)) for i in range(31)]
add_geo("prism", {"name": "GEO_Liquid_Portal", "profile": portal_profile, "axis": "Y",
                  "a0": 14.18, "a1": 14.22, "coll": STAGE, "bevel_mm": 0, "smooth_angle": 50})

# ------------------------------------------------------------------ apply materials
apply_material("M_Liquid_Floor", ["GEO_Liquid_Floor"])
apply_material("M_Liquid_Pool", ["GEO_Liquid_Pool"])
apply_material("M_Liquid_Rim", ["GEO_Liquid_PoolRim", "GEO_Liquid_PlinthRing"])
apply_material("M_Liquid_Line", ["GEO_Liquid_GuideL", "GEO_Liquid_GuideR"])
apply_material("M_Liquid_Portal", ["GEO_Liquid_Portal"])
apply_material("M_Liquid_Plinth", ["GEO_Liquid_Plinth"])
apply_material("M_Liquid_Drop", ["GEO_Liquid_Drop"])
ribs, glows, veils, shoes, halos = [], [], [], [], []
for i in range(len(ARCH_Y)):
    k = i + 1
    ribs.append("GEO_Liquid_Rib%d" % k)
    glows.append("GEO_Liquid_RibGlow%d" % k)
    veils.append("GEO_Liquid_Veil%d" % k)
    shoes += ["GEO_Liquid_Shoe%dL" % k, "GEO_Liquid_Shoe%dR" % k]
apply_material("M_Liquid_Rib", ribs)
apply_material("M_Liquid_Shoe", shoes)
apply_material("M_Liquid_Veil", veils)
apply_material("M_Liquid_Halo", [h[0] for h in HALOS])
apply_material("M_Liquid_RibGlow", glows)

# ------------------------------------------------------------------ audit
a = audit_objects(modeled)
print("AUDIT verdict", a.get("verdict"), "state", a.get("state"), "objects", len(modeled))
if a.get("verdict") != "pass":
    print("AUDIT_TOTALS", json.dumps(a.get("totals"), ensure_ascii=False))
    for o in a.get("objects", []):
        if o.get("state") != "pass":
            print("AUDIT_PAIRS", o.get("name"), o.get("self_intersection_pairs"))
            print("AUDIT_BAD", o.get("name"), "state", o.get("state"), "boundary", o.get("boundary_edges"),
                  "nonmanifold", o.get("nonmanifold_edges"), "degen", o.get("degenerate_faces"),
                  "selfint", o.get("self_intersections"), "normals", o.get("normals_state"))

# ------------------------------------------------------------------ mgkit treatment
ops = run_mgkit([
    {"op": "liquid_flow", "params": {"count": 6, "length": 10.0, "thickness": 0.020, "color": "#ff8a1f",
                                     "speed": 0.50, "turbulence": 0.35, "material": "emissive",
                                     "spread": 2.60, "seed": 5}},
    {"op": "particle_field", "params": {"count": 150, "emitter": "sphere", "spread": 3.8, "size": 0.008,
                                         "shape": "sphere", "colors": ["#ffd28a", "#ff9a5a", "#ff6f8a", "#fff0d0"],
                                         "emission": 1.3, "turbulence": 0.5, "swirl": 0.30, "speed": 0.9,
                                         "wind": [0.15, 0.0, 0.08], "gravity": 0.08, "seed": 7}},
    {"op": "camera_move", "params": {"move": "push_in", "origin": "default", "target": [0.0, 5.3, 1.45],
                                     "distance": 15.5, "height": 0.60, "azimuth": 3.0, "amount": 0.07,
                                     "duration": 3.2, "ease": "in_out", "lens": 40.0, "start_frame": 0}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.02, "rotation": 0.12, "seed": 2}},
    {"op": "dof", "params": {"focus_distance": 16.4, "fstop": 2.8, "blades": 7}},
], {"seed": 11, "fps": 30, "frames": [1, 150], "resolution": [1280, 720]})
for r in ops:
    print("OP", r["op"], r["summary"])

# liquid ribbons: weave across the corridor between the ribs and over the pool, ember->gold->rose along X
lf = bpy.data.objects.get("Particles_LiquidFlow")
if lf is not None:
    lf.rotation_euler = (0.28, 0.0, 0.0)
    lf.location = (0.0, 6.2, 0.38)
    lf.scale = (1.0, 1.0, 0.19)
    lf_mat = next((m for m in bpy.data.materials if m.name.startswith("Particles_Liquid_Emissive")), None)
    if lf_mat is not None:
        add_principled_gradient(lf_mat.name, STOPS_Y, 0.9, "X", -5.0, 5.0)
        print("RIBBON material", lf_mat.name)

# particle dust: lift and pull back into the corridor mid-air
pf = bpy.data.objects.get("Particles_Field")
if pf is not None:
    pf.location = (0.0, 6.2, 2.0)
    pf.scale = (1.0, 1.15, 0.85)

# ------------------------------------------------------------------ world + fog + lighting (after mgkit, which resets World)
build_world_volume((0.016, 0.009, 0.006), 0.18, (0.70, 0.42, 0.28), 0.008, 0.55)


def add_area_v(name, loc, target, power, size, color, vol=1.0, spec=1.0):
    ob = add_area(name, loc, target, power=power, size=size, color=color)
    ob.data.volume_factor = float(vol)
    ob.data.specular_factor = float(spec)
    return ob


# warm light rig (low specular weight so mirror floor reflects the glowing arches, not softbox rectangles)
add_area_v("L_Liquid_Back", (0.0, 17.5, 3.3), (0.0, 2.0, 1.6), 1000, 4.0, (1.00, 0.60, 0.32), vol=1.0, spec=0.0)
add_area_v("L_Liquid_RimL", (-6.2, 8.2, 1.8), (0.0, 5.4, 1.9), 420, 2.0, (1.00, 0.58, 0.24), vol=0.0, spec=0.0)
add_area_v("L_Liquid_RimR", (6.2, 6.6, 2.0), (0.0, 5.4, 1.9), 460, 2.0, (1.00, 0.30, 0.42), vol=0.0, spec=0.0)
add_area_v("L_Liquid_Top", (0.0, 5.4, 7.8), (0.0, 5.4, 0.0), 120, 6.0, (1.00, 0.80, 0.60), vol=0.0, spec=0.0)
add_area_v("L_Liquid_Warm", (-2.2, ORB_Y - 2.0, 0.50), (0.0, ORB_Y, 1.9), 230, 3.0, (1.00, 0.45, 0.18), vol=0.15, spec=0.0)
add_area_v("L_Liquid_Key", (-5.2, -4.6, 5.2), (0.0, 2.2, 1.6), 380, 3.2, (1.00, 0.86, 0.72), vol=0.0, spec=0.0)

# EEVEE quality: volumetric fog + screen-space raytraced reflections
ee = sc.eevee
for k, v in (("use_volumetric_shadows", True), ("volumetric_end", 48.0), ("volumetric_start", 0.05),
             ("volumetric_samples", 64), ("volumetric_tile_size", "8"), ("use_volume_custom_range", True),
             ("volumetric_sample_distribution", 0.75), ("use_raytracing", True),
             ("ray_tracing_method", "SCREEN")):
    try:
        setattr(ee, k, v)
    except Exception as exc:
        print("EEVEE_SET_FAIL", k, exc)

# richer contrast/saturation under AgX
try:
    sc.view_settings.look = "AgX - Medium High Contrast"
except Exception as exc:
    print("LOOK_SET_FAIL", exc)

# ------------------------------------------------------------------ debug hide (preview only)
_hide = [s.strip() for s in os.environ.get("LIQUID_HIDE", "").split(",") if s.strip()]
for nm in _hide:
    for ob in bpy.data.objects:
        if ob.name == nm or (nm.endswith("*") and ob.name.startswith(nm[:-1])):
            ob.hide_render = True
            print("HIDDEN", ob.name)

# ------------------------------------------------------------------ render stills
if PREVIEW:
    renders = render_stills(os.path.join(CASE_DIR, "_preview_{frame}.png"), FRAMES, samples=SAMPLES)
    print("PREVIEW_RENDERS", renders)
else:
    renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), FRAMES, samples=SAMPLES)
    print("RENDERS", renders)
    finish(CASE_DIR, "liquid_lounge", ops, modeled, a, renders,
           notes="Liquid Lounge V2: immersive warm 'liquid gold' light corridor — 6 sweep-built bronze arch ribs with inlaid ember-to-gold-to-rose emission grooves and frosted holographic membranes, mirror-water floor and pool, suspended rose-gold liquid-metal drop with three tilted halo rings, warm volumetric backlight fog and glowing portal arch; mgkit liquid_flow ribbons, particle dust, push-in camera, handheld shake and DOF.",
           extra={"title": "液态光廊 / Liquid Lounge",
                  "renders_frames": FRAMES,
                  "lights": sorted(o.name for o in bpy.data.objects if o.type == "LIGHT"),
                  "materials": sorted(m.name for m in bpy.data.materials if m.name.startswith("M_Liquid_"))})
print("ALL_OK")
