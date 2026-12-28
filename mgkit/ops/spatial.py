"""mgkit.ops.spatial — carousel, image_wall, multiplane and projection ops.

AE origin: Carousel Creator, ImagesWall (图片墙), pt_Multiplane, Projection 3D.
Every op is self-contained, deterministic (rt.rng / seed) and headless-safe.
"""
from __future__ import annotations

import math
import os

import bpy
import bmesh
from mathutils import Matrix, Vector

from mgkit import core

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".exr", ".hdr")
_TAU = math.pi * 2.0
_DEFAULT_COLORS = ["#ff3d7f", "#ff8a3d", "#ffd23d", "#38e8b0", "#2fb7ff", "#7a5cff"]
_PATTERNS = ("gradient", "rings", "stripes", "grid", "sunburst", "checker")


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _abspath(p):
    p = os.path.expanduser(str(p).strip())
    if not os.path.isabs(p):
        p = os.path.join(REPO_ROOT, p)
    return os.path.normpath(p)


def _rgb(rt, value):
    return tuple(rt.color(value))[:3]


def _lighten(c, f):
    return tuple(c[i] * (1.0 - f) + f for i in range(3))


def _mixc(a, b, f):
    return tuple(a[i] * (1.0 - f) + b[i] * f for i in range(3))


def _smooth(t):
    t = min(max(float(t), 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


def _palette(colors, i, n=3):
    """Pick n colours from the palette, rotating with card index."""
    m = len(colors)
    if m == 0:
        return [(0.5, 0.5, 0.5)] * n
    if m == 1:
        return [colors[0]] * n
    out = []
    for k in range(n):
        out.append(colors[(i + k) % m])
    return out


def _enable_raytracing(scene):
    try:
        scene.eevee.use_raytracing = True
        scene.eevee.ray_tracing_method = "SCREEN"
        scene.eevee.ray_tracing_options.screen_trace_quality = 0.5
    except Exception:
        pass


def _iter_fcurves(id_block):
    ad = getattr(id_block, "animation_data", None)
    if ad is None or ad.action is None:
        return []
    act = ad.action
    out = []
    fcs = getattr(act, "fcurves", None)
    if fcs is not None:
        out.extend(fcs)
        if out:
            return out
    try:
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    out.extend(bag.fcurves)
    except Exception:
        pass
    return out


def _linearize(id_block, cyclic=False):
    """Make every keyframe linear (constant speed) and optionally cyclic."""
    for fc in _iter_fcurves(id_block):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        if cyclic:
            try:
                if not any(m.type == "CYCLES" for m in fc.modifiers):
                    fc.modifiers.new("CYCLES")
            except Exception:
                pass
        fc.update()


# ---------------------------------------------------------------------------
# image helpers
# ---------------------------------------------------------------------------
def _load_image(rt, path):
    try:
        img = bpy.data.images.load(path, check_existing=True)
        img.colorspace_settings.name = "sRGB"
        w, h = int(img.size[0]), int(img.size[1])
        if w <= 0 or h <= 0:
            rt.log("spatial: image has no pixel data, skipped:", path)
            return None
        return img, w / float(h)
    except Exception as exc:  # noqa: BLE001
        rt.log("spatial: cannot load image", path, exc)
        return None


def _gather_image_slots(rt, images, image_dir, count):
    """Return (slots, n_loaded): slots has `count` entries of (Image, aspect) or None."""
    paths = []
    for p in images or []:
        ap = _abspath(p)
        if os.path.isfile(ap):
            paths.append(ap)
        else:
            rt.log("spatial: image not found, skipped:", ap)
    if not paths and image_dir:
        d = _abspath(image_dir)
        if os.path.isdir(d):
            paths = sorted(
                os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(_IMG_EXTS)
            )
        else:
            rt.log("spatial: image_dir not found:", d)
    loaded = []
    for ap in paths:
        item = _load_image(rt, ap)
        if item is not None:
            loaded.append(item)
    if not loaded:
        return [None] * count, 0
    slots = [loaded[i % len(loaded)] for i in range(count)]
    return slots, len(loaded)


# ---------------------------------------------------------------------------
# mesh helpers
# ---------------------------------------------------------------------------
def _rounded_rect_mesh(name, w, h, r=0.0, corner_segs=6):
    """Vertical card in the XZ plane, facing -Y, UV 0..1 over the bounding box."""
    w = float(w)
    h = float(h)
    r = max(0.0, min(float(r), w * 0.5 - 1e-4, h * 0.5 - 1e-4))
    pts = []
    if r <= 1e-5:
        pts = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    else:
        corners = (
            (w / 2 - r, -h / 2 + r, -90.0, 0.0),
            (w / 2 - r, h / 2 - r, 0.0, 90.0),
            (-w / 2 + r, h / 2 - r, 90.0, 180.0),
            (-w / 2 + r, -h / 2 + r, 180.0, 270.0),
        )
        for cx, cz, a0, a1 in corners:
            for k in range(corner_segs + 1):
                a = math.radians(a0 + (a1 - a0) * k / corner_segs)
                pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    verts = [(x, 0.0, z) for x, z in pts]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], [list(range(len(verts)))])
    mesh.update()
    uv = mesh.uv_layers.new(name="UVMap")
    for li, loop in enumerate(mesh.loops):
        x, _, z = verts[loop.vertex_index]
        uv.data[li].uv = ((x + w / 2) / w, (z + h / 2) / h)
    return mesh


def _cover_uv(mesh, img_aspect, card_aspect):
    """Scale the 0..1 UVs so the image covers the card (centre crop, no stretch)."""
    su = sv = 1.0
    if img_aspect > card_aspect:
        su = card_aspect / img_aspect
    else:
        sv = img_aspect / card_aspect
    uv = mesh.uv_layers.active
    if uv is None:
        return
    for d in uv.data:
        d.uv = (0.5 + (d.uv[0] - 0.5) * su, 0.5 + (d.uv[1] - 0.5) * sv)


def _torus_mesh(name, major_r, minor_r, seg_major=128, seg_minor=8):
    verts, faces = [], []
    for i in range(seg_major):
        a = _TAU * i / seg_major
        ca, sa = math.cos(a), math.sin(a)
        for j in range(seg_minor):
            b = _TAU * j / seg_minor
            rr = major_r + minor_r * math.cos(b)
            verts.append((rr * ca, rr * sa, minor_r * math.sin(b)))
    for i in range(seg_major):
        i2 = (i + 1) % seg_major
        for j in range(seg_minor):
            j2 = (j + 1) % seg_minor
            faces.append((i * seg_minor + j, i2 * seg_minor + j, i2 * seg_minor + j2, i * seg_minor + j2))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def _grid_plane_mesh(name, w, h, cuts_x, cuts_z, center=(0.0, 0.0, 0.0)):
    cx, cy, cz = center
    cuts_x = max(1, int(cuts_x))
    cuts_z = max(1, int(cuts_z))
    verts = []
    for iz in range(cuts_z + 1):
        z = cz - h * 0.5 + h * iz / cuts_z
        for ix in range(cuts_x + 1):
            x = cx - w * 0.5 + w * ix / cuts_x
            verts.append((x, cy, z))
    faces = []
    for iz in range(cuts_z):
        for ix in range(cuts_x):
            a = iz * (cuts_x + 1) + ix
            faces.append((a, a + 1, a + cuts_x + 2, a + cuts_x + 1))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def _box_mesh_world(name, size, loc, rot_z=0.0, cuts=1):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts[:])
    if cuts > 1:
        bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=cuts, use_grid_fill=True)
    mat = Matrix.Translation(Vector(loc)) @ Matrix.Rotation(rot_z, 4, "Z")
    bmesh.ops.transform(bm, matrix=mat, verts=bm.verts[:])
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def _sphere_mesh_world(name, radius, loc, seg=32):
    bm = bmesh.new()
    try:
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), radius=radius)
    except TypeError:
        bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(6, seg // 2), diameter=radius)
    bmesh.ops.translate(bm, vec=Vector(loc), verts=bm.verts[:])
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def _add_obj(rt, col, mesh, name, mat=None, loc=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0),
             parent=None, thickness=0.0):
    ob = bpy.data.objects.new(name, mesh)
    col.objects.link(ob)
    ob.location = Vector(loc)
    ob.rotation_euler = rot
    if parent is not None:
        ob.parent = parent
    if mat is not None:
        if isinstance(mat, (list, tuple)):
            for m in mat:
                mesh.materials.append(m)
        else:
            mesh.materials.append(mat)
    if thickness > 0.0:
        mod = ob.modifiers.new("Solidify", "SOLIDIFY")
        mod.thickness = float(thickness)
        mod.offset = -1.0
    return ob


def _add_label(rt, col, name, text, size, mat, parent, loc):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = str(text)
    cu.size = float(size)
    cu.align_x = "LEFT"
    cu.align_y = "BOTTOM_BASELINE"
    cu.materials.append(mat)
    ob = bpy.data.objects.new(name, cu)
    col.objects.link(ob)
    ob.parent = parent
    ob.location = Vector(loc)
    ob.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    return ob


# ---------------------------------------------------------------------------
# shader node helpers
# ---------------------------------------------------------------------------
def _math(nt, op, a=None, b=None, c=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for i, v in enumerate((a, b, c)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = float(v)
        else:
            nt.links.new(v, n.inputs[i])
    return n.outputs[0]


def _mix(nt, fac, c1, c2, blend="MIX"):
    n = nt.nodes.new("ShaderNodeMixRGB")
    n.blend_type = blend
    if isinstance(fac, (int, float)):
        n.inputs[0].default_value = float(fac)
    else:
        nt.links.new(fac, n.inputs[0])
    for idx, col in ((1, c1), (2, c2)):
        if isinstance(col, (tuple, list)):
            n.inputs[idx].default_value = (col[0], col[1], col[2], 1.0)
        else:
            nt.links.new(col, n.inputs[idx])
    return n.outputs[0]


def _saturate(nt, col, sat=1.0, val=1.0):
    n = nt.nodes.new("ShaderNodeHueSaturation")
    n.inputs["Saturation"].default_value = float(sat)
    n.inputs["Value"].default_value = float(val)
    nt.links.new(col, n.inputs["Color"])
    return n.outputs["Color"]


def _ramp(nt, fac, stops, interpolation="LINEAR"):
    n = nt.nodes.new("ShaderNodeValToRGB")
    n.color_ramp.interpolation = interpolation
    els = n.color_ramp.elements
    els[0].position = float(stops[0][0])
    els[0].color = (stops[0][1][0], stops[0][1][1], stops[0][1][2], 1.0)
    els[1].position = float(stops[-1][0])
    els[1].color = (stops[-1][1][0], stops[-1][1][1], stops[-1][1][2], 1.0)
    for pos, col in stops[1:-1]:
        e = els.new(float(pos))
        e.color = (col[0], col[1], col[2], 1.0)
    nt.links.new(fac, n.inputs[0])
    return n.outputs["Color"]


def _pattern_color(nt, uv, pattern="gradient", colors=None, seed=0, border=0.0, glow=0.5,
                   aspect=1.0, overlay=1.0):
    """Procedural gradient card / projection pattern driven by a 0..1 UV vector."""
    colors = [tuple(c)[:3] for c in colors]
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv, sep.inputs[0])
    u, v = sep.outputs[0], sep.outputs[1]
    if seed % 2 == 1:
        u = _math(nt, "SUBTRACT", 1.0, u)
    # diagonal multi-stop gradient
    fac = _math(nt, "ADD", _math(nt, "MULTIPLY", u, 0.62), _math(nt, "MULTIPLY", v, 0.38))
    n = len(colors)
    if n == 1:
        stops = [(0.0, colors[0]), (1.0, colors[0])]
    elif n == 2:
        stops = [(0.0, colors[0]), (1.0, colors[1])]
    else:
        stops = [(0.0, colors[0]), (0.5, colors[1]), (1.0, colors[2])]
    col = _ramp(nt, fac, stops)
    # soft radial highlight
    cx = 0.22 + 0.56 * (((seed * 37 + 11) % 100) / 100.0)
    cy = 0.70 + 0.14 * (((seed * 53 + 7) % 100) / 100.0)
    du = _math(nt, "SUBTRACT", u, cx)
    dv = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", v, cy), aspect)
    dist = _math(nt, "SQRT", _math(nt, "ADD", _math(nt, "MULTIPLY", du, du), _math(nt, "MULTIPLY", dv, dv)))
    g = _math(nt, "POWER", _math(nt, "SUBTRACT", 1.0, _math(nt, "MULTIPLY", dist, 1.3), clamp=True), 2.2)
    col = _mix(nt, _math(nt, "MULTIPLY", g, glow * 0.55), col, _lighten(colors[-1], 0.5))
    accent = _lighten(colors[3] if n > 3 else (colors[2] if n > 2 else colors[-1]), 0.18)
    # decorative pattern overlay
    if pattern == "rings":
        du2 = _math(nt, "SUBTRACT", u, 0.5)
        dv2 = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", v, 0.5), aspect)
        d2 = _math(nt, "SQRT", _math(nt, "ADD", _math(nt, "MULTIPLY", du2, du2), _math(nt, "MULTIPLY", dv2, dv2)))
        rr = _math(nt, "FRACT", _math(nt, "MULTIPLY", d2, 3.4))
        ring_cols = [colors[0], colors[1] if n > 1 else colors[0], colors[2] if n > 2 else colors[-1]]
        rings = _ramp(nt, rr, [(0.0, ring_cols[0]), (0.34, ring_cols[1]), (0.67, ring_cols[2])], "CONSTANT")
        col = _mix(nt, 0.72, col, rings)
    elif pattern == "checker":
        cu = _math(nt, "FLOOR", _math(nt, "MULTIPLY", u, 7.0))
        cv = _math(nt, "FLOOR", _math(nt, "MULTIPLY", v, 7.0 / max(aspect, 0.2) * 0.55))
        s = _math(nt, "MODULO", _math(nt, "ADD", cu, cv), 2.0)
        col = _mix(nt, _math(nt, "MULTIPLY", s, min(0.95, 0.42 * overlay)), col, accent)
    elif pattern == "grid":
        gu = _math(nt, "FRACT", _math(nt, "MULTIPLY", u, 9.0))
        gv = _math(nt, "FRACT", _math(nt, "MULTIPLY", v, 9.0 / max(aspect, 0.2)))
        lu = _math(nt, "LESS_THAN", gu, 0.07)
        lv = _math(nt, "LESS_THAN", gv, 0.07)
        line = _math(nt, "MAXIMUM", lu, lv)
        col = _mix(nt, _math(nt, "MULTIPLY", line, min(0.95, 0.38 * overlay)), col, _lighten(accent, 0.45))
    elif pattern == "stripes":
        s = _math(nt, "FRACT", _math(nt, "ADD", _math(nt, "MULTIPLY", _math(nt, "ADD", u, v), 6.0), 0.15))
        mask = _math(nt, "GREATER_THAN", s, 0.55)
        col = _mix(nt, _math(nt, "MULTIPLY", mask, min(0.95, 0.28 * overlay)), col, accent)
    elif pattern == "sunburst":
        ang = _math(nt, "ARCTAN2", _math(nt, "SUBTRACT", v, 0.5), _math(nt, "SUBTRACT", u, 0.5))
        s = _math(nt, "FRACT", _math(nt, "MULTIPLY", _math(nt, "DIVIDE", ang, _TAU), 10.0))
        mask = _math(nt, "GREATER_THAN", s, 0.5)
        col = _mix(nt, _math(nt, "MULTIPLY", mask, min(0.95, 0.28 * overlay)), col, accent)
    else:  # gradient: subtle diagonal sheen
        w = _math(nt, "ADD", _math(nt, "MULTIPLY", _math(nt, "SINE", _math(nt, "ADD", _math(nt, "MULTIPLY", _math(nt, "ADD", u, _math(nt, "MULTIPLY", v, 0.7)), 7.0), 0.6)), 0.5), 0.5)
        col = _mix(nt, _math(nt, "MULTIPLY", w, 0.08), col, _lighten(colors[-1], 0.7))
    if border > 0.0:
        eu = _math(nt, "MINIMUM", u, _math(nt, "SUBTRACT", 1.0, u))
        ev = _math(nt, "MINIMUM", v, _math(nt, "SUBTRACT", 1.0, v))
        edge = _math(nt, "MINIMUM", eu, _math(nt, "MULTIPLY", ev, 1.0 / max(aspect, 1e-3)))
        mask = _math(nt, "LESS_THAN", edge, border)
        col = _mix(nt, _math(nt, "MULTIPLY", mask, 0.62), col, _lighten(colors[-1], 0.78))
    return col


def _finish_material(mat, color, nt, emission=0.55, roughness=0.42, metallic=0.0, coat=0.0):
    bsdf = nt.nodes.get("Principled BSDF")
    out = nt.nodes.get("Material Output")
    if bsdf is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    if out is None:
        out = nt.nodes.new("ShaderNodeOutputMaterial")
    if not out.inputs["Surface"].is_linked:
        nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    if isinstance(color, (tuple, list)):
        c = tuple(color)[:3]
        bsdf.inputs["Base Color"].default_value = (c[0], c[1], c[2], 1.0)
        bsdf.inputs["Emission Color"].default_value = (c[0], c[1], c[2], 1.0)
    else:
        nt.links.new(color, bsdf.inputs["Base Color"])
        nt.links.new(color, bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = float(emission)
    bsdf.inputs["Roughness"].default_value = float(roughness)
    bsdf.inputs["Metallic"].default_value = float(metallic)
    bsdf.inputs["Coat Weight"].default_value = float(coat)
    spec = bsdf.inputs.get("Specular IOR Level")
    if spec is not None:
        spec.default_value = 0.25
    return mat


def _card_material(rt, name, slot, colors=None, pattern="gradient", seed=0, aspect=1.0,
                   border=0.022, glow=0.55, haze=0.0, haze_color=(0.0, 0.0, 0.0)):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    if slot is not None:
        img = slot[0]
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.interpolation = "Cubic"
        tex.extension = "EXTEND"
        col = tex.outputs["Color"]
        if haze > 0.0:
            col = _mix(nt, haze, col, haze_color)
        return _finish_material(mat, col, nt, emission=glow + 0.6, roughness=0.42)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    col = _pattern_color(nt, tc.outputs["UV"], pattern, colors, seed, border, glow, aspect)
    col = _saturate(nt, col, 1.16, 0.96)
    if haze > 0.0:
        col = _mix(nt, haze, col, haze_color)
    return _finish_material(mat, col, nt, emission=glow, roughness=0.42)


def _backdrop_material(rt, name, center_color, edge_color, strength=1.0, center=(0.5, 0.42), aspect=1.76):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["UV"], sep.inputs[0])
    u, v = sep.outputs[0], sep.outputs[1]
    du = _math(nt, "SUBTRACT", u, center[0])
    dv = _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", v, center[1]), 1.0 / aspect)
    dist = _math(nt, "SQRT", _math(nt, "ADD", _math(nt, "MULTIPLY", du, du), _math(nt, "MULTIPLY", dv, dv)))
    g = _math(nt, "POWER", _math(nt, "SUBTRACT", 1.0, _math(nt, "MULTIPLY", dist, 2.5), clamp=True), 2.0)
    col = _mix(nt, g, edge_color, center_color)
    return _finish_material(mat, col, nt, emission=strength, roughness=1.0)


def _wrap_uv(nt, uv, outside):
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uv, sep.inputs[0])
    outs = []
    for i in range(2):
        s = sep.outputs[i]
        if outside == "clamp":
            n = nt.nodes.new("ShaderNodeClamp")
            nt.links.new(s, n.inputs[0])
            n.inputs[1].default_value = 0.0
            n.inputs[2].default_value = 1.0
            outs.append(n.outputs[0])
        elif outside == "repeat":
            outs.append(_math(nt, "WRAP", s, 1.0, 0.0))
        else:
            outs.append(_math(nt, "PINGPONG", s, 1.0))
    comb = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(outs[0], comb.inputs[0])
    nt.links.new(outs[1], comb.inputs[1])
    return comb.outputs[0]


def _set_eevee_rt(scene):
    _enable_raytracing(scene)


def _fits(points, cam_pos, look_at, lens, aspect, mu, mv):
    """True when every point projects inside the given normalised frame margins."""
    cam = Vector(cam_pos)
    fwd = (Vector(look_at) - cam).normalized()
    right = fwd.cross(Vector((0.0, 0.0, 1.0)))
    if right.length < 1e-6:
        right = Vector((1.0, 0.0, 0.0))
    right.normalize()
    up = right.cross(fwd)
    tu = 18.0 / lens
    tv = tu / aspect
    for p in points:
        d = Vector(p) - cam
        z = d.dot(fwd)
        if z <= 0.05:
            return False
        if abs(d.dot(right) / z) > tu * mu:
            return False
        if abs(d.dot(up) / z) > tv * mv:
            return False
    return True


def _auto_distance(points, cam_pos_fn, look_at, lens, aspect, mu=0.92, mv=0.86,
                   d_min=2.0, d_max=500.0):
    """Smallest camera distance (along cam_pos_fn(d)) that fits all points."""
    def ok(d):
        return _fits(points, cam_pos_fn(d), look_at, lens, aspect, mu, mv)

    hi = max(d_min, 1.0)
    while hi < d_max and not ok(hi):
        hi = min(d_max, hi * 1.25)
    if not ok(hi):
        return hi
    lo = hi / 1.25
    for _ in range(26):
        mid = (lo + hi) * 0.5
        if ok(mid):
            hi = mid
        else:
            lo = mid
    return hi


# ---------------------------------------------------------------------------
# carousel
# ---------------------------------------------------------------------------
@core.register(
    "carousel",
    group="spatial",
    summary="Ring of image cards (or gradient placeholder cards) rotating around a vertical axis — AE Carousel Creator / pt_Carousel style.",
    params={
        "count": {"type": "int", "default": 10, "min": 3, "max": 40, "desc": "number of cards on the ring"},
        "radius": {"type": "float", "default": 3.4, "min": 0.5, "max": 30.0, "desc": "ring radius (m)"},
        "card_width": {"type": "float", "default": 1.8, "min": 0.1, "max": 12.0, "desc": "card width (m)"},
        "card_height": {"type": "float", "default": 2.45, "min": 0.1, "max": 14.0, "desc": "card height (m)"},
        "corner_radius": {"type": "float", "default": 0.12, "min": 0.0, "max": 3.0, "desc": "card corner radius (m)"},
        "images": {"type": "list", "default": [], "desc": "image paths (absolute, or relative to repo root); cycled to fill the ring"},
        "image_dir": {"type": "str", "default": "", "desc": "directory of images used when images is empty"},
        "colors": {"type": "list", "default": list(_DEFAULT_COLORS), "desc": "hex colours for gradient placeholder cards"},
        "rotation_speed": {"type": "float", "default": 1.0, "min": -10.0, "max": 10.0, "desc": "turns per loop (1.0 = one full 360° turn over the frame range; negative reverses)"},
        "tilt": {"type": "float", "default": 9.0, "min": -30.0, "max": 75.0, "desc": "camera elevation above the ring (degrees)"},
        "camera_distance": {"type": "float", "default": 0.0, "min": 0.0, "max": 200.0, "desc": "camera distance; 0 = auto-fit"},
        "camera_height": {"type": "float", "default": 0.0, "min": 0.0, "max": 200.0, "desc": "camera height; 0 = derived from tilt"},
        "camera_lens": {"type": "float", "default": 45.0, "min": 10.0, "max": 300.0, "desc": "camera focal length (mm)"},
        "labels": {"type": "bool", "default": True, "desc": "draw index labels on placeholder cards"},
        "glow": {"type": "float", "default": 0.32, "min": 0.0, "max": 8.0, "desc": "emission strength of the card surfaces"},
        "bg": {"type": "color", "default": "#06070c", "desc": "background colour"},
        "seed": {"type": "int", "default": 0, "desc": "local seed (placeholder pattern variation)"},
    },
    example={"count": 10, "radius": 3.4, "rotation_speed": 1.0, "images": ["examples/assets/spatial_sample_01.png", "examples/assets/spatial_sample_02.png"]},
    notes="Cards live on a ring around Z in the Carousel collection; Carousel_Pivot holds the linear 360° loop keyframe (CYCLES modifier). Images are cover-cropped (centre crop, sRGB). Placeholder cards use procedural gradients + index labels. Only sets the camera when the scene has none.",
)
def op_carousel(rt, count=10, radius=3.4, card_width=1.8, card_height=2.45, corner_radius=0.12,
                images=None, image_dir="", colors=None, rotation_speed=1.0, tilt=9.0,
                camera_distance=0.0, camera_height=0.0, camera_lens=45.0, labels=True,
                glow=0.55, bg="#06070c", seed=0):
    colors = [_rgb(rt, c) for c in (colors or _DEFAULT_COLORS)]
    bgc = _rgb(rt, bg)
    col = rt.collection("Carousel")
    slots, n_loaded = _gather_image_slots(rt, images, image_dir, count)
    pivot = bpy.data.objects.new("Carousel_Pivot", None)
    pivot.empty_display_size = 0.5
    col.objects.link(pivot)
    label_mat = rt.emissive("Spatial_Label_Mat", "#ffffff", 1.8) if labels else None
    img_cache = {}
    card_aspect = card_width / max(card_height, 1e-4)
    n_img = 0
    for i in range(count):
        slot = slots[i]
        mesh = _rounded_rect_mesh("Carousel_CardMesh_%02d" % i, card_width, card_height, corner_radius)
        if slot is not None:
            img, img_aspect = slot
            _cover_uv(mesh, img_aspect, card_aspect)
            key = img.name
            if key not in img_cache:
                img_cache[key] = _card_material(rt, "Spatial_Carousel_Img_%d" % len(img_cache), slot,
                                                aspect=card_aspect, border=0.0, glow=glow)
            mat = img_cache[key]
            n_img += 1
        else:
            pal = _palette(colors, i)
            pat = _PATTERNS[i % len(_PATTERNS)]
            mat = _card_material(rt, "Spatial_Carousel_Ph_%02d" % i, None, pal, pat, seed + i * 7,
                                 card_aspect, border=0.022, glow=glow)
        theta = _TAU * i / count
        ob = _add_obj(rt, col, mesh, "Carousel_Card_%02d" % i, mat,
                      loc=(radius * math.sin(theta), -radius * math.cos(theta), 0.0),
                      rot=(0.0, 0.0, theta), parent=pivot, thickness=0.035)
        if slot is None and labels:
            _add_label(rt, col, "Carousel_Label_%02d" % i, "%02d" % (i + 1), card_height * 0.22,
                       label_mat, ob, (-card_width / 2 + 0.15, -0.03, -card_height / 2 + 0.14))
    # floor + glow ring + backdrop
    floor_z = -card_height * 0.5 - 0.62
    floor_mat = rt.material("Spatial_Floor_Mat", color="#0b0d15", roughness=0.2, metallic=0.65)
    floor = _add_obj(rt, col, _rounded_rect_mesh("Carousel_FloorMesh", 80.0, 80.0, 0.0), "Carousel_Floor",
                     floor_mat, loc=(0.0, 0.0, floor_z), rot=(-math.pi / 2.0, 0.0, 0.0))
    ring_mat = rt.emissive("Spatial_Ring_Mat", colors[0] if colors else "#ffffff", 3.0)
    _add_obj(rt, col, _torus_mesh("Carousel_RingMesh", radius, 0.024, 144, 8), "Carousel_Ring",
             ring_mat, loc=(0.0, 0.0, floor_z + 0.03))
    accent = colors[0] if colors else (1.0, 1.0, 1.0)
    bd_mat = _backdrop_material(rt, "Spatial_Carousel_Backdrop_Mat", _mixc(_mixc(bgc, (0.03, 0.05, 0.13), 0.9), accent, 0.06), bgc, 1.0)
    _add_obj(rt, col, _rounded_rect_mesh("Carousel_BackdropMesh", 90.0, 50.0, 0.0), "Carousel_Backdrop",
             bd_mat, loc=(0.0, 26.0, 7.0))
    rt.world(bg, 0.3)
    rt.studio_lights(key=180.0, fill=50.0, rim=130.0)
    _set_eevee_rt(rt.scene)
    # camera (only when the scene has none)
    if rt.scene.camera is None:
        lens = float(camera_lens)
        res = rt.options.get("resolution", [1280, 720])
        aspect = float(res[0]) / float(res[1])
        look = Vector((0.0, 0.0, -0.05))
        tilt_t = math.tan(math.radians(tilt))
        cam_z_fixed = float(camera_height) if camera_height > 0.0 else None

        def _cam_pos(d):
            z = cam_z_fixed if cam_z_fixed is not None else tilt_t * d + 0.15
            return Vector((0.0, -d, z))

        pts = []
        for i in range(count):
            th = _TAU * i / count
            c, s = math.cos(th), math.sin(th)
            for sx in (-1.0, 1.0):
                for sz in (-1.0, 1.0):
                    lx, lz = sx * card_width * 0.5, sz * card_height * 0.5
                    pts.append((radius * s + lx * c, -radius * c + lx * s, lz))
        if camera_distance > 0.0:
            dist = float(camera_distance)
        else:
            dist = _auto_distance(pts, _cam_pos, look, lens, aspect, mu=0.92, mv=0.86,
                                  d_min=max(radius + 1.0, 3.0))
        rt.set_camera(location=_cam_pos(dist), look_at=look, lens=lens)
    # loop rotation keyframes
    f0, f1 = int(rt.scene.frame_start), int(rt.scene.frame_end)
    if f1 > f0 and rotation_speed != 0.0:
        pivot.rotation_euler = (0.0, 0.0, 0.0)
        pivot.keyframe_insert("rotation_euler", index=2, frame=f0)
        pivot.rotation_euler = (0.0, 0.0, _TAU * float(rotation_speed))
        pivot.keyframe_insert("rotation_euler", index=2, frame=f1)
        _linearize(pivot, cyclic=True)
    return {
        "collection": "Carousel",
        "cards": count,
        "image_cards": n_img,
        "placeholder_cards": count - n_img,
        "distinct_images": n_loaded,
        "radius": radius,
        "loop_frames": [f0, f1],
        "rotation_speed_turns_per_loop": rotation_speed,
    }


# ---------------------------------------------------------------------------
# image_wall
# ---------------------------------------------------------------------------
def _wave_phase(mode, c, r, cols, rows, shift):
    fx = c / (cols - 1.0) if cols > 1 else 0.0
    fy = r / (rows - 1.0) if rows > 1 else 0.0
    if mode == "diagonal":
        return shift * (fx * 0.75 + fy * 0.5)
    if mode == "ripple":
        nx = (c - (cols - 1) / 2.0) / max(cols / 2.0, 1e-6)
        ny = (r - (rows - 1) / 2.0) / max(rows / 2.0, 1e-6)
        return shift * 0.5 * math.hypot(nx, ny)
    if mode == "columns":
        return shift * fx
    if mode == "rows":
        return shift * fy
    return 0.0


@core.register(
    "image_wall",
    group="spatial",
    summary="rows x cols wall of image / gradient cards with a looping Z sine wave stagger — AE ImagesWall (图片墙) style.",
    params={
        "rows": {"type": "int", "default": 3, "min": 1, "max": 12, "desc": "number of rows"},
        "cols": {"type": "int", "default": 4, "min": 1, "max": 16, "desc": "number of columns"},
        "card_width": {"type": "float", "default": 1.55, "min": 0.1, "max": 12.0, "desc": "card width (m)"},
        "card_height": {"type": "float", "default": 1.1, "min": 0.1, "max": 12.0, "desc": "card height (m)"},
        "gap_x": {"type": "float", "default": 0.2, "min": 0.0, "max": 5.0, "desc": "horizontal gap (m)"},
        "gap_y": {"type": "float", "default": 0.42, "min": 0.0, "max": 5.0, "desc": "vertical gap (m)"},
        "corner_radius": {"type": "float", "default": 0.07, "min": 0.0, "max": 2.0, "desc": "card corner radius (m)"},
        "images": {"type": "list", "default": [], "desc": "image paths (absolute, or relative to repo root); cycled over the grid"},
        "image_dir": {"type": "str", "default": "", "desc": "directory of images used when images is empty"},
        "colors": {"type": "list", "default": list(_DEFAULT_COLORS), "desc": "hex colours for gradient placeholder cards"},
        "wave": {"type": "float", "default": 0.22, "min": 0.0, "max": 5.0, "desc": "Z sine amplitude (m); 0 disables the wave"},
        "wave_cycles": {"type": "int", "default": 1, "min": 1, "max": 12, "desc": "sine cycles per loop (integer keeps the loop seamless)"},
        "wave_shift": {"type": "float", "default": 1.0, "min": 0.0, "max": 10.0, "desc": "phase spread across the wall (cycles)"},
        "wave_mode": {"type": "enum", "choices": ["diagonal", "ripple", "columns", "rows"], "default": "diagonal", "desc": "how the phase is distributed"},
        "labels": {"type": "bool", "default": True, "desc": "draw index labels on placeholder cards"},
        "camera_distance": {"type": "float", "default": 0.0, "min": 0.0, "max": 300.0, "desc": "camera distance; 0 = auto-fit"},
        "camera_angle": {"type": "float", "default": 0.0, "min": -70.0, "max": 70.0, "desc": "horizontal camera orbit offset (degrees)"},
        "camera_lens": {"type": "float", "default": 50.0, "min": 10.0, "max": 300.0, "desc": "camera focal length (mm)"},
        "glow": {"type": "float", "default": 0.32, "min": 0.0, "max": 8.0, "desc": "emission strength of the card surfaces"},
        "bg": {"type": "color", "default": "#06070c", "desc": "background colour"},
        "seed": {"type": "int", "default": 0, "desc": "local seed (placeholder pattern variation)"},
    },
    example={"rows": 3, "cols": 4, "wave": 0.28, "wave_mode": "ripple"},
    notes="Cards are placed in the XZ plane facing -Y in the ImageWall collection, top-left first. Each card gets its own Z sine keyframes over the frame range (integer wave_cycles => seamless loop, CYCLES modifier). Only sets the camera when the scene has none.",
)
def op_image_wall(rt, rows=3, cols=4, card_width=1.55, card_height=1.1, gap_x=0.2, gap_y=0.42,
                  corner_radius=0.07, images=None, image_dir="", colors=None, wave=0.22,
                  wave_cycles=1, wave_shift=1.0, wave_mode="diagonal", labels=True,
                  camera_distance=0.0, camera_angle=0.0, camera_lens=50.0, glow=0.55,
                  bg="#06070c", seed=0):
    colors = [_rgb(rt, c) for c in (colors or _DEFAULT_COLORS)]
    bgc = _rgb(rt, bg)
    col = rt.collection("ImageWall")
    total = rows * cols
    slots, n_loaded = _gather_image_slots(rt, images, image_dir, total)
    label_mat = rt.emissive("Spatial_Label_Mat", "#ffffff", 1.8) if labels else None
    img_cache = {}
    card_aspect = card_width / max(card_height, 1e-4)
    W = cols * card_width + (cols - 1) * gap_x
    H = rows * card_height + (rows - 1) * gap_y
    f0, f1 = int(rt.scene.frame_start), int(rt.scene.frame_end)
    dur = max(1, f1 - f0)
    n_keys = max(12, 12 * int(wave_cycles))
    n_img = 0
    for r in range(rows):
        for c in range(cols):
            idx = r * cols + c
            slot = slots[idx]
            x = -W / 2.0 + card_width / 2.0 + c * (card_width + gap_x)
            z = H / 2.0 - card_height / 2.0 - r * (card_height + gap_y)
            mesh = _rounded_rect_mesh("ImageWall_CardMesh_%02d" % idx, card_width, card_height, corner_radius)
            if slot is not None:
                img, img_aspect = slot
                _cover_uv(mesh, img_aspect, card_aspect)
                key = img.name
                if key not in img_cache:
                    img_cache[key] = _card_material(rt, "Spatial_Wall_Img_%d" % len(img_cache), slot,
                                                    aspect=card_aspect, border=0.0, glow=glow)
                mat = img_cache[key]
                n_img += 1
            else:
                pal = _palette(colors, idx)
                pat = _PATTERNS[(idx + r) % len(_PATTERNS)]
                mat = _card_material(rt, "Spatial_Wall_Ph_%02d" % idx, None, pal, pat,
                                     seed + idx * 7, card_aspect, border=0.022, glow=glow)
            ob = _add_obj(rt, col, mesh, "ImageWall_Card_%02d" % idx, mat, loc=(x, 0.0, z), thickness=0.03)
            if slot is None and labels:
                _add_label(rt, col, "ImageWall_Label_%02d" % idx, "%02d" % (idx + 1), card_height * 0.26,
                           label_mat, ob, (-card_width / 2 + 0.12, -0.03, -card_height / 2 + 0.1))
            if wave > 0.0 and f1 > f0:
                ph = _wave_phase(wave_mode, c, r, cols, rows, wave_shift)
                for k in range(n_keys + 1):
                    t = k / float(n_keys)
                    f = int(round(f0 + dur * t))
                    ob.location.z = z + wave * math.sin(_TAU * (wave_cycles * t + ph))
                    ob.keyframe_insert("location", index=2, frame=f)
                _linearize(ob, cyclic=True)
    # backdrop
    accent = colors[0] if colors else (1.0, 1.0, 1.0)
    bd_mat = _backdrop_material(rt, "Spatial_Wall_Backdrop_Mat", _mixc(_mixc(bgc, (0.03, 0.05, 0.13), 0.9), accent, 0.08), bgc, 1.0, center=(0.5, 0.5))
    bd_w = max(W * 2.4, 26.0)
    bd_h = max(H * 2.6, 18.0)
    _add_obj(rt, col, _rounded_rect_mesh("ImageWall_BackdropMesh", bd_w, bd_h, 0.0), "ImageWall_Backdrop",
             bd_mat, loc=(0.0, 3.2, 0.0))
    rt.world(bg, 0.35)
    rt.studio_lights(key=600.0, fill=220.0, rim=400.0)
    _set_eevee_rt(rt.scene)
    if rt.scene.camera is None:
        lens = float(camera_lens)
        ang = math.radians(camera_angle)
        res = rt.options.get("resolution", [1280, 720])
        aspect = float(res[0]) / float(res[1])
        look = Vector((0.0, 0.0, 0.0))

        def _cam_pos(d):
            return Vector((d * math.sin(ang), -d * math.cos(ang), math.tan(math.radians(3.0)) * d + 0.05))

        pts = []
        for r in range(rows):
            for c in range(cols):
                x = -W / 2.0 + card_width / 2.0 + c * (card_width + gap_x)
                z = H / 2.0 - card_height / 2.0 - r * (card_height + gap_y)
                for sx in (-1.0, 1.0):
                    for sz in (-1.0, 1.0):
                        for dz in ((-wave, wave) if wave > 0.0 else (0.0,)):
                            pts.append((x + sx * card_width * 0.5, 0.0, z + sz * card_height * 0.5 + dz))
        if camera_distance > 0.0:
            dist = float(camera_distance)
        else:
            dist = _auto_distance(pts, _cam_pos, look, lens, aspect, mu=0.92, mv=0.88, d_min=4.0)
        rt.set_camera(location=_cam_pos(dist), look_at=look, lens=lens)
    return {
        "collection": "ImageWall",
        "cards": total,
        "rows": rows,
        "cols": cols,
        "image_cards": n_img,
        "placeholder_cards": total - n_img,
        "distinct_images": n_loaded,
        "wave": wave,
        "wave_mode": wave_mode,
        "loop_frames": [f0, f1],
    }


# ---------------------------------------------------------------------------
# multiplane
# ---------------------------------------------------------------------------
@core.register(
    "multiplane",
    group="spatial",
    summary="N image / gradient cards at different depths with an animated camera (push-in, orbit, pan) for true parallax — AE pt_Multiplane style.",
    params={
        "count": {"type": "int", "default": 5, "min": 2, "max": 12, "desc": "number of depth layers"},
        "images": {"type": "list", "default": [], "desc": "image paths (absolute, or relative to repo root); back layer first, cycled if fewer than count"},
        "image_dir": {"type": "str", "default": "", "desc": "directory of images used when images is empty"},
        "colors": {"type": "list", "default": list(_DEFAULT_COLORS), "desc": "hex colours for gradient placeholder layers"},
        "spread": {"type": "float", "default": 3.5, "min": 0.5, "max": 60.0, "desc": "depth range between back and front layer (m)"},
        "layer_width": {"type": "float", "default": 5.2, "min": 0.5, "max": 40.0, "desc": "width of the back (largest) layer (m)"},
        "layer_height": {"type": "float", "default": 3.25, "min": 0.5, "max": 30.0, "desc": "height of the back (largest) layer (m)"},
        "front_scale": {"type": "float", "default": 0.4, "min": 0.1, "max": 1.0, "desc": "apparent size of the nearest layer relative to the back layer at rest"},
        "corner_radius": {"type": "float", "default": 0.08, "min": 0.0, "max": 2.0, "desc": "layer corner radius (m)"},
        "camera_move": {"type": "enum", "choices": ["push_in", "push_out", "orbit", "orbit_push", "pan", "static"], "default": "orbit_push", "desc": "camera move over the frame range"},
        "speed": {"type": "float", "default": 1.0, "min": 0.0, "max": 5.0, "desc": "travel multiplier for the camera move"},
        "pingpong": {"type": "bool", "default": False, "desc": "camera goes out and back (loops seamlessly)"},
        "push_distance": {"type": "float", "default": 2.0, "min": 0.0, "max": 40.0, "desc": "dolly distance at speed 1 (m, clamped so the camera never enters the front layer)"},
        "orbit_angle": {"type": "float", "default": 16.0, "min": 0.0, "max": 70.0, "desc": "total horizontal arc at speed 1 (degrees)"},
        "pan_distance": {"type": "float", "default": 1.8, "min": 0.0, "max": 30.0, "desc": "lateral camera travel at speed 1 (m)"},
        "camera_distance": {"type": "float", "default": 0.0, "min": 0.0, "max": 200.0, "desc": "camera distance from origin; 0 = auto-fit"},
        "camera_lens": {"type": "float", "default": 45.0, "min": 10.0, "max": 300.0, "desc": "camera focal length (mm)"},
        "camera_height": {"type": "float", "default": 0.5, "min": -20.0, "max": 60.0, "desc": "camera height (m)"},
        "labels": {"type": "bool", "default": True, "desc": "draw index labels on placeholder layers"},
        "glow": {"type": "float", "default": 0.32, "min": 0.0, "max": 8.0, "desc": "emission strength of the layer surfaces"},
        "bg": {"type": "color", "default": "#06070c", "desc": "background colour"},
        "seed": {"type": "int", "default": 0, "desc": "local seed (placeholder pattern variation)"},
    },
    example={"count": 5, "spread": 3.5, "camera_move": "orbit_push", "speed": 1.0},
    notes="Layers sit in the Multiplane collection at y = +spread/2 (back) .. -spread/2 (front), all facing -Y. Physical layer sizes are derived from the desired apparent size at rest (back = layer_width x layer_height, front = front_scale of that), so any spread still reads as a tunnel; back layers get a haze toward bg. The scene camera is repositioned and animated (24 linear keys with smoothstep easing). push_in/push_out/orbit/pan are one-way unless pingpong=true.",
)
def op_multiplane(rt, count=5, images=None, image_dir="", colors=None, spread=3.5, layer_width=5.2,
                  layer_height=3.25, front_scale=0.4, corner_radius=0.08, camera_move="orbit_push",
                  speed=1.0, pingpong=False, push_distance=2.0, orbit_angle=16.0, pan_distance=1.8,
                  camera_distance=0.0, camera_lens=45.0, camera_height=0.5, labels=True,
                  glow=0.55, bg="#06070c", seed=0):
    colors = [_rgb(rt, c) for c in (colors or _DEFAULT_COLORS)]
    bgc = _rgb(rt, bg)
    col = rt.collection("Multiplane")
    slots, n_loaded = _gather_image_slots(rt, images, image_dir, count)
    label_mat = rt.emissive("Spatial_Label_Mat", "#ffffff", 1.8) if labels else None
    img_cache = {}
    n_img = 0
    lens = float(camera_lens)
    tan_h = 18.0 / lens
    res = rt.options.get("resolution", [1280, 720])
    frame_aspect = float(res[0]) / float(res[1])
    y_front = -spread * 0.5
    y_back = spread * 0.5
    # auto camera distance: back layer fills ~88% of the frame width at rest
    D = max(layer_width / (2.0 * tan_h * 0.88) - y_back,
            layer_height * frame_aspect / (2.0 * tan_h * 0.86) - y_back,
            y_front + 2.2, 3.0)
    if camera_distance > 0.0:
        D = float(camera_distance)
    for i in range(count):
        t = i / float(count - 1)
        y = spread * 0.5 - spread * t
        # physical size is derived from the desired APPARENT size at rest:
        # back layer = 100%, front layer = front_scale (so deeper spread still reads as a tunnel)
        s = ((D + y) / (D + y_back)) * (1.0 + (front_scale - 1.0) * t)
        w = layer_width * s
        h = layer_height * s
        aspect = w / max(h, 1e-4)
        haze = 0.42 * (1.0 - t)
        slot = slots[i]
        mesh = _rounded_rect_mesh("Multiplane_LayerMesh_%02d" % i, w, h, corner_radius)
        if slot is not None:
            img, img_aspect = slot
            _cover_uv(mesh, img_aspect, aspect)
            key = (img.name, round(haze, 3))
            if key not in img_cache:
                img_cache[key] = _card_material(rt, "Spatial_Multiplane_Img_%d" % len(img_cache), slot,
                                                aspect=aspect, border=0.0, glow=glow, haze=haze, haze_color=bgc)
            mat = img_cache[key]
            n_img += 1
        else:
            pal = [_mixc(c, bgc, haze) for c in _palette(colors, i)]
            pat = _PATTERNS[i % len(_PATTERNS)]
            mat = _card_material(rt, "Spatial_Multiplane_Ph_%02d" % i, None, pal, pat, seed + i * 7,
                                 aspect, border=0.022, glow=glow)
        ob = _add_obj(rt, col, mesh, "Multiplane_Layer_%02d" % i, mat, loc=(0.0, y, 0.0), thickness=0.03)
        if slot is None and labels:
            _add_label(rt, col, "Multiplane_Label_%02d" % i, "%02d" % (i + 1), h * 0.13,
                       label_mat, ob, (-w / 2 + 0.11, -0.03, -h / 2 + 0.1))
    # backdrop behind everything
    accent = colors[0] if colors else (1.0, 1.0, 1.0)
    bd_mat = _backdrop_material(rt, "Spatial_Multiplane_Backdrop_Mat", _mixc(_mixc(bgc, (0.03, 0.05, 0.13), 0.9), accent, 0.08), bgc, 1.0, center=(0.5, 0.5))
    _add_obj(rt, col, _rounded_rect_mesh("Multiplane_BackdropMesh", 70.0, 40.0, 0.0), "Multiplane_Backdrop",
             bd_mat, loc=(0.0, spread * 0.5 + 6.0, 0.0))
    rt.world(bg, 0.35)
    rt.studio_lights(key=550.0, fill=200.0, rim=380.0)
    _set_eevee_rt(rt.scene)
    # camera
    cam = rt.get_camera()
    cam.data.type = "PERSP"
    cam.data.lens = lens
    target = Vector((0.0, 0.0, 0.1))
    cam_z = float(camera_height)
    base = Vector((0.0, -D, cam_z))
    arc = math.radians(float(orbit_angle) * float(speed))
    push = min(float(push_distance) * float(speed), max(0.0, (D + y_front - 1.3) * 0.8))
    pan = float(pan_distance) * float(speed)
    f0, f1 = int(rt.scene.frame_start), int(rt.scene.frame_end)

    def _pose(p):
        if pingpong:
            p = 1.0 - abs(2.0 * p - 1.0)
        e = _smooth(p)
        pos = base.copy()
        if camera_move == "push_in":
            pos.y = base.y + push * e
        elif camera_move == "push_out":
            pos.y = base.y + push * (1.0 - e)
        elif camera_move == "pan":
            pos.x = base.x - pan * 0.5 + pan * e
        elif camera_move in ("orbit", "orbit_push"):
            a = -arc * 0.5 + arc * e
            pos.x = D * math.sin(a)
            pos.y = -D * math.cos(a)
            if camera_move == "orbit_push":
                pos.y += push * e
        return pos

    if camera_move != "static" and f1 > f0:
        n_keys = 24
        for k in range(n_keys + 1):
            p = k / float(n_keys)
            f = int(round(f0 + (f1 - f0) * p))
            cam.location = _pose(p)
            rt.look_at(cam, target)
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_euler", frame=f)
        _linearize(cam)
    else:
        cam.location = base
        rt.look_at(cam, target)
    return {
        "collection": "Multiplane",
        "layers": count,
        "image_layers": n_img,
        "placeholder_layers": count - n_img,
        "distinct_images": n_loaded,
        "spread": spread,
        "camera_move": camera_move,
        "camera_distance": round(D, 3),
        "loop_frames": [f0, f1],
    }


# ---------------------------------------------------------------------------
# projection
# ---------------------------------------------------------------------------
def _projection_geometry(rt, geometry, subdiv, seed):
    """Return (meshes, bounds) — all meshes are built in world coordinates."""
    meshes = []
    if geometry == "plane":
        cuts = max(1, int(subdiv))
        mesh = _grid_plane_mesh("Projection_PlaneMesh", 7.2, 4.2, cuts, cuts, center=(0.0, 0.0, 2.12))
        # gentle relief so the plane reads as a 3D surface under projection and camera parallax
        for v in mesh.vertices:
            v.co.y = 0.18 * math.sin(v.co.x * 1.35 + 0.4) * math.cos(v.co.z * 1.5)
        mesh.update()
        meshes.append(mesh)
    elif geometry == "grid":
        nx, ny, nz = 7, 2, 4
        sx, sy, sz = 0.62, 0.62, 0.62
        px, py, pz = 0.9, 0.95, 0.95
        idx = 0
        for iz in range(nz):
            for iy in range(ny):
                for ix in range(nx):
                    x = (ix - (nx - 1) / 2.0) * px
                    y = (iy - (ny - 1) / 2.0) * py
                    z = sz / 2.0 + 0.04 + iz * pz
                    meshes.append(_box_mesh_world("Projection_GridMesh_%02d" % idx, (sx, sy, sz), (x, y, z)))
                    idx += 1
    elif geometry == "spheres":
        specs = [
            (1.0, (0.0, 0.0, 1.0)), (0.65, (-1.6, -0.3, 0.65)), (0.8, (1.7, 0.2, 0.8)),
            (0.45, (2.8, -0.5, 0.45)), (0.5, (-2.7, 0.35, 0.5)), (0.35, (0.95, -1.05, 0.35)),
            (0.4, (-0.9, -1.1, 0.4)), (0.55, (0.2, 1.0, 0.55)), (0.3, (-2.15, 1.1, 0.3)),
            (0.3, (2.25, 1.15, 0.3)),
        ]
        seg = max(16, min(96, int(subdiv) * 2))
        for i, (rad, loc) in enumerate(specs):
            meshes.append(_sphere_mesh_world("Projection_SphereMesh_%02d" % i, rad, loc, seg))
    else:  # boxes
        specs = [
            ((1.7, 1.7, 1.7), (0.0, 0.0, 0.85), 0.20),
            ((0.95, 0.95, 2.9), (-1.85, 0.35, 1.45), -0.15),
            ((2.3, 1.1, 0.85), (1.95, -0.25, 0.425), 0.12),
            ((0.75, 0.75, 0.75), (1.05, -1.15, 0.375), 0.5),
            ((1.15, 1.15, 2.0), (3.05, 0.75, 1.0), -0.3),
            ((1.25, 1.25, 1.25), (-3.15, -0.45, 0.625), 0.35),
            ((0.6, 0.6, 1.55), (-0.95, -1.15, 0.775), 0.1),
            ((0.8, 0.8, 0.8), (0.55, 1.15, 0.4), 0.25),
        ]
        cuts = max(1, min(6, int(subdiv) // 8))
        for i, (size, loc, rz) in enumerate(specs):
            meshes.append(_box_mesh_world("Projection_BoxMesh_%02d" % i, size, loc, rz, cuts=cuts))
    return meshes


def _bake_projector_uv(mesh, proj_inv, lens, aspect, layer_name="ProjUV"):
    uv = mesh.uv_layers.get(layer_name) or mesh.uv_layers.new(name=layer_name)
    mesh.uv_layers.active = uv
    try:
        uv.active_render = True
    except Exception:
        pass
    fu = lens / 36.0
    fv = lens / 36.0 * aspect
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            pc = proj_inv @ co
            z = -pc.z
            if z > 1e-3:
                u = 0.5 + (pc.x / z) * fu
                v = 0.5 + (pc.y / z) * fv
                u = min(max(u, -8.0), 9.0)
                v = min(max(v, -8.0), 9.0)
            else:
                u = 0.5 + (2.0 if pc.x >= 0.0 else -2.0)
                v = 0.5 + (2.0 if pc.y >= 0.0 else -2.0)
            uv.data[li].uv = (u, v)


def _projection_material(rt, slot, pattern, colors, seed, outside, glow, aspect):
    mat = bpy.data.materials.new("Spatial_Projection_Mat")
    mat.use_nodes = True
    nt = mat.node_tree
    uvn = nt.nodes.new("ShaderNodeUVMap")
    uvn.uv_map = "ProjUV"
    if slot is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = slot[0]
        tex.interpolation = "Cubic"
        tex.extension = {"clamp": "EXTEND", "repeat": "REPEAT", "mirror": "MIRROR"}[outside]
        nt.links.new(uvn.outputs[0], tex.inputs[0])
        return _finish_material(mat, tex.outputs["Color"], nt, emission=glow + 0.35, roughness=0.4)
    uv = _wrap_uv(nt, uvn.outputs[0], outside)
    col = _pattern_color(nt, uv, pattern, colors, seed, 0.0, glow, aspect, overlay=1.7)
    col = _saturate(nt, col, 1.24, 0.96)
    return _finish_material(mat, col, nt, emission=glow, roughness=0.4)


@core.register(
    "projection",
    group="spatial",
    summary="Projection-maps an image or procedural pattern from a fixed projector onto 3D geometry (plane / boxes / grid / spheres) with baked projector UVs, then moves the camera for real perspective parallax — AE Projection 3D style.",
    params={
        "image": {"type": "str", "default": "", "desc": "image path to project (absolute, or relative to repo root); empty = procedural pattern"},
        "pattern": {"type": "enum", "choices": ["gradient", "rings", "checker", "grid", "stripes", "sunburst"], "default": "rings", "desc": "procedural pattern used when image is empty"},
        "colors": {"type": "list", "default": ["#ff2d6f", "#ffb020", "#14e0c8", "#3d6bff"], "desc": "hex colours for the procedural pattern"},
        "geometry": {"type": "enum", "choices": ["boxes", "plane", "grid", "spheres"], "default": "boxes", "desc": "geometry the projection lands on"},
        "subdiv": {"type": "int", "default": 24, "min": 1, "max": 200, "desc": "plane cuts / sphere segments (boxes & grid derive a small cut count)"},
        "camera_move": {"type": "enum", "choices": ["orbit", "push_in", "pan", "orbit_push", "static"], "default": "orbit", "desc": "camera move over the frame range (the projector never moves)"},
        "speed": {"type": "float", "default": 1.0, "min": 0.0, "max": 5.0, "desc": "travel multiplier for the camera move"},
        "orbit_angle": {"type": "float", "default": 26.0, "min": 0.0, "max": 80.0, "desc": "total orbit arc at speed 1 (degrees)"},
        "push_distance": {"type": "float", "default": 1.5, "min": 0.0, "max": 30.0, "desc": "dolly distance at speed 1 (m)"},
        "pan_distance": {"type": "float", "default": 2.2, "min": 0.0, "max": 30.0, "desc": "lateral travel at speed 1 (m)"},
        "camera_distance": {"type": "float", "default": 0.0, "min": 0.0, "max": 200.0, "desc": "camera distance from the set; 0 = auto-fit"},
        "camera_lens": {"type": "float", "default": 45.0, "min": 10.0, "max": 300.0, "desc": "camera focal length (mm)"},
        "projector_lens": {"type": "float", "default": 0.0, "min": 0.0, "max": 300.0, "desc": "projector focal length; 0 = auto-fit to the geometry"},
        "outside": {"type": "enum", "choices": ["clamp", "repeat", "mirror"], "default": "clamp", "desc": "what the projection shows outside the projector frustum"},
        "glow": {"type": "float", "default": 0.3, "min": 0.0, "max": 8.0, "desc": "emission strength of the projected surface"},
        "floor": {"type": "bool", "default": True, "desc": "add a dark glossy floor at z=0"},
        "bg": {"type": "color", "default": "#06070c", "desc": "background colour"},
        "seed": {"type": "int", "default": 0, "desc": "local seed (pattern variation)"},
    },
    example={"geometry": "boxes", "pattern": "rings", "camera_move": "orbit", "orbit_angle": 26.0},
    notes="A real camera object (Projection_Projector in the Projection collection) defines the projector pose; every vertex gets a projector-space UV baked into the ProjUV layer (never Window/screen coordinates), so the texture stays glued to the geometry while the render camera moves. Projection assumes the render aspect from --resolution (default 16:9). The scene camera is repositioned and animated.",
)
def op_projection(rt, image="", pattern="rings", colors=None, geometry="boxes", subdiv=24,
                  camera_move="orbit", speed=1.0, orbit_angle=26.0, push_distance=1.5,
                  pan_distance=2.2, camera_distance=0.0, camera_lens=45.0, projector_lens=0.0,
                  outside="clamp", glow=0.5, floor=True, bg="#06070c", seed=0):
    colors = [_rgb(rt, c) for c in (colors or ["#ff2d6f", "#ffb020", "#14e0c8", "#3d6bff"])]
    bgc = _rgb(rt, bg)
    col = rt.collection("Projection")
    res = rt.options.get("resolution", [1280, 720])
    aspect = float(res[0]) / float(res[1])
    # 1) geometry (world-space meshes)
    meshes = _projection_geometry(rt, geometry, subdiv, seed)
    # 2) projector camera object + matrix
    pdata = bpy.data.cameras.new("Projection_Projector")
    pdata.sensor_width = 36.0
    proj = bpy.data.objects.new("Projection_Projector", pdata)
    col.objects.link(proj)
    proj.location = Vector((-3.9, -5.8, 4.9))
    rt.look_at(proj, (0.15, 0.0, 1.15))
    pmat = Matrix.Translation(proj.location) @ proj.rotation_euler.to_matrix().to_4x4()
    pinv = pmat.inverted()
    # 3) projector lens (auto-fit to geometry unless given)
    if projector_lens > 0.0:
        lens_p = float(projector_lens)
    else:
        max_x = max_y = 0.0
        for mesh in meshes:
            for v in mesh.vertices:
                pc = pinv @ v.co
                z = -pc.z
                if z > 1e-3:
                    max_x = max(max_x, abs(pc.x) / z)
                    max_y = max(max_y, abs(pc.y) / z)
        lens_p = min(16.92 / max(max_x, 1e-6), 16.92 / aspect / max(max_y, 1e-6))
        lens_p = min(max(lens_p, 8.0), 200.0)
    pdata.lens = lens_p
    # 4) bake projector-space UVs
    for mesh in meshes:
        _bake_projector_uv(mesh, pinv, lens_p, aspect)
    # 5) projected material
    slot = None
    if image:
        ap = _abspath(image)
        if os.path.isfile(ap):
            slot = _load_image(rt, ap)
        else:
            rt.log("spatial: projection image not found, falling back to pattern:", ap)
    mat = _projection_material(rt, slot, pattern, colors, seed, outside, glow, aspect)
    # 6) objects
    for i, mesh in enumerate(meshes):
        _add_obj(rt, col, mesh, "Projection_Surface_%02d" % i, mat)
    # 7) floor, lights, world
    if floor:
        floor_mat = rt.material("Spatial_Floor_Mat", color="#0b0d15", roughness=0.2, metallic=0.65)
        _add_obj(rt, col, _rounded_rect_mesh("Projection_FloorMesh", 80.0, 80.0, 0.0), "Projection_Floor",
                 floor_mat, loc=(0.0, 0.0, 0.0), rot=(-math.pi / 2.0, 0.0, 0.0))
    accent = colors[0] if colors else (1.0, 1.0, 1.0)
    bd_mat = _backdrop_material(rt, "Spatial_Projection_Backdrop_Mat", _mixc(_mixc(bgc, (0.03, 0.05, 0.13), 0.9), accent, 0.06), bgc, 1.0)
    _add_obj(rt, col, _rounded_rect_mesh("Projection_BackdropMesh", 90.0, 50.0, 0.0), "Projection_Backdrop",
             bd_mat, loc=(0.0, 18.0, 7.0))
    rt.world(bg, 0.35)
    rt.studio_lights(key=130.0, fill=50.0, rim=130.0)
    sdata = bpy.data.lights.new("Projection_Spot", "SPOT")
    sdata.energy = 280.0
    sdata.color = (1.0, 0.95, 0.88)
    sdata.spot_size = math.radians(80.0)
    sdata.spot_blend = 0.65
    spot = bpy.data.objects.new("Projection_Spot", sdata)
    col.objects.link(spot)
    spot.location = proj.location
    rt.look_at(spot, (0.15, 0.0, 1.15))
    _set_eevee_rt(rt.scene)
    # 8) render camera + animation
    lens = float(camera_lens)
    cam = rt.get_camera()
    cam.data.type = "PERSP"
    cam.data.lens = lens
    target = Vector((0.0, 0.0, 1.35))
    cam_z = 2.9
    arc = math.radians(float(orbit_angle) * float(speed))
    pan = float(pan_distance) * float(speed)
    f0, f1 = int(rt.scene.frame_start), int(rt.scene.frame_end)
    # bounding box corners of the whole set (used for the auto camera distance)
    xs = [v.co.x for m in meshes for v in m.vertices]
    ys = [v.co.y for m in meshes for v in m.vertices]
    zs = [v.co.z for m in meshes for v in m.vertices]
    pts = [(x, y, z) for x in (min(xs), max(xs)) for y in (min(ys), max(ys)) for z in (min(zs), max(zs))]

    def _make_pose(dist):
        b = Vector((0.0, -dist, cam_z))
        push = min(float(push_distance) * float(speed), max(0.0, dist - 5.0))
        to_target = (target - b).normalized()

        def pose(p):
            e = _smooth(p)
            if camera_move == "push_in":
                return b + to_target * (push * e)
            if camera_move == "pan":
                return b + Vector((-pan * 0.5 + pan * e, 0.0, 0.0))
            if camera_move in ("orbit", "orbit_push"):
                a = -arc * 0.5 + arc * e
                pos = Vector((dist * math.sin(a), -dist * math.cos(a), cam_z))
                if camera_move == "orbit_push":
                    pos += (target - pos).normalized() * (push * e)
                return pos
            return b.copy()

        return pose, b

    if camera_distance > 0.0:
        D = float(camera_distance)
    else:
        D = 6.0
        for _ in range(40):
            _p, _b = _make_pose(D)
            if all(_fits(pts, _p(p), target, lens, aspect, 0.93, 0.88) for p in (0.0, 0.25, 0.5, 0.75, 1.0)):
                break
            D *= 1.05
    _pose, base = _make_pose(D)

    if camera_move != "static" and f1 > f0:
        n_keys = 24
        for k in range(n_keys + 1):
            p = k / float(n_keys)
            f = int(round(f0 + (f1 - f0) * p))
            cam.location = _pose(p)
            rt.look_at(cam, target)
            cam.keyframe_insert("location", frame=f)
            cam.keyframe_insert("rotation_euler", frame=f)
        _linearize(cam)
    else:
        cam.location = base
        rt.look_at(cam, target)
    return {
        "collection": "Projection",
        "geometry": geometry,
        "surfaces": len(meshes),
        "projected_image": bool(slot is not None),
        "pattern": pattern if slot is None else "",
        "projector_lens": round(lens_p, 2),
        "camera_move": camera_move,
        "camera_distance": round(D, 3),
        "loop_frames": [f0, f1],
    }
