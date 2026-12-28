"""Award Night / 荣耀之夜 — showcase case (blender-modeling runtime + mgkit ops).

Re-runnable headless build: hero trophy + 3-tier podium via geo()/sweep(), materials via
build_material(), then mgkit line_growth / light_trails / particle_field / camera_move /
camera_shake / dof, three 1280x720 stills, case.blend + case.json.
"""
import json
import math
import os
import sys

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(CASE_DIR))
from _case_lib import *  # noqa: E402,F401
import bmesh  # noqa: E402
import bpy  # noqa: E402

sc = reset_scene()
g = geo()
RAD = math.radians


def ring(z, r, segs=64):
    return [(r * math.cos(2.0 * math.pi * i / segs), r * math.sin(2.0 * math.pi * i / segs), z) for i in range(segs)]


def star_profile(cx, cz, r_out, r_in, n=5):
    pts = []
    for i in range(2 * n):
        ang = math.pi / 2.0 + i * math.pi / n
        r = r_out if i % 2 == 0 else r_in
        pts.append((cx + r * math.cos(ang), cz + r * math.sin(ang)))
    return pts


def catmull_rom(pts, samples_per_seg=6):
    """Smooth interpolating spline through 3D control points (for the handle sweep path)."""
    P = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(samples_per_seg):
            t = k / float(samples_per_seg)
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                   + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in range(3)))
    out.append(tuple(pts[-1]))
    return out


def fix_normals(name):
    ob = bpy.data.objects[name]
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()


def make_torus(name, center, R, r, major=64, minor=16):
    """Welded closed torus built with bmesh (clean manifold, no seam duplicates)."""
    bm = bmesh.new()
    grid = []
    for i in range(major):
        a = 2.0 * math.pi * i / major
        ca, sa = math.cos(a), math.sin(a)
        ringv = []
        for j in range(minor):
            b = 2.0 * math.pi * j / minor
            rr = R + r * math.cos(b)
            ringv.append(bm.verts.new((center[0] + rr * ca, center[1] + rr * sa, center[2] + r * math.sin(b))))
        grid.append(ringv)
    for i in range(major):
        i2 = (i + 1) % major
        for j in range(minor):
            j2 = (j + 1) % minor
            bm.faces.new((grid[i][j], grid[i2][j], grid[i2][j2], grid[i][j2]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.update()
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    coll = bpy.data.collections.get("COL_geo") or sc.collection
    coll.objects.link(ob)
    return ob


def set_emission(mat_name, color, strength):
    """Runtime emission preset loses color/strength (node attribute clash) -> write the sockets directly."""
    m = bpy.data.materials[mat_name]
    for n in m.node_tree.nodes:
        if n.bl_idname == "ShaderNodeEmission":
            n.inputs["Color"].default_value = (float(color[0]), float(color[1]), float(color[2]), 1.0)
            n.inputs["Strength"].default_value = float(strength)
            n.color = (float(color[0]), float(color[1]), float(color[2]))


def add_strip_light(name, loc, target, power=300.0, width=0.4, height=2.6, color=(1.0, 1.0, 1.0)):
    data = bpy.data.lights.new(name, type="AREA")
    data.shape = "RECTANGLE"
    data.size = float(width)
    data.size_y = float(height)
    data.energy = float(power)
    data.color = color
    obj = bpy.data.objects.new(name, data)
    sc.collection.objects.link(obj)
    obj.location = loc
    look_at(obj, target)
    return obj


def build_stage_world():
    """Dark studio-gradient world: warm horizon band for reflections + atmosphere."""
    world = bpy.data.worlds.get("Case_World") or bpy.data.worlds.new("Case_World")
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = -1.0
    mr.inputs["From Max"].default_value = 1.0
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    stops = [(0.15, (0.004, 0.005, 0.010)), (0.35, (0.010, 0.010, 0.018)), (0.45, (0.026, 0.020, 0.018)),
             (0.495, (0.040, 0.029, 0.021)), (0.56, (0.050, 0.040, 0.032)), (0.64, (0.10, 0.08, 0.06)),
             (0.72, (0.17, 0.13, 0.09)), (0.80, (0.12, 0.09, 0.065)), (0.88, (0.04, 0.04, 0.045)),
             (1.0, (0.004, 0.005, 0.012))]
    el = ramp.color_ramp.elements
    el[0].position = stops[0][0]
    el[0].color = (stops[0][1][0], stops[0][1][1], stops[0][1][2], 1.0)
    el[1].position = stops[-1][0]
    el[1].color = (stops[-1][1][0], stops[-1][1][1], stops[-1][1][2], 1.0)
    for pos, col in stops[1:-1]:
        e = el.new(pos)
        e.color = (col[0], col[1], col[2], 1.0)
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
    sc.world = world
    return world


# ============================================================ materials
build_material("M_AwardNight_Gold", "metal_paint", base_color=[1.0, 0.54, 0.09, 1.0], metallic=0.92,
               roughness=0.13, scale=6.0, bump=0.0)
build_material("M_AwardNight_GoldBright", "metal_paint", base_color=[1.0, 0.68, 0.22, 1.0], metallic=0.92,
               roughness=0.14, scale=7.0, bump=0.02)
build_material("M_AwardNight_Obsidian", "plastic", base_color=[0.006, 0.007, 0.012, 1.0], metallic=0.0,
               roughness=0.20, scale=4.0, bump=0.02)
build_material("M_AwardNight_Podium", "metal_paint", base_color=[0.006, 0.007, 0.014, 1.0], metallic=0.50,
               roughness=0.45, scale=2.5, bump=0.03)
build_material("M_AwardNight_Top", "plastic", base_color=[0.005, 0.006, 0.011, 1.0], metallic=0.0,
               roughness=0.45, scale=3.0, bump=0.02)
build_material("M_AwardNight_Floor", "metal_paint", base_color=[0.006, 0.007, 0.012, 1.0], metallic=0.35,
               roughness=0.35, scale=1.2, bump=0.015)
build_material("M_AwardNight_Glow", "unlit", base_color=[1.0, 0.56, 0.18, 1.0], strength=3.2)
set_emission("M_AwardNight_Glow", (1.0, 0.50, 0.14), 2.2)
build_material("M_AwardNight_Inner", "plastic", base_color=[0.004, 0.003, 0.002, 1.0], metallic=0.0,
               roughness=0.88, scale=8.0, bump=0.0)
def set_principled(mat_name, **inputs):
    for _n in bpy.data.materials[mat_name].node_tree.nodes:
        if _n.bl_idname == "ShaderNodeBsdfPrincipled":
            for _k, _v in inputs.items():
                if _k in _n.inputs:
                    _n.inputs[_k].default_value = _v


set_principled("M_AwardNight_Top", **{"Roughness": 0.80, "Specular IOR Level": 0.05})
set_principled("M_AwardNight_Podium", **{"Specular IOR Level": 0.30})
set_principled("M_AwardNight_Obsidian", **{"Roughness": 0.25, "Specular IOR Level": 0.25})
set_principled("M_AwardNight_Floor", **{"Specular IOR Level": 0.35})

# kill dielectric specular on the dark cup interior so it reads as a shadowed hollow
for _n in bpy.data.materials["M_AwardNight_Inner"].node_tree.nodes:
    if _n.bl_idname == "ShaderNodeBsdfPrincipled":
        for _k in ("Specular IOR Level", "Specular"):
            if _k in _n.inputs:
                _n.inputs[_k].default_value = 0.0

# ============================================================ podium (2.4 x 1.6 x 0.5)
g("box", {"name": "GEO_AwardNight_Podium_Base", "xr": (-1.20, 1.20), "yr": (-0.80, 0.80), "zr": (0.0, 0.18),
          "bevel_mm": 14, "seg": 3, "smooth_angle": 35})
g("box", {"name": "GEO_AwardNight_Podium_Mid", "xr": (-1.05, 1.05), "yr": (-0.68, 0.68), "zr": (0.18, 0.36),
          "bevel_mm": 10, "seg": 3, "smooth_angle": 35})
g("box", {"name": "GEO_AwardNight_Podium_Top", "xr": (-0.90, 0.90), "yr": (-0.58, 0.58), "zr": (0.36, 0.50),
          "bevel_mm": 10, "seg": 3, "smooth_angle": 35})

# gold trim frame on the mid-tier ledge, hugging the top tier
trim_objs = []
for tag, xr, yr in (("Front", (-1.0, 1.0), (-0.645, -0.605)), ("Back", (-1.0, 1.0), (0.605, 0.645)),
                    ("Left", (-0.965, -0.925), (-0.605, 0.605)), ("Right", (0.925, 0.965), (-0.605, 0.605))):
    n = "GEO_AwardNight_Trim_" + tag
    g("box", {"name": n, "xr": xr, "yr": yr, "zr": (0.36, 0.376), "bevel_mm": 3, "seg": 2})
    trim_objs.append(n)

# glowing under-line around the base of the mid tier
glow_objs = []
for tag, xr, yr in (("Front", (-1.085, 1.085), (-0.715, -0.682)), ("Back", (-1.085, 1.085), (0.682, 0.715)),
                    ("Left", (-1.088, -1.052), (-0.682, 0.682)), ("Right", (1.052, 1.088), (-0.682, 0.682))):
    n = "GEO_AwardNight_Glow_" + tag
    g("box", {"name": n, "xr": xr, "yr": yr, "zr": (0.18, 0.195)})
    glow_objs.append(n)

# front plaque with a dark engraving inlay
g("box", {"name": "GEO_AwardNight_Plaque", "xr": (-0.32, 0.32), "yr": (-0.815, -0.798), "zr": (0.055, 0.14),
          "bevel_mm": 5, "seg": 2, "smooth_angle": 35})
g("box", {"name": "GEO_AwardNight_PlaqueInlay", "xr": (-0.24, 0.24), "yr": (-0.822, -0.812), "zr": (0.086, 0.108),
          "bevel_mm": 2, "seg": 2})

# ============================================================ trophy (z 0.50 -> 1.965, 1.465 m tall)
g("cyl", {"name": "GEO_AwardNight_TrophyBase", "p0": (0, 0, 0.50), "p1": (0, 0, 0.645), "r": 0.37, "segs": 72,
          "bevel_mm": 14, "smooth_angle": 35})
g("cyl", {"name": "GEO_AwardNight_TrophyBaseRing", "p0": (0, 0, 0.645), "p1": (0, 0, 0.695), "r": 0.315, "segs": 72,
          "bevel_mm": 6, "smooth_angle": 35})
g("cyl", {"name": "GEO_AwardNight_TrophyPedestal", "p0": (0, 0, 0.695), "p1": (0, 0, 0.765), "r": 0.24, "r2": 0.175,
          "segs": 56, "bevel_mm": 6, "smooth_angle": 35})
g("cyl", {"name": "GEO_AwardNight_TrophyStem", "p0": (0, 0, 0.765), "p1": (0, 0, 0.985), "r": 0.048, "r2": 0.056,
          "segs": 40, "smooth_angle": 40})
knop = [(0.822, 0.050), (0.842, 0.092), (0.875, 0.110), (0.908, 0.092), (0.928, 0.050)]
g("loft", {"name": "GEO_AwardNight_TrophyKnop", "rings": [ring(z, r, 48) for z, r in knop], "smooth_angle": 60})

# goblet body: outer wall lofted from stem to flared lip (closed solid)
cup_profile = [(0.985, 0.062), (1.02, 0.082), (1.07, 0.100), (1.15, 0.124), (1.26, 0.156), (1.38, 0.196),
               (1.50, 0.242), (1.60, 0.284), (1.68, 0.320), (1.715, 0.338), (1.730, 0.326)]
g("loft", {"name": "GEO_AwardNight_TrophyCup", "rings": [ring(z, r, 72) for z, r in cup_profile], "smooth_angle": 55})
# dark inner bowl disc peeking above the lip plane (reads as a hollow cup)
g("cyl", {"name": "GEO_AwardNight_TrophyInner", "p0": (0, 0, 1.724), "p1": (0, 0, 1.738), "r": 0.314, "segs": 64,
          "smooth_angle": 40})

# rolled rim torus around the lip (welded bmesh)
make_torus("GEO_AwardNight_TrophyRim", (0.0, 0.0, 1.733), 0.334, 0.021, 64, 16)

# two handles: arcs swept from the upper cup down to the lower cup
handle_names = []
for side, tag in ((1.0, "R"), (-1.0, "L")):
    hp = [(0.20, 0.0, 1.620), (0.30, 0.0, 1.658), (0.42, 0.0, 1.668), (0.53, 0.0, 1.635), (0.60, 0.0, 1.560),
          (0.605, 0.0, 1.470), (0.545, 0.0, 1.390), (0.435, 0.0, 1.335), (0.30, 0.0, 1.300), (0.14, 0.0, 1.288)]
    path = catmull_rom([(side * x, y, z) for (x, y, z) in hp], 6)
    nm = "GEO_AwardNight_Handle_" + tag
    rr = sweep()("build", {"name": nm, "path": path,
                           "profile": {"type": "circle", "radius": 0.026, "segments": 16}, "cap": True})
    print("HANDLE", tag, rr if isinstance(rr, str) else rr.get("ok"))
    handle_names.append(nm)
for nm in handle_names:
    fix_normals(nm)

# star finial on top of the cup
g("cyl", {"name": "GEO_AwardNight_StarStem", "p0": (0, 0, 1.70), "p1": (0, 0, 1.80), "r": 0.024, "segs": 24,
          "smooth_angle": 40})
g("prism", {"name": "GEO_AwardNight_Star", "profile": star_profile(0.0, 1.86, 0.105, 0.042, 5), "axis": "Y",
            "a0": -0.036, "a1": 0.036, "bevel_mm": 5, "seg": 2, "angle_deg": 35, "smooth_angle": 35})

# ============================================================ floor
add_plane("GEO_AwardNight_Floor", (-45.0, 45.0), (-45.0, 45.0), z=0.0, material="M_AwardNight_Floor")

# ============================================================ background light bars (stage columns)
strip_objs = []
strip_specs = [(-31, 2.2, 0.060, 1.2, (1.0, 0.22, 0.008)), (-18, 3.0, 0.065, 1.6, (1.0, 0.26, 0.010)),
               (-6, 3.8, 0.075, 2.0, (1.0, 0.30, 0.012)), (6, 4.0, 0.075, 2.1, (1.0, 0.33, 0.015)),
               (18, 3.2, 0.065, 1.7, (1.0, 0.27, 0.010)), (31, 2.4, 0.060, 1.3, (1.0, 0.23, 0.008))]
R_STRIP = 4.9
CAM_AZ = 25.0
for i, (delta, height, width, strength, col) in enumerate(strip_specs):
    theta = RAD(CAM_AZ + 180.0 + delta)  # behind the trophy as seen from the camera
    cx, cy = R_STRIP * math.sin(theta), -R_STRIP * math.cos(theta)
    mname = "M_AwardNight_Strip_%02d" % i
    build_material(mname, "unlit", base_color=[col[0], col[1], col[2], 1.0], strength=strength)
    set_emission(mname, col, strength)
    nm = "GEO_AwardNight_Strip_%02d" % i
    g("box", {"name": nm, "xr": (cx - width / 2, cx + width / 2), "yr": (cy - 0.035, cy + 0.035),
              "zr": (0.04, 0.04 + height)})
    apply_material(mname, [nm])
    strip_objs.append(nm)

# ============================================================ material assignment
apply_material("M_AwardNight_Gold", ["GEO_AwardNight_TrophyBaseRing", "GEO_AwardNight_TrophyPedestal",
                                     "GEO_AwardNight_TrophyStem", "GEO_AwardNight_TrophyKnop",
                                     "GEO_AwardNight_TrophyCup", "GEO_AwardNight_StarStem",
                                     "GEO_AwardNight_Plaque"] + trim_objs + handle_names)
apply_material("M_AwardNight_GoldBright", ["GEO_AwardNight_Star"])
apply_material("M_AwardNight_Gold", ["GEO_AwardNight_TrophyRim"])
apply_material("M_AwardNight_Obsidian", ["GEO_AwardNight_TrophyBase"])
apply_material("M_AwardNight_Top", ["GEO_AwardNight_Podium_Top"])
apply_material("M_AwardNight_Podium", ["GEO_AwardNight_Podium_Base", "GEO_AwardNight_Podium_Mid"])
apply_material("M_AwardNight_Glow", glow_objs)
apply_material("M_AwardNight_Inner", ["GEO_AwardNight_PlaqueInlay", "GEO_AwardNight_TrophyInner"])

# ============================================================ lights
add_area("L_AwardNight_Key", (3.8, -5.2, 5.6), (0, 0, 1.5), power=800, size=3.0, color=(1.0, 0.86, 0.68))
add_area("L_AwardNight_Beauty", (4.8, -8.6, 7.0), (0, 0, 1.45), power=600, size=2.6, color=(1.0, 0.90, 0.80))
add_area("L_AwardNight_Fill", (-5.5, -4.5, 3.2), (0, 0, 1.2), power=380, size=5.0, color=(0.42, 0.58, 1.0))
add_area("L_AwardNight_Rim", (-3.2, 4.6, 5.0), (0, 0, 1.6), power=2000, size=2.5, color=(1.0, 0.72, 0.38))
add_area("L_AwardNight_Kicker", (4.6, 3.2, 2.8), (0, 0, 1.6), power=800, size=1.8, color=(1.0, 0.55, 0.30))
add_area("L_AwardNight_FrontFill", (2.0, -6.5, 1.3), (0, 0, 0.9), power=150, size=3.0, color=(0.75, 0.82, 1.0))
add_area("L_AwardNight_Bounce", (0.8, -3.2, 0.30), (0, 0, 1.5), power=170, size=2.0, color=(1.0, 0.85, 0.68))
add_strip_light("L_AwardNight_SpecL", (-3.0, -2.6, 2.6), (0, 0, 1.45), power=1100, width=0.22, height=3.0,
                color=(1.0, 0.88, 0.72))
add_strip_light("L_AwardNight_SpecR", (3.2, -2.4, 2.3), (0, 0, 1.45), power=700, width=0.16, height=2.6,
                color=(1.0, 0.94, 0.86))
add_strip_light("L_AwardNight_SpecFront", (2.0, -5.4, 3.2), (0, 0, 1.5), power=450, width=0.18, height=2.8,
                color=(1.0, 0.93, 0.82))
add_strip_light("L_AwardNight_SpecCool", (1.8, 2.8, 2.9), (0, 0, 1.5), power=700, width=0.30, height=2.6,
                color=(0.52, 0.68, 1.0))
add_spot("L_AwardNight_TopSpot", (0.6, -1.2, 5.6), (0, 0, 1.4), power=90, size=0.8, color=(1.0, 0.90, 0.78),
         spot_size=36.0, blend=0.55)

# ============================================================ audit (before mgkit ops)
MODELED = ["GEO_AwardNight_Podium_Base", "GEO_AwardNight_Podium_Mid", "GEO_AwardNight_Podium_Top"] + trim_objs + glow_objs + [
    "GEO_AwardNight_Plaque", "GEO_AwardNight_PlaqueInlay", "GEO_AwardNight_TrophyBase", "GEO_AwardNight_TrophyBaseRing",
    "GEO_AwardNight_TrophyPedestal", "GEO_AwardNight_TrophyStem", "GEO_AwardNight_TrophyKnop", "GEO_AwardNight_TrophyCup",
    "GEO_AwardNight_TrophyInner", "GEO_AwardNight_TrophyRim", "GEO_AwardNight_StarStem", "GEO_AwardNight_Star"] + handle_names + strip_objs
a = audit_objects(MODELED)
print("AUDIT verdict=%r state=%r ok=%r reason=%r" % (a.get("verdict"), a.get("state"), a.get("ok"), a.get("reason")))
print("AUDIT_TOTALS", json.dumps(a.get("totals"), ensure_ascii=False))
bad_objs = [info for info in a.get("objects", []) if info.get("state") != "pass"]
for info in bad_objs:
    print("AUDIT_BAD", json.dumps({k: info.get(k) for k in ("name", "state", "state_detail", "boundary_edges", "nonmanifold_edges",
                                                             "degenerate_faces", "loose_verts", "loose_edges", "self_intersections",
                                                             "normals_inverted", "normals_state", "normals_outward", "closed", "signed_volume", "empty")}, ensure_ascii=False))
audit_digest = {"verdict": a.get("verdict"), "reason": a.get("reason"), "totals": a.get("totals"),
                "bad_objects": [info.get("name") for info in bad_objs], "count": a.get("count"), "missing": a.get("missing")}

# ============================================================ mgkit treatment
ops = run_mgkit([
    {"op": "line_growth", "params": {"shape": "spiral", "count": 4, "thickness": 0.019, "color1": "#ffc45c",
                                    "color2": "#ff6e1f", "duration": 2.4, "stagger": 0.22, "loop": False,
                                    "turbulence": 0.05, "glow": 2.6, "seed": 3}},
    {"op": "light_trails", "params": {"count": 8, "length": 3.0, "thickness": 0.024, "color": "#ffb040",
                                     "head_color": "#ffe8bc", "speed": 6.0, "taper": 2.6, "turbulence": 0.18,
                                     "bend": 1.0, "glow": 2.2, "seed": 5}},
    {"op": "particle_field", "params": {"count": 520, "emitter": "sphere", "spread": 2.6, "size": 0.014,
                                       "wind": [0.40, 0.0, 0.18], "turbulence": 0.45, "speed": 0.9, "gravity": 0.3,
                                       "shape": "shard", "colors": ["#ffc96a", "#ffe0a0", "#ff8f3a"],
                                       "emission": 2.0, "swirl": 0.65, "seed": 11}},
    {"op": "camera_move", "params": {"move": "orbit_right", "origin": "default", "target": [0, 0, 1.48],
                                    "distance": 8.7, "height": 2.0, "azimuth": 25, "angle": 8.0, "duration": 3.0,
                                    "ease": "in_out", "lens": 52}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.026, "rotation": 0.20, "seed": 2}},
    {"op": "dof", "params": {"focus_distance": 8.65, "fstop": 2.8, "blades": 7}},
], options={"seed": 0, "fps": 30, "frames": [1, 150], "resolution": [1280, 720], "engine": "eevee", "samples": 48,
            "glare": True, "view_transform": "AgX", "transparent": False})
for r in ops:
    print("OP", r["op"], r["seconds"], json.dumps(r["summary"], ensure_ascii=False)[:400])


# ---- place mgkit effect layers around the trophy
def tune(col_name, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)):
    col = bpy.data.collections.get(col_name)
    if col is None:
        print("WARN missing collection", col_name)
        return 0
    for ob in col.objects:
        ob.location = loc
        ob.rotation_euler = rot
        ob.scale = scale
    return len(col.objects)


print("TUNE LineGrowth", tune("LineGrowth", loc=(0, 0.15, 1.46), rot=(0, 0, RAD(25.0)), scale=(0.52, 1.0, 0.88)))
print("TUNE LightTrails", tune("LightTrails", loc=(0, 0.75, 1.50), rot=(0, RAD(-8.0), 0), scale=(1, 1, 1)))
pf = bpy.data.objects.get("Particles_Field")
if pf is not None:
    pf.location = (0.0, 0.90, 2.05)

# ---- dark stage world with a warm horizon band (mgkit ops reset it; set our own after)
build_stage_world()

# ============================================================ renders
try:
    sc.view_settings.look = "AgX - Medium High Contrast"
    print("LOOK", sc.view_settings.look)
except Exception as exc:
    print("LOOK fallback", exc)

FRAMES = [25, 55, 85]
# build the mgkit compositor bloom, then dial it back so bright rims do not wash out the gold
render.configure(sc, engine="eevee", samples=48, resolution=(1280, 720), glare=True, view_transform="AgX",
                 transparent=False)
for _n in bpy.data.node_groups["MG_Compositor"].nodes:
    if _n.bl_idname == "CompositorNodeGlare":
        _n.inputs["Strength"].default_value = 0.34
        _n.inputs["Size"].default_value = 0.46
        _n.inputs["Threshold"].default_value = 1.05
renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), FRAMES, engine="eevee", samples=48,
                        resolution=[1280, 720], glare=False, view_transform="AgX")
print("RENDERS", renders)

finish(CASE_DIR, "award_night", ops, MODELED, a, renders,
       notes="Award Night: hollow golden goblet trophy with star finial on a 3-tier lacquer podium, spiral gold light ribbons, warm light trails, gold confetti; 3 frames of a gentle orbit.",
       extra={"title": "荣耀之夜 / Award Night", "audit_digest": audit_digest})
print("ALL_OK")
