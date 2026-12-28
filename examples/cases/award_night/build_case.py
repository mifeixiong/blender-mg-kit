"""Award Night / 荣耀之夜 — showcase case V2 (blender-modeling runtime + mgkit ops).

Re-runnable headless build: a clean modern gold chalice on a dark stone plinth with thin gold
edges, a fine halo ring, one delicate light ribbon, a few gold flakes and a single top spotlight.
Hero geometry + materials via geo()/sweep()/build_material(), audit_mesh receipt, then mgkit
line_growth / light_trails / particle_field / camera_move / camera_shake / dof, three 1280x720
stills, case.blend + case.json.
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
MODELED = []


def mk(fn, **params):
    r = g(fn, params)
    MODELED.append(params["name"])
    return r


def ring(z, r, segs=64):
    return [(r * math.cos(2.0 * math.pi * i / segs), r * math.sin(2.0 * math.pi * i / segs), z) for i in range(segs)]


def star_profile(cx, cz, r_out, r_in, n=5):
    pts = []
    for i in range(2 * n):
        ang = math.pi / 2.0 + i * math.pi / n
        r = r_out if i % 2 == 0 else r_in
        pts.append((cx + r * math.cos(ang), cz + r * math.sin(ang)))
    return pts


def fix_normals(name):
    ob = bpy.data.objects[name]
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()


def set_emission(mat_name, color, strength):
    """Runtime emission preset loses color/strength -> write the Emission sockets directly."""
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


def principled(mat_name):
    for n in bpy.data.materials[mat_name].node_tree.nodes:
        if n.bl_idname == "ShaderNodeBsdfPrincipled":
            return n
    return None


def clean_principled(mat_name, **inputs):
    """Drop preset texture links on the given Principled sockets and set plain values."""
    m = bpy.data.materials[mat_name]
    p = principled(mat_name)
    if p is None:
        return
    for key, val in inputs.items():
        sock = p.inputs.get(key)
        if sock is None:
            continue
        for lk in list(sock.links):
            m.node_tree.links.remove(lk)
        sock.default_value = val


def build_stone(mat_name, dark, light, rough_lo=0.16, rough_hi=0.34, noise_scale=2.3):
    """Dark honed stone: low-contrast marbling in base colour + roughness variation."""
    m = bpy.data.materials[mat_name]
    nt = m.node_tree
    p = principled(mat_name)
    for key in ("Base Color", "Roughness", "Metallic"):
        sock = p.inputs.get(key)
        if sock is not None:
            for lk in list(sock.links):
                nt.links.remove(lk)
    p.inputs["Metallic"].default_value = 0.15
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.noise_dimensions = "3D"
    noise.inputs["Scale"].default_value = float(noise_scale)
    noise.inputs["Detail"].default_value = 7.0
    noise.inputs["Roughness"].default_value = 0.62
    noise.inputs["Distortion"].default_value = 0.6
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    els = ramp.color_ramp.elements
    els[0].position = 0.38
    els[0].color = (dark[0], dark[1], dark[2], 1.0)
    els[1].position = 0.66
    els[1].color = (light[0], light[1], light[2], 1.0)
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], p.inputs["Base Color"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.interpolation_type = "SMOOTHSTEP"
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.34
    mr.inputs["From Max"].default_value = 0.70
    mr.inputs["To Min"].default_value = float(rough_lo)
    mr.inputs["To Max"].default_value = float(rough_hi)
    nt.links.new(noise.outputs["Fac"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], p.inputs["Roughness"])


def build_cove_material(mat_name):
    """Seamless studio cove: glossy dark floor -> matte wall, with a warm halo painted on the wall."""
    m = bpy.data.materials[mat_name]
    nt = m.node_tree
    p = principled(mat_name)
    for key in ("Base Color", "Roughness", "Metallic", "Emission Color", "Emission Strength", "Specular IOR Level"):
        sock = p.inputs.get(key)
        if sock is not None:
            for lk in list(sock.links):
                nt.links.remove(lk)
    p.inputs["Base Color"].default_value = (0.008, 0.009, 0.013, 1.0)
    p.inputs["Metallic"].default_value = 0.0
    p.inputs["Specular IOR Level"].default_value = 0.55
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    # radial halo around the wall point that sits behind the trophy from the camera (x=-1.8, z=2.30)
    dx = nt.nodes.new("ShaderNodeMath")
    dx.operation = "ADD"
    dx.inputs[1].default_value = 1.8
    nt.links.new(sep.outputs["X"], dx.inputs[0])
    dz = nt.nodes.new("ShaderNodeMath")
    dz.operation = "SUBTRACT"
    dz.inputs[1].default_value = 2.30
    nt.links.new(sep.outputs["Z"], dz.inputs[0])
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(dx.outputs[0], comb.inputs[0])
    nt.links.new(dz.outputs[0], comb.inputs[2])
    length = nt.nodes.new("ShaderNodeVectorMath")
    length.operation = "LENGTH"
    nt.links.new(comb.outputs[0], length.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.interpolation_type = "SMOOTHSTEP"
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 4.4
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    nt.links.new(length.outputs["Value"], mr.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    stops = [(0.0, (0.40, 0.215, 0.070)), (0.12, (0.235, 0.120, 0.038)), (0.30, (0.072, 0.038, 0.014)),
             (0.52, (0.018, 0.014, 0.010)), (0.76, (0.004, 0.004, 0.007)), (1.0, (0.0, 0.0, 0.0))]
    els = ramp.color_ramp.elements
    els[0].position = stops[0][0]
    els[0].color = (stops[0][1][0], stops[0][1][1], stops[0][1][2], 1.0)
    els[1].position = stops[-1][0]
    els[1].color = (stops[-1][1][0], stops[-1][1][1], stops[-1][1][2], 1.0)
    for pos, col in stops[1:-1]:
        e = els.new(pos)
        e.color = (col[0], col[1], col[2], 1.0)
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    # keep the halo on the wall / upper cove: fade emission out toward the floor
    zm = nt.nodes.new("ShaderNodeMapRange")
    zm.interpolation_type = "SMOOTHSTEP"
    zm.clamp = True
    zm.inputs["From Min"].default_value = 0.15
    zm.inputs["From Max"].default_value = 1.35
    zm.inputs["To Min"].default_value = 0.0
    zm.inputs["To Max"].default_value = 1.0
    nt.links.new(sep.outputs["Z"], zm.inputs["Value"])
    zcomb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(zm.outputs["Result"], zcomb.inputs[0])
    nt.links.new(zm.outputs["Result"], zcomb.inputs[1])
    nt.links.new(zm.outputs["Result"], zcomb.inputs[2])
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = "MULTIPLY"
    nt.links.new(ramp.outputs["Color"], mul.inputs[0])
    nt.links.new(zcomb.outputs[0], mul.inputs[1])
    nt.links.new(mul.outputs[0], p.inputs["Emission Color"])
    p.inputs["Emission Strength"].default_value = 1.0
    # roughness from the surface normal: glossy where it faces up (floor), matte on the wall
    geo_n = nt.nodes.new("ShaderNodeNewGeometry")
    nsep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo_n.outputs["Normal"], nsep.inputs[0])
    nabs = nt.nodes.new("ShaderNodeMath")
    nabs.operation = "ABSOLUTE"
    nt.links.new(nsep.outputs["Z"], nabs.inputs[0])
    rmap = nt.nodes.new("ShaderNodeMapRange")
    rmap.interpolation_type = "SMOOTHSTEP"
    rmap.clamp = True
    rmap.inputs["From Min"].default_value = 0.30
    rmap.inputs["From Max"].default_value = 0.95
    rmap.inputs["To Min"].default_value = 0.62
    rmap.inputs["To Max"].default_value = 0.08
    nt.links.new(nabs.outputs[0], rmap.inputs["Value"])
    nt.links.new(rmap.outputs["Result"], p.inputs["Roughness"])


def build_cove(name, half_w=30.0, y_front=-30.0, y_curve=5.0, radius=2.4, z_top=12.0, arc_steps=24):
    """One seamless mesh: floor -> quarter-circle cove -> tall back wall (normals face the set)."""
    prof = [(y_front, 0.0)]
    for i in range(arc_steps + 1):
        a = -math.pi / 2.0 + (math.pi / 2.0) * i / arc_steps
        prof.append((y_curve + radius * math.cos(a), radius + radius * math.sin(a)))
    prof.append((y_curve + radius, z_top))
    bm = bmesh.new()
    rows = [(bm.verts.new((-half_w, y, z)), bm.verts.new((half_w, y, z))) for (y, z) in prof]
    for i in range(len(rows) - 1):
        a0, b0 = rows[i]
        a1, b1 = rows[i + 1]
        bm.faces.new((a0, b0, b1, a1))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.update()
    for poly in me.polygons:
        poly.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    sc.collection.objects.link(ob)
    return ob


def build_dark_world(color=(0.012, 0.011, 0.012), strength=0.35):
    world = bpy.data.worlds.get("Case_World") or bpy.data.worlds.new("Case_World")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs[0].default_value = (color[0], color[1], color[2], 1.0)
        bg.inputs[1].default_value = float(strength)
    sc.world = world
    return world

# ============================================================ materials
build_material("M_AwardNight_Gold", "metal_paint", base_color=[1.0, 0.68, 0.26, 1.0], metallic=0.96,
               roughness=0.10, scale=3.0, bump=0.0)
clean_principled("M_AwardNight_Gold", **{"Base Color": (1.0, 0.68, 0.26, 1.0), "Metallic": 0.96, "Roughness": 0.10})
build_material("M_AwardNight_GoldSatin", "metal_paint", base_color=[0.92, 0.55, 0.17, 1.0], metallic=0.95,
               roughness=0.17, scale=3.0, bump=0.0)
clean_principled("M_AwardNight_GoldSatin", **{"Base Color": (0.92, 0.55, 0.17, 1.0), "Metallic": 0.95, "Roughness": 0.17})
build_material("M_AwardNight_Stone", "metal_paint", base_color=[0.012, 0.013, 0.018, 1.0], metallic=0.15,
               roughness=0.25, scale=2.0, bump=0.0)
build_stone("M_AwardNight_Stone", (0.004, 0.005, 0.007), (0.013, 0.014, 0.018), 0.18, 0.36, 2.3)
clean_principled("M_AwardNight_Stone", **{"Specular IOR Level": 0.30})
build_material("M_AwardNight_StoneDark", "metal_paint", base_color=[0.007, 0.008, 0.012, 1.0], metallic=0.12,
               roughness=0.30, scale=2.0, bump=0.0)
build_stone("M_AwardNight_StoneDark", (0.004, 0.005, 0.008), (0.011, 0.012, 0.016), 0.22, 0.40, 3.1)
clean_principled("M_AwardNight_StoneDark", **{"Specular IOR Level": 0.30})
build_material("M_AwardNight_Cove", "metal_paint", base_color=[0.008, 0.009, 0.013, 1.0], metallic=0.0,
               roughness=0.2, scale=1.0, bump=0.0)
build_cove_material("M_AwardNight_Cove")
build_material("M_AwardNight_Inner", "plastic", base_color=[0.003, 0.0025, 0.002, 1.0], metallic=0.0,
               roughness=0.9, scale=8.0, bump=0.0)
clean_principled("M_AwardNight_Inner", **{"Base Color": (0.003, 0.0025, 0.002, 1.0), "Roughness": 0.9,
                                          "Specular IOR Level": 0.0})
build_material("M_AwardNight_Halo", "unlit", base_color=[1.0, 0.68, 0.30, 1.0], strength=2.0)
set_emission("M_AwardNight_Halo", (1.0, 0.56, 0.19), 0.95)

# ============================================================ plinth: dark stone, thin gold edges
mk("box", name="GEO_AwardNight_PlinthBase", xr=(-0.66, 0.66), yr=(-0.54, 0.54), zr=(0.0, 0.10), bevel_mm=10, seg=3,
   smooth_angle=35)
mk("box", name="GEO_AwardNight_PlinthColumn", xr=(-0.43, 0.43), yr=(-0.43, 0.43), zr=(0.10, 0.762), bevel_mm=8, seg=3,
   smooth_angle=35)
mk("box", name="GEO_AwardNight_PlinthReveal", xr=(-0.447, 0.447), yr=(-0.447, 0.447), zr=(0.10, 0.118), bevel_mm=2,
   seg=2, smooth_angle=35)
mk("box", name="GEO_AwardNight_PlinthCollar", xr=(-0.445, 0.445), yr=(-0.445, 0.445), zr=(0.762, 0.786), bevel_mm=2,
   seg=2, smooth_angle=35)
mk("box", name="GEO_AwardNight_PlinthTop", xr=(-0.425, 0.425), yr=(-0.425, 0.425), zr=(0.782, 0.800), bevel_mm=5,
   seg=2, smooth_angle=35)
mk("box", name="GEO_AwardNight_Nameplate", xr=(-0.135, 0.135), yr=(-0.436, -0.428), zr=(0.600, 0.612), bevel_mm=2,
   seg=2, smooth_angle=35)

# ============================================================ trophy: clean modern chalice, no handles (z 0.80 -> 2.16)
mk("cyl", name="GEO_AwardNight_TrophyFoot", p0=(0, 0, 0.800), p1=(0, 0, 0.842), r=0.235, segs=96, bevel_mm=10,
   smooth_angle=35)
mk("cyl", name="GEO_AwardNight_TrophyFootStep", p0=(0, 0, 0.842), p1=(0, 0, 0.880), r=0.185, segs=80, bevel_mm=6,
   smooth_angle=35)
mk("cyl", name="GEO_AwardNight_TrophyNeck", p0=(0, 0, 0.880), p1=(0, 0, 0.945), r=0.115, r2=0.062, segs=64,
   bevel_mm=5, smooth_angle=35)
mk("cyl", name="GEO_AwardNight_TrophyStem", p0=(0, 0, 0.945), p1=(0, 0, 1.245), r=0.044, r2=0.052, segs=48,
   bevel_mm=3, smooth_angle=40)
knop = [(1.075, 0.044), (1.095, 0.066), (1.125, 0.080), (1.155, 0.066), (1.175, 0.044)]
mk("loft", name="GEO_AwardNight_TrophyKnop", rings=[ring(z, r, 56) for z, r in knop], smooth_angle=60)
cup_profile = [(1.245, 0.050), (1.275, 0.072), (1.320, 0.105), (1.380, 0.145), (1.450, 0.185), (1.530, 0.220),
               (1.620, 0.248), (1.710, 0.268), (1.800, 0.281), (1.870, 0.290), (1.915, 0.299), (1.932, 0.306),
               (1.940, 0.294)]
# 28 flat facets -> crisp vertical highlight bands on polished gold
mk("loft", name="GEO_AwardNight_TrophyCup", rings=[ring(z, r, 28) for z, r in cup_profile], smooth_angle=8)
mk("cyl", name="GEO_AwardNight_TrophyInner", p0=(0, 0, 1.9455), p1=(0, 0, 1.953), r=0.289, segs=80, smooth_angle=40)


def make_torus(name, center, R, r, major=96, minor=14):
    """Welded closed torus via bmesh (clean manifold, no seam duplicates)."""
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


make_torus("GEO_AwardNight_TrophyRim", (0.0, 0.0, 1.951), 0.301, 0.017, 96, 14)
MODELED.append("GEO_AwardNight_TrophyRim")
make_torus("GEO_AwardNight_CupCollar", (0.0, 0.0, 1.262), 0.068, 0.013, 64, 12)
MODELED.append("GEO_AwardNight_CupCollar")
mk("cyl", name="GEO_AwardNight_FinialStem", p0=(0, 0, 1.953), p1=(0, 0, 2.025), r=0.015, segs=24, smooth_angle=40)
mk("prism", name="GEO_AwardNight_Star", profile=star_profile(0.0, 2.075, 0.088, 0.038, 5), axis="Y", a0=-0.014,
   a1=0.014, bevel_mm=3, seg=2, angle_deg=35, smooth_angle=35)

# ============================================================ halo ring behind the trophy (sweep, welded seam)
HALO_C = (0.0, 0.72, 1.68)
HALO_R = 0.90
halo_path = [(HALO_C[0] + HALO_R * math.cos(2.0 * math.pi * i / 96), HALO_C[1],
              HALO_C[2] + HALO_R * math.sin(2.0 * math.pi * i / 96)) for i in range(97)]
rr = sweep()("build", {"name": "GEO_AwardNight_Halo", "path": halo_path,
                       "profile": {"type": "circle", "radius": 0.010, "segments": 12}, "cap": True})
print("HALO", rr if isinstance(rr, str) else rr.get("ok"))
# weld the first/last cap rings together so the closed ring has no seam gap
_ob = bpy.data.objects["GEO_AwardNight_Halo"]
_bm = bmesh.new()
_bm.from_mesh(_ob.data)
_caps = [f for f in _bm.faces if len(f.verts) < 4]  # triangle-fan end caps
print("HALO_CAPS", len(_caps))
bmesh.ops.delete(_bm, geom=_caps, context="FACES_ONLY")
_loose_e = [e for e in _bm.edges if not e.link_faces]
_loose_v = [v for v in _bm.verts if not v.link_edges]
bmesh.ops.delete(_bm, geom=_loose_e, context="EDGES")
bmesh.ops.delete(_bm, geom=_loose_v, context="VERTS")
bmesh.ops.remove_doubles(_bm, verts=_bm.verts, dist=0.0008)
bmesh.ops.recalc_face_normals(_bm, faces=_bm.faces)
_bm.to_mesh(_ob.data)
_bm.free()
_ob.data.update()
MODELED.append("GEO_AwardNight_Halo")

# ============================================================ floor
build_cove("GEO_AwardNight_Cove").data.materials.append(bpy.data.materials["M_AwardNight_Cove"])

# ============================================================ material assignment
apply_material("M_AwardNight_Gold", ["GEO_AwardNight_TrophyFoot", "GEO_AwardNight_TrophyFootStep",
                                     "GEO_AwardNight_TrophyNeck", "GEO_AwardNight_TrophyStem",
                                     "GEO_AwardNight_TrophyKnop", "GEO_AwardNight_TrophyCup",
                                     "GEO_AwardNight_TrophyRim", "GEO_AwardNight_CupCollar",
                                     "GEO_AwardNight_FinialStem"])
apply_material("M_AwardNight_GoldSatin", ["GEO_AwardNight_PlinthReveal", "GEO_AwardNight_PlinthCollar",
                                          "GEO_AwardNight_Nameplate", "GEO_AwardNight_Star"])
apply_material("M_AwardNight_Stone", ["GEO_AwardNight_PlinthColumn", "GEO_AwardNight_PlinthTop"])
apply_material("M_AwardNight_StoneDark", ["GEO_AwardNight_PlinthBase"])
apply_material("M_AwardNight_Inner", ["GEO_AwardNight_TrophyInner"])
apply_material("M_AwardNight_Halo", ["GEO_AwardNight_Halo"])

# ============================================================ lights: one key, cool fill, warm rims, top spot
add_area("L_AwardNight_Key", (3.0, -4.2, 4.2), (0, 0, 1.55), power=820, size=3.0, color=(1.0, 0.87, 0.72))
add_area("L_AwardNight_Beauty", (-1.8, -5.2, 3.2), (0, 0, 1.75), power=320, size=2.6, color=(1.0, 0.86, 0.70))
add_area("L_AwardNight_Fill", (-4.0, -4.6, 2.2), (0, 0, 1.4), power=120, size=4.0, color=(0.42, 0.56, 1.0))
add_area("L_AwardNight_RimL", (-2.4, 2.9, 3.9), (0, 0, 1.7), power=1050, size=1.4, color=(1.0, 0.72, 0.40))
add_area("L_AwardNight_TopSoft", (0.0, -1.2, 5.2), (0, 0, 1.75), power=260, size=1.6, color=(1.0, 0.88, 0.72))
add_area("L_AwardNight_RimR", (2.9, 2.6, 2.6), (0, 0, 1.6), power=450, size=1.0, color=(1.0, 0.82, 0.58))
add_area("L_AwardNight_FrontFill", (1.0, -6.0, 1.2), (0, 0, 0.9), power=70, size=3.0, color=(0.70, 0.78, 1.0))
add_area("L_AwardNight_FloorWash", (0.0, -3.2, 4.8), (0, 0.4, 0.0), power=320, size=5.0, color=(1.0, 0.82, 0.62))
add_area("L_AwardNight_CupBounce", (-1.6, -4.0, 1.2), (0, 0, 1.45), power=110, size=2.2, color=(1.0, 0.80, 0.54))
add_area("L_AwardNight_FrontSoft", (0.3, -6.2, 3.0), (0, 0, 1.9), power=170, size=3.0, color=(1.0, 0.86, 0.70))
add_area("L_AwardNight_BaseKick", (0.6, -3.0, 0.35), (0, -0.5, 0.08), power=45, size=1.2, color=(1.0, 0.82, 0.60))
add_strip_light("L_AwardNight_SpecL", (-2.9, -3.2, 2.5), (0, 0, 1.5), power=200, width=0.16, height=2.8,
                color=(1.0, 0.90, 0.78))
add_strip_light("L_AwardNight_SpecR", (3.1, -3.0, 2.2), (0, 0, 1.5), power=150, width=0.12, height=2.6,
                color=(1.0, 0.95, 0.88))
add_spot("L_AwardNight_TopSpot", (0.20, 0.3, 7.0), (0, 0, 0.8), power=5200, size=0.5, color=(1.0, 0.90, 0.78),
         spot_size=32.0, blend=0.85)

# ============================================================ audit (before mgkit ops)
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
    {"op": "line_growth", "params": {"shape": "spiral", "count": 1, "thickness": 0.005, "color1": "#f2b75c",
                                    "color2": "#f2b75c", "duration": 2.2, "stagger": 0.0, "loop": False,
                                    "turbulence": 0.03, "glow": 1.1, "seed": 7}},
    {"op": "light_trails", "params": {"count": 1, "length": 1.4, "thickness": 0.008, "color": "#ffb64f",
                                     "head_color": "#ffe2b0", "speed": 3.6, "taper": 3.6, "turbulence": 0.06,
                                     "bend": 0.4, "glow": 0.85, "seed": 9}},
    {"op": "particle_field", "params": {"count": 155, "emitter": "box", "spread": 1.35, "size": 0.0085,
                                       "wind": [0.16, 0.0, 0.05], "turbulence": 0.18, "speed": 0.50, "gravity": 0.06,
                                       "shape": "shard", "colors": ["#e8b257", "#ffd489", "#c9943f"],
                                       "emission": 0.95, "swirl": 0.22, "seed": 17}},
    {"op": "camera_move", "params": {"move": "orbit_right", "origin": "default", "target": [0, 0, 1.42],
                                    "distance": 8.6, "height": 0.36, "azimuth": 13, "angle": 5.0, "duration": 3.0,
                                    "ease": "in_out", "lens": 52}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.010, "rotation": 0.06, "scale": 28, "seed": 2}},
    {"op": "dof", "params": {"focus_distance": 8.6, "fstop": 2.4, "blades": 9}},
], options={"seed": 0, "fps": 30, "frames": [1, 150], "resolution": [1280, 720], "engine": "eevee", "samples": 64,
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


print("TUNE LineGrowth", tune("LineGrowth", loc=(0, 0.70, 1.70), rot=(0, 0, RAD(13.0)), scale=(0.84, 1.0, 0.66)))
print("TUNE LightTrails", tune("LightTrails", loc=(0, 2.60, 2.62), rot=(0, 0, 0), scale=(1.0, 0.5, 0.5)))
pf = bpy.data.objects.get("Particles_Field")
if pf is not None:
    pf.location = (0.0, 1.4, 3.00)

# ---- dark halo world (mgkit ops reset the world; set ours after)
build_dark_world()

# ============================================================ renders
try:
    sc.view_settings.look = "AgX - Medium High Contrast"
    print("LOOK", sc.view_settings.look)
except Exception as exc:
    print("LOOK fallback", exc)

FRAMES = [25, 55, 85]
render.configure(sc, engine="eevee", samples=64, resolution=(1280, 720), glare=True, view_transform="AgX",
                 transparent=False)
for _n in bpy.data.node_groups["MG_Compositor"].nodes:
    if _n.bl_idname == "CompositorNodeGlare":
        _n.inputs["Strength"].default_value = 0.20
        _n.inputs["Size"].default_value = 0.42
        _n.inputs["Threshold"].default_value = 1.20
renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), FRAMES, engine="eevee", samples=64,
                        resolution=[1280, 720], glare=False, view_transform="AgX")
print("RENDERS", renders)

finish(CASE_DIR, "award_night", ops, MODELED, a, renders,
       notes="Award Night V2: clean modern gold chalice on a dark stone plinth with thin gold edges and a fine halo ring; one delicate light ribbon, a few gold flakes, single top spotlight, large light ratio; 3 frames of a gentle orbit.",
       extra={"title": "荣耀之夜 / Award Night", "audit_digest": audit_digest})
print("ALL_OK")