import math
import os
import sys

import bmesh

CASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(CASE_DIR))
from _case_lib import *


def superellipse(a, b, n=3.0, count=64):
    pts = []
    for i in range(count):
        t = 2.0 * math.pi * i / count
        c, s = math.cos(t), math.sin(t)
        x = a * (1 if c >= 0 else -1) * (abs(c) ** (2.0 / n))
        y = b * (1 if s >= 0 else -1) * (abs(s) ** (2.0 / n))
        pts.append((x, y))
    return pts


def circle_xy(cx, cy, cz, radius, count=96):
    return [[cx + radius * math.cos(2.0 * math.pi * i / count),
             cy + radius * math.sin(2.0 * math.pi * i / count), cz] for i in range(count)]


def arch_path(cx, cy, cz, R, leg_bottom=0.0, n_arc=72, n_leg=16):
    """半圆拱 + 两侧直腿落到地面；不重复首点，sweep close_path=False + cap=True。"""
    pts = []
    for i in range(n_leg):
        pts.append((cx + R, cy, leg_bottom + (cz - leg_bottom) * i / n_leg))
    for i in range(n_arc + 1):
        t = math.pi * i / n_arc
        pts.append((cx + R * math.cos(t), cy, cz + R * math.sin(t)))
    for i in range(1, n_leg + 1):
        pts.append((cx - R, cy, cz - (cz - leg_bottom) * i / n_leg))
    return pts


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
    """material_build 的 emission 预设未写入 Emission 节点的 Color/Strength，这里在本地写进节点输入。"""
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


def add_strip(name, loc, target, power=200.0, sx=0.8, sy=2.0, color=(1.0, 1.0, 1.0)):
    """条形面光（矩形）—— 给玻璃边缘拉出竖向高光条。"""
    data = bpy.data.lights.new(name, type="AREA")
    data.energy = float(power)
    data.color = color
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


def build_fresnel_glass(name, tint=(0.90, 0.94, 0.92), base_f=0.05, edge=0.92, rough=0.02, power=2.4):
    """Alpha-dithered Fresnel glass: transparent face, reflective rim -> stable EEVEE glass with visible contents."""
    m = bpy.data.materials.get(name)
    if m is None:
        m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (tint[0], tint[1], tint[2], 1.0)
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bs.inputs["Base Color"].default_value = (tint[0], tint[1], tint[2], 1.0)
    bs.inputs["Metallic"].default_value = 0.0
    bs.inputs["Roughness"].default_value = float(rough)
    for key, val in (("IOR", 1.50), ("Specular IOR Level", 0.8)):
        try:
            bs.inputs[key].default_value = val
        except Exception:
            pass
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.35
    pw = nt.nodes.new("ShaderNodeMath"); pw.operation = "POWER"
    nt.links.new(lw.outputs["Facing"], pw.inputs[0]); pw.inputs[1].default_value = float(power)
    ma = nt.nodes.new("ShaderNodeMath"); ma.operation = "MULTIPLY_ADD"
    nt.links.new(pw.outputs[0], ma.inputs[0]); ma.inputs[1].default_value = float(edge); ma.inputs[2].default_value = float(base_f)
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(ma.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(bs.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    for attr, val in (("surface_render_method", "DITHERED"), ("use_backface_culling", False), ("use_transparency_overlap", False)):
        try:
            setattr(m, attr, val)
        except Exception:
            pass
    return m


def set_principled(name, **inputs):
    m = bpy.data.materials.get(name)
    if m is None or m.node_tree is None:
        return
    for nd in m.node_tree.nodes:
        if nd.type == "BSDF_PRINCIPLED":
            for key, val in inputs.items():
                sock = nd.inputs.get(key.replace("_", " "))
                if sock is not None:
                    try:
                        sock.default_value = val
                    except Exception as exc:
                        print("SET_PRINCIPLED", name, key, exc)


def build_liquid_material(name, z_lo=0.545, z_hi=0.858):
    """Amber serum with a vertical gradient: dark cognac at the base -> honey at the meniscus."""
    m = bpy.data.materials.get(name)
    nt = m.node_tree
    bs = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bs is None:
        raise RuntimeError("liquid: no Principled node")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = float(z_lo)
    mr.inputs["From Max"].default_value = float(z_hi)
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    mr.clamp = True
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    while len(el) > 1:
        el.remove(el[-1])
    el[0].position = 0.0
    el[0].color = (0.10, 0.022, 0.005, 1.0)
    e1 = el.new(0.45)
    e1.color = (0.32, 0.095, 0.018, 1.0)
    e2 = el.new(1.0)
    e2.color = (0.62, 0.23, 0.05, 1.0)
    nt.links.new(mr.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bs.inputs["Base Color"])
    try:
        nt.links.new(ramp.outputs["Color"], bs.inputs["Emission Color"])
        bs.inputs["Emission Strength"].default_value = 0.14
    except Exception as exc:
        print("LIQ_EMIT", exc)
    return m


def build_backdrop_material(name, center_z=1.02, sx=2.5, sz=2.0):
    """unlit 底座上接 Object 坐标径向渐变：暖色中心 → 深炭青边缘。"""
    m = bpy.data.materials[name]
    nt = m.node_tree
    em = next((n for n in nt.nodes if n.type == "EMISSION"), None)
    if em is None:
        raise RuntimeError("backdrop: no Emission node")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    # dx = x / sx
    dx = nt.nodes.new("ShaderNodeMath"); dx.operation = "DIVIDE"
    nt.links.new(sep.outputs["X"], dx.inputs[0]); dx.inputs[1].default_value = float(sx)
    # dz = (z - center_z) / sz
    dz0 = nt.nodes.new("ShaderNodeMath"); dz0.operation = "SUBTRACT"
    nt.links.new(sep.outputs["Z"], dz0.inputs[0]); dz0.inputs[1].default_value = float(center_z)
    dz = nt.nodes.new("ShaderNodeMath"); dz.operation = "DIVIDE"
    nt.links.new(dz0.outputs[0], dz.inputs[0]); dz.inputs[1].default_value = float(sz)
    # r = sqrt(dx^2 + dz^2)
    x2 = nt.nodes.new("ShaderNodeMath"); x2.operation = "MULTIPLY"
    nt.links.new(dx.outputs[0], x2.inputs[0]); nt.links.new(dx.outputs[0], x2.inputs[1])
    z2 = nt.nodes.new("ShaderNodeMath"); z2.operation = "MULTIPLY"
    nt.links.new(dz.outputs[0], z2.inputs[0]); nt.links.new(dz.outputs[0], z2.inputs[1])
    add = nt.nodes.new("ShaderNodeMath"); add.operation = "ADD"
    nt.links.new(x2.outputs[0], add.inputs[0]); nt.links.new(z2.outputs[0], add.inputs[1])
    r = nt.nodes.new("ShaderNodeMath"); r.operation = "SQRT"
    nt.links.new(add.outputs[0], r.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    el = ramp.color_ramp.elements
    while len(el) > 1:
        el.remove(el[-1])
    el[0].position = 0.0
    el[0].color = (0.34, 0.16, 0.065, 1.0)
    e1 = el.new(0.26); e1.color = (0.10, 0.055, 0.032, 1.0)
    e2 = el.new(0.58); e2.color = (0.010, 0.012, 0.015, 1.0)
    e3 = el.new(0.95); e3.color = (0.003, 0.004, 0.006, 1.0)
    nt.links.new(r.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = 1.45
    return m


def enable_eevee_raytracing():
    sc = bpy.context.scene
    ee = sc.eevee
    for attr, val in (("use_raytracing", True), ("use_ssr", True), ("use_gtao", True),
                      ("use_shadows", True), ("shadow_ray_count", 2), ("shadow_step_count", 8)):
        try:
            setattr(ee, attr, val)
        except Exception:
            pass
    try:
        ro = ee.ray_tracing_options
        for attr, val in (("resolution_scale", "1"), ("screen_trace_quality", 0.9),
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


sc = reset_scene()
enable_eevee_raytracing()
g = geo()
sw = sweep()
modeled = []

STAGE_COLL = "COL_Launch_Stage"
HERO_COLL = "COL_Launch_Hero"
TRIM_COLL = "COL_Launch_Trim"
ARCH_COLL = "COL_Launch_Arch"
BG_COLL = "COL_Launch_Backdrop"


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


def add_arch(name, path, radius, segs, coll):
    rr = sw("build", {"name": name, "path": path,
                      "profile": {"type": "circle", "radius": radius, "segments": segs},
                      "close_path": False, "cap": True, "collection": coll})
    if not rr.get("ok"):
        raise RuntimeError("sweep failed for %s: %r" % (name, rr))
    ob = bpy.data.objects[rr["name"]]
    for p in ob.data.polygons:
        p.use_smooth = True
    modeled.append(rr["name"])
    print("ARCH", rr["name"], "faces", len(ob.data.polygons))
    return rr["name"]


# ================================================================== stage
# dark mirror floor (closed slab)
add_geo("box", {"name": "GEO_Launch_Ground", "xr": (-16.0, 16.0), "yr": (-16.0, 16.0),
                "zr": (-0.06, 0.0), "bevel_mm": 0, "coll": STAGE_COLL})

# monolithic obsidian plinth: column + slightly wider top slab
add_geo("cyl", {"name": "GEO_Launch_PlinthColumn", "p0": (0.0, 0.0, 0.0), "p1": (0.0, 0.0, 0.46),
                "r": 0.505, "r2": 0.494, "segs": 160, "bevel_mm": 0, "smooth_angle": 35, "coll": STAGE_COLL})
add_geo("cyl", {"name": "GEO_Launch_PlinthTop", "p0": (0.0, 0.0, 0.46), "p1": (0.0, 0.0, 0.50),
                "r": 0.548, "r2": 0.542, "segs": 160, "bevel_mm": 7, "smooth_angle": 35, "coll": STAGE_COLL})

# fine gold inlays: top ring, bottle-halo ring, seam band
add_ring("GEO_Launch_InlayRing", circle_xy(0.0, 0.0, 0.5015, 0.452, 128), 0.0042, 10, TRIM_COLL)
add_ring("GEO_Launch_BottleRing", circle_xy(0.0, 0.0, 0.5015, 0.166, 96), 0.0030, 10, TRIM_COLL)
add_ring("GEO_Launch_SeamBand", circle_xy(0.0, 0.0, 0.463, 0.548, 128), 0.0038, 10, TRIM_COLL)

# soft gradient backdrop wall (closed slab, out of focus)
add_geo("box", {"name": "GEO_Launch_Backdrop", "xr": (-6.0, 6.0), "yr": (3.0, 3.08),
                "zr": (-0.5, 5.0), "bevel_mm": 0, "coll": BG_COLL})

# ================================================================== hero bottle
# glass flacon outer shell: heavy foot -> gently tapered body -> soft shoulder -> slender neck
BODY = [
    (0.500, 0.128, 0.086, 2.6),
    (0.512, 0.135, 0.091, 2.7),
    (0.560, 0.139, 0.093, 2.9),
    (0.700, 0.137, 0.091, 3.0),
    (0.790, 0.135, 0.090, 3.0),
    (0.836, 0.133, 0.088, 3.0),
    (0.858, 0.124, 0.082, 2.9),
    (0.876, 0.102, 0.069, 2.6),
    (0.894, 0.068, 0.050, 2.2),
    (0.914, 0.042, 0.038, 2.0),
    (0.932, 0.033, 0.033, 2.0),
    (0.988, 0.031, 0.031, 2.0),
]
rings = [[(x, y, z) for (x, y) in superellipse(a, b, n, 72)] for (z, a, b, n) in BODY]
add_geo("loft", {"name": "GEO_Launch_BottleBody", "rings": rings, "coll": HERO_COLL,
                 "bevel_mm": 0, "smooth_angle": 48})

# thick tinted glass base (overlapping foot, reads as heavy glass block)
BASE = [
    (0.500, 0.131, 0.089, 2.7),
    (0.510, 0.137, 0.093, 2.8),
    (0.552, 0.137, 0.093, 2.9),
]
rings = [[(x, y, z) for (x, y) in superellipse(a, b, n, 72)] for (z, a, b, n) in BASE]
add_geo("loft", {"name": "GEO_Launch_GlassBase", "rings": rings, "coll": HERO_COLL,
                 "bevel_mm": 0, "smooth_angle": 48})

# amber serum inside: inset 16-18 mm from the glass, filled to ~70% with a soft meniscus
LIQ = [
    (0.548, 0.118, 0.072, 3.0),
    (0.600, 0.121, 0.075, 3.0),
    (0.700, 0.119, 0.073, 3.0),
    (0.800, 0.115, 0.070, 3.0),
    (0.832, 0.110, 0.067, 3.0),
    (0.846, 0.100, 0.061, 2.9),
    (0.854, 0.088, 0.054, 2.8),
]
rings = [[(x, y, z) for (x, y) in superellipse(a, b, n, 72)] for (z, a, b, n) in LIQ]
add_geo("loft", {"name": "GEO_Launch_Liquid", "rings": rings, "coll": HERO_COLL,
                 "bevel_mm": 0, "smooth_angle": 48})

# slim gold collar + black lacquer cap with gold band and gold top button
add_geo("cyl", {"name": "GEO_Launch_Collar", "p0": (0.0, 0.0, 0.955), "p1": (0.0, 0.0, 0.990),
                "r": 0.045, "r2": 0.043, "segs": 96, "bevel_mm": 2.5, "smooth_angle": 35, "coll": HERO_COLL})
add_geo("cyl", {"name": "GEO_Launch_CapBand", "p0": (0.0, 0.0, 0.990), "p1": (0.0, 0.0, 1.014),
                "r": 0.051, "r2": 0.051, "segs": 96, "bevel_mm": 2.0, "smooth_angle": 35, "coll": HERO_COLL})
CAP = [
    (1.014, 0.050, 0.050),
    (1.110, 0.050, 0.050),
    (1.140, 0.047, 0.047),
    (1.154, 0.038, 0.038),
    (1.160, 0.024, 0.024),
]
rings = [[(0.0 + r * math.cos(2.0 * math.pi * i / 72), 0.0 + r * math.sin(2.0 * math.pi * i / 72), z)
          for i in range(72)] for (z, r, _r2) in CAP]
add_geo("loft", {"name": "GEO_Launch_Cap", "rings": rings, "coll": HERO_COLL,
                 "bevel_mm": 0, "smooth_angle": 50})
add_geo("cyl", {"name": "GEO_Launch_CapTop", "p0": (0.0, 0.0, 1.159), "p1": (0.0, 0.0, 1.169),
                "r": 0.019, "segs": 48, "bevel_mm": 1.5, "smooth_angle": 35, "coll": HERO_COLL})

# minimal gold emblem on the front glass (front = -Y; glass face at y = -0.0905 around z=0.70)
add_geo("box", {"name": "GEO_Launch_EmblemBar", "xr": (-0.0026, 0.0026), "yr": (-0.0935, -0.0860),
                "zr": (0.652, 0.734), "bevel_mm": 0.8, "seg": 2, "coll": HERO_COLL})
add_geo("cyl", {"name": "GEO_Launch_EmblemDot", "p0": (0.0, -0.0925, 0.757), "p1": (0.0, -0.0855, 0.757),
                "r": 0.0080, "segs": 40, "bevel_mm": 0.8, "smooth_angle": 35, "coll": HERO_COLL})

# ================================================================== halo arch light band
ARCH_X, ARCH_Y = 0.08, 1.80
add_arch("GEO_Launch_ArchMain", arch_path(ARCH_X, ARCH_Y, 0.58, 0.96, 0.0), 0.034, 16, ARCH_COLL)
add_arch("GEO_Launch_ArchAccent", arch_path(ARCH_X, ARCH_Y + 0.06, 0.58, 1.12, 0.0), 0.008, 12, ARCH_COLL)

# ================================================================== materials
build_material("M_Launch_Ground", "metal_paint", base_color=[0.0045, 0.0048, 0.0060, 1.0],
               metallic=0.30, roughness=0.30, bump=0.0)
build_material("M_Launch_Stone", "metal_paint", base_color=[0.014, 0.014, 0.017, 1.0],
               metallic=0.12, roughness=0.48, bump=0.09, scale=14)
build_material("M_Launch_StoneTop", "metal_paint", base_color=[0.010, 0.010, 0.012, 1.0],
               metallic=0.06, roughness=0.60, bump=0.07, scale=22)
build_material("M_Launch_Gold", "metal_paint", base_color=[0.95, 0.66, 0.30, 1.0],
               metallic=1.0, roughness=0.15, bump=0.0)
build_material("M_Launch_GoldSoft", "metal_paint", base_color=[0.82, 0.54, 0.22, 1.0],
               metallic=1.0, roughness=0.27, bump=0.02, scale=180)
build_material("M_Launch_CapBlack", "metal_paint", base_color=[0.007, 0.007, 0.009, 1.0],
               metallic=0.40, roughness=0.075, bump=0.0)
build_material("M_Launch_Emblem", "metal_paint", base_color=[1.0, 0.78, 0.42, 1.0],
               metallic=1.0, roughness=0.12, bump=0.0)
build_material("M_Launch_ArchGlow", "unlit", base_color=[1.0, 0.36, 0.11, 1.0], strength=1.0)
build_material("M_Launch_ArchAccent", "unlit", base_color=[1.0, 0.42, 0.16, 1.0], strength=0.65)
build_material("M_Launch_Backdrop", "unlit", base_color=[0.02, 0.02, 0.025, 1.0], strength=1.0)

build_backdrop_material("M_Launch_Backdrop", center_z=1.02, sx=3.0, sz=2.3)

# EEVEE-friendly glass: dithered Fresnel transparency so the amber serum stays visible
build_fresnel_glass("M_Launch_Glass", tint=(0.91, 0.95, 0.93), base_f=0.055, edge=1.0, rough=0.016, power=2.1)
build_fresnel_glass("M_Launch_GlassBase", tint=(0.52, 0.34, 0.15), base_f=0.22, edge=0.80, rough=0.045, power=2.0)
# serum: glossy amber with a soft inner glow
build_material("M_Launch_Liquid", "plastic", base_color=[0.42, 0.13, 0.028, 1.0],
               metallic=0.0, roughness=0.055, bump=0.0)
build_liquid_material("M_Launch_Liquid", z_lo=0.545, z_hi=0.858)
set_principled("M_Launch_Stone", Specular_IOR_Level=0.35)
set_principled("M_Launch_StoneTop", Specular_IOR_Level=0.30)
set_principled("M_Launch_Ground", Specular_IOR_Level=0.45)

# unlit preset leaves the Emission node at white/1.0 -> write color + strength explicitly
set_emission("M_Launch_ArchGlow", (1.0, 0.36, 0.11), 1.0)
set_emission("M_Launch_ArchAccent", (1.0, 0.42, 0.16), 0.65)

apply_material("M_Launch_Ground", ["GEO_Launch_Ground"])
apply_material("M_Launch_Stone", ["GEO_Launch_PlinthColumn"])
apply_material("M_Launch_StoneTop", ["GEO_Launch_PlinthTop"])
apply_material("M_Launch_Gold", ["GEO_Launch_InlayRing", "GEO_Launch_BottleRing", "GEO_Launch_SeamBand", "GEO_Launch_CapTop"])
apply_material("M_Launch_GoldSoft", ["GEO_Launch_Collar", "GEO_Launch_CapBand"])
apply_material("M_Launch_Emblem", ["GEO_Launch_EmblemBar", "GEO_Launch_EmblemDot"])
apply_material("M_Launch_CapBlack", ["GEO_Launch_Cap"])
apply_material("M_Launch_Glass", ["GEO_Launch_BottleBody"])
apply_material("M_Launch_GlassBase", ["GEO_Launch_GlassBase"])
apply_material("M_Launch_Liquid", ["GEO_Launch_Liquid"])
apply_material("M_Launch_ArchGlow", ["GEO_Launch_ArchMain"])
apply_material("M_Launch_ArchAccent", ["GEO_Launch_ArchAccent"])
apply_material("M_Launch_Backdrop", ["GEO_Launch_Backdrop"])

# ================================================================== lighting
add_world((0.004, 0.005, 0.007), 0.30)
# key softbox camera-left, warm-neutral
add_area("L_Launch_Key", (-3.0, -2.1, 3.1), (0.0, 0.0, 0.95), power=90, size=2.0, color=(1.0, 0.87, 0.73))
# left rim strip behind: edge highlight + backlight through the liquid
add_strip("L_Launch_RimL", (-2.4, 2.0, 4.0), (0.0, 0.0, 1.0), power=220, sx=0.6, sy=2.0, color=(1.0, 0.84, 0.66))
# right rim strip, warmer amber
add_strip("L_Launch_RimR", (2.4, 1.8, 3.6), (0.0, 0.0, 0.9), power=180, sx=0.5, sy=1.7, color=(1.0, 0.68, 0.40))
# narrow top spot for cap/hair highlight only (aimed at cap, not the plinth top)
add_spot("L_Launch_Hair", (0.35, 0.55, 2.7), (0.0, 0.0, 1.08), power=60, size=0.12, color=(1.0, 0.88, 0.74), spot_size=24.0, blend=0.55)
# cool low fill camera-right
add_area("L_Launch_Fill", (2.7, -2.9, 1.5), (0.0, 0.0, 0.85), power=7, size=3.0, color=(0.70, 0.80, 1.0))
# low warm bounce from front
add_area("L_Launch_Bounce", (0.0, -3.2, 0.35), (0.0, 0.0, 0.72), power=4, size=2.0, color=(1.0, 0.82, 0.64))
# low grazing strip to reveal the stone texture on the plinth column
add_strip("L_Launch_PlinthKick", (-2.4, -2.0, 0.50), (0.0, 0.0, 0.25), power=30, sx=1.4, sy=0.5, color=(1.0, 0.80, 0.60))
# warm glow panel behind the bottle (backlights glass + liquid)
add_area("L_Launch_Back", (0.0, 1.35, 1.15), (0.0, -1.0, 0.95), power=14, size=1.3, color=(1.0, 0.62, 0.34))

# ================================================================== audit
a = audit_objects(modeled)
print("AUDIT verdict", a.get("verdict"), "state", a.get("state"), "reason", a.get("reason"))
if a.get("verdict") != "pass":
    print("AUDIT_TOTALS", json.dumps(a.get("totals"), ensure_ascii=False))
    for o in a.get("objects", []):
        if o.get("state") != "pass":
            print("AUDIT_BAD", o.get("name"), "state", o.get("state"), "boundary", o.get("boundary_edges"),
                  "nonmanifold", o.get("nonmanifold_edges"), "degen", o.get("degenerate_faces"),
                  "selfint", o.get("self_intersections"), "normals", o.get("normals_state"))

# ================================================================== mgkit motion-graphics layer
ops = run_mgkit([
    {"op": "particle_field", "params": {
        "count": 55, "emitter": "sphere", "spread": 1.9, "size": 0.005, "shape": "sphere",
        "colors": ["#ffd9a8", "#ffc98a", "#fff1dc"],
        "emission": 0.9, "turbulence": 0.35, "swirl": 0.12, "speed": 0.45,
        "wind": [0.10, 0.0, 0.04], "gravity": 0.02, "seed": 11}},
    {"op": "camera_move", "params": {
        "move": "push_in", "origin": "default", "target": [0.09, 0.0, 0.985],
        "distance": 5.3, "height": 0.42, "azimuth": 9.0, "amount": 0.055,
        "duration": 3.2, "ease": "in_out", "lens": 55.0, "start_frame": 0}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.012, "rotation": 0.08, "seed": 5}},
    {"op": "dof", "params": {"focus_distance": 5.12, "fstop": 2.2, "blades": 0}},
], options={"frames": [1, 96], "fps": 30, "resolution": [1280, 720], "samples": 32, "glare": True})
for r in ops:
    print("OP", r["op"], r["summary"])

# particle_field resets the World; restore the custom dark world afterwards
add_world((0.004, 0.005, 0.007), 0.30)
# lift the sparse dust cloud around the bottle; flatten it slightly in Y
pf = bpy.data.objects.get("Particles_Field")
if pf is not None:
    pf.location = (0.05, 0.55, 1.02)
    pf.scale = (0.95, 0.55, 0.95)
    print("PARTICLES shifted to", tuple(round(v, 2) for v in pf.location), "scale", tuple(round(v, 2) for v in pf.scale))

# ================================================================== render stills
FRAMES = [18, 50, 88]
renders = render_stills(os.path.join(CASE_DIR, "render_{frame}.png"), FRAMES, samples=64)
print("RENDERS", renders)

finish(CASE_DIR, "launch_stage", ops, modeled, a, renders,
       notes="Launch Stage V2 (luxury fragrance still): monolithic obsidian plinth with fine gold inlay, slender glass serum flacon with thick tinted base and amber liquid, slim black/gold cap, minimal gold emblem; radial gradient backdrop + broad warm arch light band; side/back rim strips, sparse warm dust, 55mm push-in, f/2.2 DOF.",
       extra={"title": "发布会舞台 / Launch Stage",
              "renders_frames": FRAMES,
              "lights": sorted(o.name for o in bpy.data.objects if o.type == "LIGHT"),
              "materials": sorted(m.name for m in bpy.data.materials if m.name.startswith("M_Launch_"))})
print("ALL_OK")
