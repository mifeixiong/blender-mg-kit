"""Data Core / 数据核心 — showcase case (V2, keynote-grade tech installation).

blender-modeling runtime builds the hero: five tapered, levitating gunmetal/titanium discs with
polished edge bands, cyan inlay rings and precision knurled rims, a slim glowing axis and a low
gunmetal plinth. mgkit adds a restrained 64-node cyan plexus with magenta pulses, an orbit camera
move, handheld shake and DOF. A deep blue-violet gradient backdrop with a radial halo, glossy
floor reflections and low-angle hero framing replace the old flat-grey stage.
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
FLOOR_Z = 0.50
PLEXUS_Z = 2.20
PLEXUS_SZ = 0.74
PLEXUS_SXY = 1.00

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
    """Swept ring. Open path (no repeated first point) + caps: watertight and audit-clean."""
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
build_material(M + "Gunmetal", "metal_paint", base_color=[0.030, 0.034, 0.044, 1.0], metallic=0.92, roughness=0.27, variation=0.0, bump=0.0)
build_material(M + "Titan", "metal_paint", base_color=[0.085, 0.096, 0.118, 1.0], metallic=0.95, roughness=0.22, variation=0.0, bump=0.0)
build_material(M + "Polished", "metal_paint", base_color=[0.30, 0.33, 0.39, 1.0], metallic=1.0, roughness=0.14, variation=0.0, bump=0.0)
build_material(M + "DarkTitan", "metal_paint", base_color=[0.012, 0.014, 0.020, 1.0], metallic=0.75, roughness=0.44, variation=0.0, bump=0.0)
build_material(M + "Plinth", "metal_paint", base_color=[0.038, 0.042, 0.054, 1.0], metallic=0.80, roughness=0.32, variation=0.0, bump=0.0)
build_material(M + "Cyan", "emission", color=[0.0, 0.62, 1.0, 1.0], strength=5.5)
build_material(M + "CyanSoft", "emission", color=[0.0, 0.55, 1.0, 1.0], strength=3.0)
build_material(M + "Magenta", "emission", color=[0.42, 0.05, 1.0, 1.0], strength=4.0)
build_material(M + "Axis", "emission", color=[0.20, 0.78, 1.0, 1.0], strength=8.0)


def set_emission(name, color, strength, mix=0.95):
    """The emission preset ignores color/strength (its node input names differ), so set them explicitly."""
    m = bpy.data.materials[name]
    em = next(n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeEmission")
    em.inputs["Color"].default_value = (color[0], color[1], color[2], 1.0)
    em.inputs["Strength"].default_value = float(strength)
    mx = next((n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeMixShader"), None)
    if mx is not None:
        mx.inputs[0].default_value = float(mix)


set_emission(M + "Cyan", (0.0, 0.70, 1.0), 4.0)
set_emission(M + "CyanSoft", (0.0, 0.52, 1.0), 1.7)
set_emission(M + "Magenta", (1.0, 0.07, 0.58), 3.0)
set_emission(M + "Axis", (0.28, 0.84, 1.0), 5.5)


# ------------------------------------------------------------------ stage: glossy floor + gradient backdrop
def _node_mat(name):
    m = bpy.data.materials.get(name)
    if m is not None:
        bpy.data.materials.remove(m)
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        if n.bl_idname != "ShaderNodeOutputMaterial":
            nt.nodes.remove(n)
    out = nt.nodes.get("Material Output") or nt.nodes.new("ShaderNodeOutputMaterial")
    return m, nt, out


def make_floor_material(name):
    m, nt, out = _node_mat(name)
    nodes, links = nt.nodes, nt.links
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.0045, 0.0055, 0.013, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.42
    for key, val in (("Specular IOR Level", 0.50), ("Coat Weight", 0.15), ("Coat Roughness", 0.12)):
        if key in bsdf.inputs:
            bsdf.inputs[key].default_value = val
    links.new(bsdf.outputs[0], out.inputs["Surface"])
    return m


def make_backdrop_material(name, halo_center=(0.0, 3.00), halo_radius=4.2, z_span=12.0):
    """Deep blue-violet vertical gradient + a soft radial cyan-blue halo behind the core."""
    m, nt, out = _node_mat(name)
    nodes, links = nt.nodes, nt.links
    geo_n = nodes.new("ShaderNodeNewGeometry")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(geo_n.outputs["Position"], sep.inputs[0])

    # vertical gradient
    zmap = nodes.new("ShaderNodeMapRange")
    zmap.clamp = True
    links.new(sep.outputs["Z"], zmap.inputs["Value"])
    zmap.inputs["From Min"].default_value = 0.0
    zmap.inputs["From Max"].default_value = z_span
    zramp = nodes.new("ShaderNodeValToRGB")
    e = zramp.color_ramp.elements
    e[0].position = 0.0
    e[0].color = (0.0012, 0.0015, 0.0070, 1.0)
    e[1].position = 1.0
    e[1].color = (0.0160, 0.0090, 0.0620, 1.0)
    mid = zramp.color_ramp.elements.new(0.42)
    mid.color = (0.0055, 0.0045, 0.0260, 1.0)
    links.new(zmap.outputs["Result"], zramp.inputs["Factor"])
    em_base = nodes.new("ShaderNodeEmission")
    em_base.inputs["Strength"].default_value = 1.0
    links.new(zramp.outputs["Color"], em_base.inputs["Color"])

    # radial halo in the XZ plane
    sub = nodes.new("ShaderNodeVectorMath")
    sub.operation = "SUBTRACT"
    links.new(geo_n.outputs["Position"], sub.inputs[0])
    sub.inputs[1].default_value = (halo_center[0], 10.0, halo_center[1])
    comb = nodes.new("ShaderNodeCombineXYZ")
    sep2 = nodes.new("ShaderNodeSeparateXYZ")
    links.new(sub.outputs[0], sep2.inputs[0])
    links.new(sep2.outputs["X"], comb.inputs["X"])
    links.new(sep2.outputs["Z"], comb.inputs["Y"])
    vlen = nodes.new("ShaderNodeVectorMath")
    vlen.operation = "LENGTH"
    links.new(comb.outputs[0], vlen.inputs[0])
    hmap = nodes.new("ShaderNodeMapRange")
    hmap.clamp = True
    hmap.interpolation_type = "SMOOTHSTEP"
    links.new(vlen.outputs["Value"], hmap.inputs["Value"])
    hmap.inputs["From Min"].default_value = 0.0
    hmap.inputs["From Max"].default_value = halo_radius
    hmap.inputs["To Min"].default_value = 1.0
    hmap.inputs["To Max"].default_value = 0.0
    hramp = nodes.new("ShaderNodeValToRGB")
    he = hramp.color_ramp.elements
    he[0].position = 0.0
    he[0].color = (0.0, 0.0, 0.0, 1.0)
    he[1].position = 1.0
    he[1].color = (0.036, 0.135, 0.340, 1.0)
    hm = hramp.color_ramp.elements.new(0.45)
    hm.color = (0.008, 0.032, 0.090, 1.0)
    links.new(hmap.outputs["Result"], hramp.inputs["Factor"])
    em_halo = nodes.new("ShaderNodeEmission")
    em_halo.inputs["Strength"].default_value = 1.0
    links.new(hramp.outputs["Color"], em_halo.inputs["Color"])

    add = nodes.new("ShaderNodeAddShader")
    links.new(em_base.outputs[0], add.inputs[0])
    links.new(em_halo.outputs[0], add.inputs[1])
    links.new(add.outputs[0], out.inputs["Surface"])
    return m


def add_wall(name, xr, y, zr, material):
    me = bpy.data.meshes.new(name)
    verts = [(xr[0], y, zr[0]), (xr[1], y, zr[0]), (xr[1], y, zr[1]), (xr[0], y, zr[1])]
    me.from_pydata(verts, [], [(0, 1, 2, 3)])
    me.update()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(bpy.data.materials[material])
    return obj


floor_mat = make_floor_material(M + "Floor")
back_mat = make_backdrop_material(M + "Backdrop")
floor = add_plane(P + "Floor", (-32, 32), (-32, 32), z=FLOOR_Z, material=M + "Floor")
wall = add_wall(P + "Backdrop", (-70, 70), 10.0, (FLOOR_Z, 32.0), M + "Backdrop")


# ------------------------------------------------------------------ plinth (clean low gunmetal base, no rivets)
Z0 = FLOOR_Z
cyl(P + "Base", (0, 0, Z0), (0, 0, Z0 + 0.15), 1.74, r2=1.58, segs=128, bevel=20, material=M + "Plinth")
cyl(P + "BaseDeck", (0, 0, Z0 + 0.15), (0, 0, Z0 + 0.235), 1.42, r2=1.34, segs=128, bevel=10, material=M + "Plinth")
ring(P + "BaseEdge", 1.585, 0.011, z=Z0 + 0.075, segs=256, material=M + "Polished")
ring(P + "BaseGlow", 1.30, 0.010, z=Z0 + 0.238, segs=256, material=M + "Cyan")
ring(P + "BaseAccent", 0.66, 0.007, z=Z0 + 0.240, segs=192, material=M + "Magenta")
cyl(P + "BaseCollar", (0, 0, Z0 + 0.235), (0, 0, Z0 + 0.36), 0.34, r2=0.20, segs=64, bevel=12, material=M + "Gunmetal")
ring(P + "CollarGlow", 0.26, 0.007, z=Z0 + 0.365, segs=128, material=M + "CyanSoft")

# ------------------------------------------------------------------ glowing axis + polished sleeve
cyl(P + "AxisSleeve", (0, 0, Z0 + 0.35), (0, 0, 1.14), 0.070, r2=0.052, segs=48, bevel=10, material=M + "Polished")
cyl(P + "Axis", (0, 0, Z0 + 0.35), (0, 0, 3.16), 0.024, segs=32, bevel=0, material=M + "Axis", angle=60)

# ------------------------------------------------------------------ 5 tapered levitating discs
# (z0, z1, radius): strong taper from a wide base disc to a slim crown; gaps stay even (~0.32 m).
layers = [
    (1.10, 1.27, 1.42),
    (1.56, 1.73, 1.20),
    (2.00, 2.17, 0.99),
    (2.42, 2.59, 0.80),
    (2.82, 2.99, 0.62),
]
for i, (z0, z1, r) in enumerate(layers, start=1):
    zm = (z0 + z1) / 2.0
    cyl(P + "Disc%d" % i, (0, 0, z0), (0, 0, z1), r, segs=128, bevel=24, material=M + "Gunmetal")
    # polished edge band catches the strip lights
    ring(P + "Edge%d" % i, r + 0.002, 0.013, z=zm, segs=256, material=M + "Polished")
    # dark recessed top plate + hub
    cyl(P + "Plate%d" % i, (0, 0, z1), (0, 0, z1 + 0.016), r * 0.80, segs=96, bevel=6, material=M + "DarkTitan")
    cyl(P + "Hub%d" % i, (0, 0, z1 + 0.016), (0, 0, z1 + 0.046), min(0.20, r * 0.27), segs=64, bevel=7, material=M + "Titan")
    ring(P + "HubCap%d" % i, min(0.20, r * 0.27) * 0.72, 0.006, z=z1 + 0.048, segs=96, material=M + "CyanSoft")
    # crisp cyan inlay on the top shoulder, soft under-glow below the disc
    ring(P + "Inlay%d" % i, r * 0.885, 0.0065, z=z1 + 0.014, segs=256, material=M + "Cyan")
    ring(P + "Under%d" % i, r * 0.80, 0.006, z=z0 - 0.012, segs=192, material=M + "CyanSoft")
    # precision knurl ticks on the outer rim (lower three discs only, so the crown stays clean)
    if i <= 3:
        ticks = 24 if i == 1 else (20 if i == 2 else 16)
        for k in range(ticks):
            a = 2 * math.pi * k / ticks
            t = box(P + "Tick%d_%02d" % (i, k), (-0.017, 0.017), (-0.010, 0.010), (-0.052, 0.052),
                    bevel=4, material=M + "Titan")
            t.matrix_world = Matrix.Translation(Vector((r * math.cos(a), r * math.sin(a), zm))) @ Matrix.Rotation(a, 4, "Z")

# ------------------------------------------------------------------ crown: polished spindle + beacon + halo ring
cyl(P + "Spindle", (0, 0, 2.99), (0, 0, 3.17), 0.075, r2=0.026, segs=48, bevel=8, material=M + "Polished")
cyl(P + "Beacon", (0, 0, 3.17), (0, 0, 3.29), 0.030, r2=0.010, segs=32, bevel=4, material=M + "Axis")
ring(P + "CrownA", 0.37, 0.0075, z=3.19, segs=192, material=M + "Cyan")
ring(P + "CrownB", 0.52, 0.0060, z=3.11, segs=192, material=M + "Magenta")

# ------------------------------------------------------------------ 2 restrained, steeply tilted orbit rings
def orbit(name, radius, tube, center, rot_deg, material, pods=1, pod_material=None, pod_size=(0.085, 0.026, 0.026)):
    rot = Euler(tuple(math.radians(v) for v in rot_deg), "XYZ")
    o = ring(name, radius, tube, segs=320, psegs=10, rot=rot, loc=center, material=material)
    R = rot.to_matrix().to_4x4()
    for k in range(pods):
        t = 2 * math.pi * k / max(pods, 1) + 0.5 + 0.41 * len(name)
        local = Vector((radius * math.cos(t), radius * math.sin(t), 0.0))
        pos = Vector(center) + (R @ local)
        pod = box(P + name.replace(P, "") + "Pod%d" % k,
                  (-pod_size[0], pod_size[0]), (-pod_size[1], pod_size[1]), (-pod_size[2], pod_size[2]),
                  bevel=6, material=pod_material or material)
        pod.matrix_world = Matrix.Translation(pos) @ R @ Matrix.Rotation(t, 4, "Z")
    return o


# Steep tilts (~65-72 deg) make them tall ellipses that frame the core instead of cutting across it.
orbit(P + "OrbitA", 2.05, 0.008, (0, 0, 2.00), (74, 0, 16), M + "Polished", pods=1, pod_material=M + "DarkTitan")
orbit(P + "OrbitB", 1.85, 0.0055, (0, 0, 2.00), (-68, 0, -22), M + "Magenta", pods=1, pod_material=M + "Titan")

# ------------------------------------------------------------------ lights (low-key, deep blacks)
add_area("L_Key", (4.4, -5.6, 5.8), (0, 0, 2.05), power=300, size=4.2, color=(0.88, 0.94, 1.0))
add_spot("L_Top", (0.25, -0.9, 7.6), (0, 0, 2.15), power=360, size=0.35, color=(0.78, 0.92, 1.0), spot_size=33, blend=0.6)
add_area("L_RimCyan", (-4.8, 3.9, 4.4), (0, 0, 2.15), power=600, size=2.6, color=(0.28, 0.76, 1.0))
add_area("L_RimCool", (4.6, 4.0, 3.0), (0, 0, 2.05), power=340, size=2.2, color=(0.55, 0.80, 1.0))
add_area("L_Accent", (-3.2, 4.2, 1.1), (0, 0, 2.0), power=100, size=2.2, color=(1.0, 0.24, 0.70))
add_area("L_Fill", (-4.6, -5.0, 2.4), (0, 0, 2.0), power=55, size=5.0, color=(0.62, 0.74, 1.0))

# ------------------------------------------------------------------ mgkit overlay
ops = run_mgkit([
    {"op": "plexus", "params": {"shape": "sphere", "count": 60, "size": 2.25, "max_distance": 1.20, "max_links": 2,
                               "node_size": 0.015, "line_width": 0.004, "color_a": "#3ee8ff", "color_b": "#3f8cff",
                               "glow": 2.8, "pulse_speed": 0.35, "pulse_length": 0.12, "pulse_width": 1.35, "pulse_strength": 0.7, "seed": 11}},
    {"op": "camera_move", "params": {"move": "orbit_right", "origin": "default", "target": [0, 0, 2.33],
                                     "distance": 12.2, "height": -0.78, "azimuth": 22, "angle": 32,
                                     "duration": 3.2, "ease": "in_out", "lens": 52}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.018, "rotation": 0.12, "seed": 3}},
    {"op": "dof", "params": {"focus_distance": 12.2, "fstop": 2.8, "blades": 7}},
])

# Plexus wraps the core: recentre and gently squash vertically so it stays inside the hero frame.
plex_coll = bpy.data.collections.get("Plexus")
if plex_coll is not None:
    for o in plex_coll.objects:
        o.location.z += PLEXUS_Z
        o.scale.x = PLEXUS_SXY
        o.scale.y = PLEXUS_SXY
        o.scale.z = PLEXUS_SZ
    print("PLEXUS_OBJECTS", [o.name for o in plex_coll.objects])

# Plexus pulse material derives from color_b; make the travelling pulses a magenta accent
# while edges/nodes stay cyan -> blue, so cyan dominates and magenta only punctuates.
pulse_mat = bpy.data.materials.get("Plexus_Pulse")
if pulse_mat is not None and pulse_mat.node_tree is not None:
    for n in pulse_mat.node_tree.nodes:
        if n.bl_idname == "ShaderNodeEmission":
            n.inputs["Color"].default_value = (1.0, 0.06, 0.60, 1.0)
            n.inputs["Strength"].default_value = 3.6

# Custom world AFTER mgkit (plexus may reset the world); near-black blue keeps blacks solid.
add_world((0.0012, 0.0018, 0.0055), 0.12)

# Light atmospheric haze so the top spot and rim lights bloom into the air (EEVEE world volume).
_world = bpy.context.scene.world
if _world is not None:
    _world.use_nodes = True
    _nt = _world.node_tree
    _out = next((n for n in _nt.nodes if n.bl_idname == "ShaderNodeOutputWorld"), None)
    if _out is not None:
        _vol = _nt.nodes.new("ShaderNodeVolumeScatter")
        _vol.inputs["Color"].default_value = (0.55, 0.74, 1.0, 1.0)
        _vol.inputs["Density"].default_value = 0.0028
        _vol.inputs["Anisotropy"].default_value = 0.45
        _nt.links.new(_vol.outputs[0], _out.inputs["Volume"])

# ------------------------------------------------------------------ EEVEE quality
sc.eevee.use_shadows = True
sc.eevee.shadow_ray_count = 4
sc.eevee.shadow_step_count = 32
sc.eevee.use_raytracing = True
sc.eevee.ray_tracing_method = "SCREEN"
rt = sc.eevee.ray_tracing_options
rt.resolution_scale = "1"
rt.trace_max_roughness = 0.55
rt.screen_trace_quality = 0.5
rt.use_denoise = True
for _o in bpy.data.objects:
    if _o.type == "LIGHT":
        _o.data.use_shadow = _o.name in ("L_Key", "L_Top")
        _o.data.use_shadow_jitter = False
        if _o.name in ("L_Accent", "L_Fill"):
            # low fill/accent lights would otherwise mirror as hard rectangles in the glossy floor
            _o.data.specular_factor = 0.0

# ------------------------------------------------------------------ audit + renders
a = audit_objects(modeled)
print("AUDIT_SUMMARY", {k: a.get(k) for k in ("ok", "clean", "verdict", "state", "reason", "count", "totals") if k in a})
print("AUDIT_VERDICT", a.get("verdict"), "count", len(modeled))

try:
    sc.view_settings.look = "AgX - Medium High Contrast"
except Exception as _e:
    print("LOOK_FALLBACK", _e)
renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), [12, 54, 96], samples=128)
print("RENDERS", renders)

finish(CASE_DIR, "data_core", ops, modeled, a, renders,
       notes="Data Core V2: five tapered levitating gunmetal/titanium discs (r 1.42->0.62, z 1.12-2.96) with polished edge bands, cyan inlays, knurled rims and a slim glowing axis on a clean low gunmetal plinth (r 1.74) at z=0.50; two steeply tilted orbit rings (polished steel + thin magenta); 60-node cyan->blue plexus with magenta pulses shifted to z=2.20 and z-scaled 0.74; deep blue-violet gradient backdrop with radial halo, glossy raytraced floor reflections; low-angle orbit_right 32 deg from 22 deg, handheld shake, f/2.8 DOF.",
       extra={"title": "数据核心 / Data Core",
              "description": "A keynote-grade sci-fi data core: five tapered titanium discs with polished edges and cyan inlays float above a low gunmetal plinth, framed by two steep thin orbit rings and a restrained cyan plexus with magenta pulse accents, against a deep blue-violet halo backdrop with glossy floor reflections.",
              "render_frames": [12, 54, 96],
              "audit_totals": a.get("totals"),
              "plexus_z_offset": PLEXUS_Z,
              "plexus_z_scale": PLEXUS_SZ})
print("ALL_OK")
