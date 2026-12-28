"""Primitives workstream: polished 3D primitives, 3D arrays and domino chains.

Ops: primitive, array, domino.  All geometry is built with bmesh (headless-safe),
lit by a scaled 3-point area-light rig on a dark studio floor, and auto-framed
by a 3/4 camera only when the scene has no camera yet.
"""
from __future__ import annotations

import colorsys
import math

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from mgkit import core

GROUND_NAME = "Primitives_Ground"
GROUND_MAT = "Primitives_GroundMat"
PIP_MAT = "Primitives_PipMat"


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _sanitize(text, limit=42):
    return "".join(ch if ch.isalnum() else "_" for ch in str(text))[:limit]


def _tuple_key(rgba):
    return "".join(f"{float(c):.2f}" for c in rgba[:3])


def _body_material(rt, color, metallic, roughness, emission, coat=0.22):
    """Cached Principled material whose name encodes every visual parameter."""
    key = color if isinstance(color, str) else _tuple_key(color)
    name = f"Primitives_Body_{_sanitize(key)}_m{metallic:.2f}_r{roughness:.2f}_e{emission:.2f}_c{coat:.2f}"
    em = color if emission > 0 else None
    mat = rt.material(
        name, color=color, metallic=metallic, roughness=roughness,
        emission=em, emission_strength=emission if emission > 0 else 0.0, coat=coat,
    )
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.use_nodes else None
    if bsdf is not None:
        for sock_name, value in (("Coat Roughness", 0.04), ("Specular IOR Level", 0.55)):
            sock = bsdf.inputs.get(sock_name)
            if sock is not None:
                try:
                    sock.default_value = value
                except Exception:
                    pass
    return mat


def _pip_material(rt):
    mat = rt.material(PIP_MAT, color="#16191f", metallic=0.15, roughness=0.26, coat=0.3)
    return mat


def _jitter_color(rgba, rng, variation):
    if variation <= 0.0:
        return (float(rgba[0]), float(rgba[1]), float(rgba[2]), 1.0)
    h, s, v = colorsys.rgb_to_hsv(float(rgba[0]), float(rgba[1]), float(rgba[2]))
    h = (h + rng.uniform(-0.035, 0.035) * variation) % 1.0
    s = _clamp(s * (1.0 + rng.uniform(-0.25, 0.20) * variation), 0.0, 1.0)
    v = _clamp(v * (1.0 + rng.uniform(-0.24, 0.20) * variation), 0.0, 1.0)
    r, g, b = colorsys.hsv_to_rgb(h, s, v)
    return (r, g, b, 1.0)


# ---------------------------------------------------------------------------
# stage: ground, lights, camera fitting
# ---------------------------------------------------------------------------
def _ensure_ground(rt):
    obj = bpy.data.objects.get(GROUND_NAME)
    if obj is not None:
        return obj
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=160.0)
    me = bpy.data.meshes.new(GROUND_NAME)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(GROUND_NAME, me)
    rt.link(obj, "Primitives_Stage", GROUND_NAME)
    mat = rt.material(GROUND_MAT, color="#141923", metallic=0.30, roughness=0.38, coat=0.0)
    me.materials.append(mat)
    return obj


def _light_rig(rt, center=(0.0, 0.0, 0.0), span=8.0):
    """Add a 3-point area-light rig scaled to the scene span (no-op if lights exist)."""
    if any(o.type == "LIGHT" for o in rt.scene.objects):
        return []
    cx, cy, cz = (float(c) for c in center)
    s = max(float(span), 3.0)
    k = (s / 9.0) ** 2
    col = rt.collection("Primitives_Lights")
    rigs = [
        ("Primitives_Key", "AREA", (cx - 0.50 * s, cy - 0.62 * s, cz + 0.66 * s), 820.0 * k, 0.46 * s, "#fff0dc", 0.85),
        ("Primitives_Fill", "SUN", (cx + 0.72 * s, cy - 0.55 * s, cz + 0.62 * s), 0.42, math.radians(16.0), "#c9dcff", 0.20),
        ("Primitives_Rim", "AREA", (cx + 0.14 * s, cy + 0.68 * s, cz + 0.58 * s), 800.0 * k, 0.40 * s, "#ffffff", 0.6),
    ]
    lights = []
    for name, ltype, loc, power, size, tint, spec in rigs:
        data = bpy.data.lights.new(name, type=ltype)
        data.energy = float(power)
        if ltype == "AREA":
            data.size = float(size)
        else:
            data.angle = float(size)
        data.color = rt.color(tint)[:3]
        if hasattr(data, "specular_factor"):
            try:
                data.specular_factor = float(spec)
            except Exception:
                pass
        obj = bpy.data.objects.new(name, data)
        col.objects.link(obj)
        obj.location = loc
        rt.look_at(obj, (cx, cy, cz))
        lights.append(obj)
    return lights


def _stage(rt, center, span, world_color="#0a0f19", world_strength=0.45):
    rt.world(world_color, world_strength)
    _light_rig(rt, center, span)
    _ensure_ground(rt)
    ee = rt.scene.eevee
    for attr, val in (("use_raytracing", True), ("use_shadows", True)):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except Exception:
                pass


def _world_points(objs):
    bpy.context.view_layer.update()
    pts = []
    for obj in objs:
        mw = obj.matrix_world
        for corner in obj.bound_box:
            pts.append(mw @ Vector(corner))
    return pts


def _bbox(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    lo = Vector((min(xs), min(ys), min(zs)))
    hi = Vector((max(xs), max(ys), max(zs)))
    return lo, hi, (lo + hi) * 0.5, (hi - lo)


def _fit_camera(rt, points, direction=(0.56, -1.0, 0.48), lens=50.0, margin=1.15, target=None):
    """Frame the given world points; never moves an existing camera."""
    if rt.scene.camera is not None:
        return None
    if not points:
        return None
    lo, hi, center, _ = _bbox(points)
    if target is not None:
        center = Vector(target)
    scene = rt.scene
    resx = float(scene.render.resolution_x)
    resy = float(scene.render.resolution_y)
    sensor = 36.0
    if resx >= resy:
        tan_h = (sensor * 0.5) / lens
        tan_v = tan_h * resy / resx
    else:
        tan_v = (sensor * 0.5) / lens
        tan_h = tan_v * resx / resy
    dirv = Vector(direction).normalized()
    forward = -dirv
    right = forward.cross(Vector((0.0, 0.0, 1.0)))
    if right.length < 1e-6:
        right = Vector((1.0, 0.0, 0.0))
    right.normalize()
    up = right.cross(forward).normalized()
    dist = 1.0
    for p in points:
        rel = p - center
        x = rel.dot(right)
        y = rel.dot(up)
        z = rel.dot(forward)
        dist = max(dist, abs(x) / tan_h - z, abs(y) / tan_v - z)
    dist = max(dist * margin, 2.0)
    cam_loc = center + dirv * dist
    rt.set_camera(location=cam_loc, look_at=center, lens=lens)
    return rt.scene.camera


def _stage_from_points(rt, points, direction=(0.56, -1.0, 0.48), lens=50.0, margin=1.15,
                       target=None, pad=0.0):
    """Compute bbox, set up world/lights/ground, fit camera if none exists."""
    if pad > 0.0 and points:
        lo, hi, _, _ = _bbox(points)
        points = list(points) + [lo - Vector((pad, pad, 0.0)), hi + Vector((pad, pad, 0.0))]
    lo, hi, center, ext = _bbox(points) if points else (Vector((0, 0, 0)), Vector((0, 0, 0)), Vector((0, 0, 0)), Vector((0, 0, 0)))
    span = max(ext.x, ext.y, ext.z * 1.5, 4.0)
    _stage(rt, center, span)
    _fit_camera(rt, points, direction=direction, lens=lens, margin=margin, target=target)
    return center, ext


# ---------------------------------------------------------------------------
# geometry builders
# ---------------------------------------------------------------------------
def _add_bevel(obj, width, segments=3):
    if width <= 1e-5:
        return obj
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = float(width)
    mod.segments = int(segments)
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(32.0)
    return obj


def _pip_layout(value):
    table = {
        0: [],
        1: [(0, 0)],
        2: [(-1, -1), (1, 1)],
        3: [(-1, -1), (0, 0), (1, 1)],
        4: [(-1, -1), (-1, 1), (1, -1), (1, 1)],
        5: [(-1, -1), (-1, 1), (0, 0), (1, -1), (1, 1)],
        6: [(-1, -1), (-1, 0), (-1, 1), (1, -1), (1, 0), (1, 1)],
    }
    return table.get(int(value), table[1])


def _make_pips_obj(rt, col, name, size, mat, rng, pivot_front=False, values=None):
    """Pips + divider bar on both faces, in tile-local coordinates (single mesh)."""
    W, T, H = size * 0.5, size * 0.22, size
    dx = -W * 0.5 if pivot_front else 0.0
    pip_r = W * 0.095
    pip_d = T * 0.62
    bm = bmesh.new()
    vals = values if values is not None else (rng.randint(1, 6), rng.randint(1, 6))
    for hi, val in enumerate(vals):
        cz = H * (0.75 if hi == 0 else 0.25)
        for gx, gz in _pip_layout(val):
            px = dx + gx * W * 0.25
            pz = cz + gz * H * 0.12
            for sy in (-1.0, 1.0):
                geom = bmesh.ops.create_cone(
                    bm, cap_ends=True, cap_tris=False, segments=18,
                    radius1=pip_r, radius2=pip_r, depth=pip_d,
                )
                verts = geom["verts"]
                bmesh.ops.rotate(bm, verts=verts, cent=(0.0, 0.0, 0.0),
                                 matrix=Matrix.Rotation(math.radians(90.0), 3, "X"))
                bmesh.ops.translate(bm, verts=verts, vec=(px, sy * T * 0.5, pz))
                for v in verts:
                    for f in v.link_faces:
                        f.smooth = True
    # divider bar across the middle
    for sy in (-1.0, 1.0):
        geom = bmesh.ops.create_cube(bm, size=1.0)
        verts = geom["verts"]
        bmesh.ops.scale(bm, verts=verts, vec=(W * 0.84, pip_d, H * 0.028))
        bmesh.ops.translate(bm, verts=verts, vec=(dx, sy * T * 0.5, H * 0.5))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    rt.link(obj, col.name, name)
    me.materials.append(mat)
    return obj


def _build_item(rt, col, name, kind, size, mat, bevel, rng, pip_mat, pivot_front=False):
    """Build one primitive. Returns dict(obj, half, centered, pips).

    centered=True  -> mesh is centred on its origin (grounded placement lifts by half.z).
    centered=False -> mesh sits on z=0 (domino tile, origin at bottom centre or bottom front edge).
    """
    if kind == "domino":
        W, T, H = size * 0.5, size * 0.22, size
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, verts=bm.verts, vec=(W, T, H))
        xoff = -W * 0.5 if pivot_front else 0.0
        bmesh.ops.translate(bm, verts=bm.verts, vec=(xoff, 0.0, H * 0.5))
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        obj = bpy.data.objects.new(name, me)
        rt.link(obj, col.name, name)
        me.materials.append(mat)
        _add_bevel(obj, min(bevel * size, 0.28 * T), 3)
        pips = _make_pips_obj(rt, col, name + "_Pips", size, pip_mat, rng, pivot_front=pivot_front)
        pips.parent = obj
        pips.matrix_parent_inverse = Matrix.Identity(4)
        pips.location = (0.0, 0.0, 0.0)
        return {"obj": obj, "half": Vector((W * 0.5, T * 0.5, H * 0.5)), "centered": False, "pips": pips}

    bm = bmesh.new()
    segs = 3
    smooth_all = False
    if kind == "box":
        bmesh.ops.create_cube(bm, size=size)
        half = Vector((size, size, size)) * 0.5
    elif kind == "sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=size * 0.5)
        for f in bm.faces:
            f.smooth = True
        half = Vector((size, size, size)) * 0.5
        smooth_all = True
    elif kind == "cylinder":
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=72,
                              radius1=size * 0.5, radius2=size * 0.5, depth=size)
        half = Vector((size, size, size)) * 0.5
    elif kind == "pyramid":
        base, h = size * 1.25, size * 1.1
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=True, segments=4,
                              radius1=base * 0.5 * math.sqrt(2.0), radius2=0.0, depth=h)
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0.0, 0.0, 0.0),
                         matrix=Matrix.Rotation(math.radians(45.0), 3, "Z"))
        half = Vector((base, base, h)) * 0.5
        segs = 2
    elif kind == "wall":
        W, T, H = size * 4.0, size * 0.32, size * 1.4
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, verts=bm.verts, vec=(W, T, H))
        half = Vector((W, T, H)) * 0.5
    else:
        bm.free()
        raise core.ParamError(f"unknown primitive kind {kind!r}")

    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    rt.link(obj, col.name, name)
    me.materials.append(mat)
    if not smooth_all:
        w = min(bevel * size, 0.28 * min(half.x, half.y, half.z) * 2.0 * 0.5)
        _add_bevel(obj, w, segs)
    return {"obj": obj, "half": half, "centered": True, "pips": None}


def _place(item, pos, rot, scale, grounded):
    """Position one built item. pos is the ground contact point (grounded) or centre."""
    obj = item["obj"]
    loc = Vector(pos)
    if grounded:
        if item["centered"]:
            loc.z += item["half"].z * scale
    else:
        if not item["centered"]:
            loc.z += item["half"].z * scale
    obj.location = loc
    obj.rotation_euler = Euler(rot, "XYZ")
    obj.scale = (scale, scale, scale)
    return obj


# ---------------------------------------------------------------------------
# op: primitive
# ---------------------------------------------------------------------------
@core.register(
    "primitive",
    group="primitives",
    summary="Create one or a short row of polished 3D primitives (box/sphere/cylinder/wall/pyramid/domino) on a lit studio stage.",
    params={
        "kind": {"type": "enum", "choices": ["box", "sphere", "cylinder", "wall", "pyramid", "domino"], "default": "box",
                 "desc": "primitive shape"},
        "size": {"type": "float", "default": 1.0, "min": 0.05, "max": 50.0,
                 "desc": "characteristic size in metres (box edge / sphere+cylinder diameter / pyramid+domino height; wall is 4x1.4x0.32 x size)"},
        "color": {"type": "color", "default": "#ff6b4a", "desc": "base colour (hex #rrggbb)"},
        "metallic": {"type": "float", "default": 0.7, "min": 0.0, "max": 1.0, "desc": "metallic 0..1"},
        "roughness": {"type": "float", "default": 0.22, "min": 0.0, "max": 1.0, "desc": "surface roughness 0..1"},
        "emission": {"type": "float", "default": 0.0, "min": 0.0, "max": 50.0,
                     "desc": "emission strength (0 = off; 2-12 gives glow with compositor bloom)"},
        "bevel": {"type": "float", "default": 0.07, "min": 0.0, "max": 0.5,
                  "desc": "bevel width as a fraction of size (0 = hard edges)"},
        "count": {"type": "int", "default": 1, "min": 1, "max": 24, "desc": "how many copies, arranged along a straight line"},
        "spacing": {"type": "float", "default": 0.0, "min": 0.0, "max": 100.0,
                    "desc": "centre-to-centre distance for count>1 (0 = auto 1.45*size)"},
        "rotation": {"type": "vector", "length": 3, "default": [0.0, 0.0, 0.0], "desc": "XYZ euler rotation in degrees"},
        "location": {"type": "vector", "length": 3, "default": [0.0, 0.0, 0.0], "desc": "world offset of the group (ground contact)"},
        "palette": {"type": "list", "default": [], "desc": "optional list of hex colours cycled over copies (overrides color)"},
        "seed": {"type": "int", "default": 0, "desc": "local seed for domino pips / variations"},
    },
    example={"kind": "box", "count": 3, "size": 1.2, "color": "#ff6b4a", "metallic": 0.7, "roughness": 0.22, "bevel": 0.07},
    notes="Sits on a dark studio floor with a scaled 3-point area-light rig. Sets a 3/4 camera only if the scene has none. AE origin: 3D box/sphere/cylinder/wall/domino/pyramid scripts.",
)
def op_primitive(rt, kind="box", size=1.0, color="#ff6b4a", metallic=0.7, roughness=0.22, emission=0.0,
                 bevel=0.07, count=1, spacing=0.0, rotation=(0.0, 0.0, 0.0), location=(0.0, 0.0, 0.0),
                 palette=None, seed=0):
    col_name = "Primitives_Hero"
    col = rt.collection(col_name)
    rng = rt.rng(f"primitive:{kind}:{seed}")
    pip_mat = _pip_material(rt)
    colors = list(palette) if palette else [color]
    spacing_eff = spacing if spacing > 0 else size * 1.45
    rot_base = tuple(math.radians(float(a)) for a in rotation)
    loc = Vector(location)
    objs = []
    for i in range(count):
        c = colors[i % len(colors)]
        mat = _body_material(rt, c, metallic, roughness, emission)
        name = f"Prim_{kind.capitalize()}_{i:02d}"
        item = _build_item(rt, col, name, kind, size, mat, bevel, rng, pip_mat)
        x = (i - (count - 1) * 0.5) * spacing_eff
        _place(item, (loc.x + x, loc.y, loc.z), rot_base, 1.0, grounded=True)
        objs.append(item["obj"])
    pts = _world_points(objs)
    _stage_from_points(rt, pts, direction=(0.62, -1.0, 0.50), lens=50.0, margin=1.36)
    return {"kind": kind, "count": count, "objects": len(objs), "collection": col_name, "size": size}


# ---------------------------------------------------------------------------
# op: array
# ---------------------------------------------------------------------------
def _array_positions(pattern, count, rows, cols, spacing, radius, turns, size, loc):
    """Return list of (Vector pos, yaw_radians, grounded) for the requested pattern."""
    out = []
    if pattern == "line":
        n = count
        for i in range(n):
            x = (i - (n - 1) * 0.5) * spacing
            out.append((loc + Vector((x, 0.0, 0.0)), 0.0, True))
    elif pattern == "grid":
        for r in range(rows):
            for c in range(cols):
                x = (c - (cols - 1) * 0.5) * spacing
                y = (r - (rows - 1) * 0.5) * spacing
                out.append((loc + Vector((x, y, 0.0)), 0.0, True))
    elif pattern == "circle":
        n = count
        for i in range(n):
            ang = 2.0 * math.pi * i / n
            pos = loc + Vector((math.cos(ang) * radius, math.sin(ang) * radius, 0.0))
            out.append((pos, ang, True))
    elif pattern == "helix":
        n = count
        for i in range(n):
            t = i / (n - 1) if n > 1 else 0.0
            ang = 2.0 * math.pi * turns * t
            pos = loc + Vector((math.cos(ang) * radius, math.sin(ang) * radius, size * 0.5 + i * spacing))
            out.append((pos, ang, False))
    elif pattern in ("sphere", "shell"):
        center = loc + Vector((0.0, 0.0, radius + size * 0.5))
        golden = math.pi * (3.0 - math.sqrt(5.0))
        layers = 1 if pattern == "sphere" else max(1, rows)
        idx = 0
        for k in range(layers):
            n_k = count // layers + (1 if k < count % layers else 0)
            if n_k <= 0:
                continue
            r_k = radius if layers == 1 else radius * (1.0 - 0.42 * k / (layers - 1))
            for j in range(n_k):
                z = 1.0 - 2.0 * (j + 0.5) / n_k
                rr = math.sqrt(max(0.0, 1.0 - z * z))
                ang = j * golden + k * 0.7
                pos = center + Vector((rr * math.cos(ang), rr * math.sin(ang), z)) * r_k
                out.append((pos, ang, False))
                idx += 1
    else:
        raise core.ParamError(f"unknown array pattern {pattern!r}")
    return out


@core.register(
    "array",
    group="primitives",
    summary="Arrange primitives in a true-3D array (line/grid/circle/helix/sphere/shell) with variation in size, rotation and colour.",
    params={
        "kind": {"type": "enum", "choices": ["box", "sphere", "cylinder", "wall", "pyramid", "domino"], "default": "box",
                 "desc": "primitive shape to repeat"},
        "pattern": {"type": "enum", "choices": ["line", "grid", "circle", "helix", "sphere", "shell"], "default": "grid",
                    "desc": "layout: line along X, grid on XY, circle on XY, helix along Z, fibonacci sphere, nested shells"},
        "count": {"type": "int", "default": 24, "min": 1, "max": 400,
                  "desc": "item count (line/circle/helix/sphere/shell; grid uses rows*cols)"},
        "rows": {"type": "int", "default": 4, "min": 1, "max": 30, "desc": "grid rows along Y, or shell layer count"},
        "cols": {"type": "int", "default": 6, "min": 1, "max": 40, "desc": "grid columns along X"},
        "spacing": {"type": "float", "default": 1.7, "min": 0.01, "max": 100.0,
                    "desc": "centre-to-centre spacing for line/grid; vertical rise per step for helix"},
        "radius": {"type": "float", "default": 3.0, "min": 0.05, "max": 100.0, "desc": "circle/helix/sphere/shell radius"},
        "turns": {"type": "float", "default": 2.0, "min": 0.1, "max": 20.0, "desc": "helix turns"},
        "size": {"type": "float", "default": 0.8, "min": 0.02, "max": 20.0, "desc": "primitive size in metres"},
        "color": {"type": "color", "default": "#5aa9ff", "desc": "base colour (hex #rrggbb)"},
        "palette": {"type": "list", "default": [], "desc": "optional list of hex colours cycled over items (overrides color)"},
        "metallic": {"type": "float", "default": 0.7, "min": 0.0, "max": 1.0, "desc": "metallic 0..1"},
        "roughness": {"type": "float", "default": 0.22, "min": 0.0, "max": 1.0, "desc": "surface roughness 0..1"},
        "emission": {"type": "float", "default": 0.0, "min": 0.0, "max": 50.0, "desc": "emission strength (0 = off)"},
        "variation": {"type": "float", "default": 0.25, "min": 0.0, "max": 1.0,
                      "desc": "random size/rotation/colour variation 0..1"},
        "bevel": {"type": "float", "default": 0.07, "min": 0.0, "max": 0.5, "desc": "bevel width as fraction of size"},
        "rotation": {"type": "vector", "length": 3, "default": [0.0, 0.0, 0.0], "desc": "base XYZ euler rotation in degrees"},
        "location": {"type": "vector", "length": 3, "default": [0.0, 0.0, 0.0], "desc": "world offset of the array"},
        "seed": {"type": "int", "default": 0, "desc": "local seed for variation"},
    },
    example={"kind": "box", "pattern": "grid", "rows": 4, "cols": 6, "spacing": 1.7, "size": 0.8, "palette": ["#ff6b4a", "#ffc24a", "#4fd8ff"]},
    notes="True-3D layouts with a slightly elevated perspective camera and depth. Sets the camera only when the scene has none. AE origin: 3D advanced array binding / Layers2Grid scripts.",
)
def op_array(rt, kind="box", pattern="grid", count=24, rows=4, cols=6, spacing=1.7, radius=3.0,
             turns=2.0, size=0.8, color="#5aa9ff", palette=None, metallic=0.7, roughness=0.22,
             emission=0.0, variation=0.25, bevel=0.07, rotation=(0.0, 0.0, 0.0),
             location=(0.0, 0.0, 0.0), seed=0):
    col_name = "Primitives_Array"
    col = rt.collection(col_name)
    rng = rt.rng(f"array:{pattern}:{kind}:{seed}")
    pip_mat = _pip_material(rt)
    base_colors = list(palette) if palette else [color]
    base_rgbas = [rt.color(c) for c in base_colors]
    rot_base = [math.radians(float(a)) for a in rotation]
    loc = Vector(location)
    positions = _array_positions(pattern, count, rows, cols, spacing, radius, turns, size, loc)
    objs = []
    for i, (pos, yaw, grounded) in enumerate(positions):
        scale = 1.0 + variation * rng.uniform(-0.35, 0.35)
        jitter = [variation * rng.uniform(-0.5, 0.5), variation * rng.uniform(-0.5, 0.5),
                  variation * rng.uniform(-0.6, 0.6)]
        rot = (rot_base[0] + jitter[0], rot_base[1] + jitter[1], rot_base[2] + yaw + jitter[2])
        rgba = _jitter_color(base_rgbas[i % len(base_rgbas)], rng, variation)
        mat = _body_material(rt, rgba, metallic, roughness, emission)
        name = f"Arr_{kind.capitalize()}_{i:03d}"
        item = _build_item(rt, col, name, kind, size, mat, bevel, rng, pip_mat)
        _place(item, pos, rot, scale, grounded)
        objs.append(item["obj"])
    pts = _world_points(objs)
    direction = {"grid": (0.30, -1.0, 0.60), "sphere": (0.50, -1.0, 0.40),
                 "shell": (0.50, -1.0, 0.40), "helix": (0.58, -1.0, 0.44)}.get(pattern, (0.56, -1.0, 0.48))
    _stage_from_points(rt, pts, direction=direction, lens=50.0, margin=1.14)
    return {"pattern": pattern, "kind": kind, "count": len(objs), "collection": col_name}


# ---------------------------------------------------------------------------
# op: domino
# ---------------------------------------------------------------------------
_FALL_STEPS = (0.0, 0.2, 0.4, 0.6, 0.78, 0.9, 1.0)
_SETTLE_STEPS = (0.0, 0.25, 0.5, 0.75, 1.0)


def _insert_angle_keys(obj, frame0, frame1, start_angle, end_angle, steps, power):
    """Keyframe a rotation sweep (sampled easing, works without the fcurve API)."""
    for t in steps:
        ang = start_angle + (end_angle - start_angle) * (t ** power)
        frame = frame0 + (frame1 - frame0) * t
        obj.rotation_euler = (0.0, ang, 0.0)
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)


@core.register(
    "domino",
    group="primitives",
    summary="Build a domino chain that topples in a staggered wave (pivot on the bottom front edge, keyframed fall).",
    params={
        "count": {"type": "int", "default": 18, "min": 2, "max": 60, "desc": "number of domino tiles"},
        "spacing": {"type": "float", "default": 0.0, "min": 0.0, "max": 10.0,
                    "desc": "centre-to-centre gap in metres (0 = auto 0.76*size; clamped to >= 0.52*size)"},
        "size": {"type": "float", "default": 0.8, "min": 0.1, "max": 10.0,
                 "desc": "tile height in metres (width = 0.5*size, thickness = 0.22*size)"},
        "color": {"type": "color", "default": "#f3eee4", "desc": "tile body colour (hex #rrggbb)"},
        "metallic": {"type": "float", "default": 0.15, "min": 0.0, "max": 1.0, "desc": "tile metallic 0..1"},
        "roughness": {"type": "float", "default": 0.30, "min": 0.0, "max": 1.0, "desc": "tile roughness 0..1"},
        "delay": {"type": "float", "default": 0.08, "min": 0.0, "max": 2.0,
                  "desc": "seconds between consecutive tile starts"},
        "fall_angle": {"type": "float", "default": 82.0, "min": 5.0, "max": 90.0,
                       "desc": "final fall angle in degrees (last tile; earlier tiles lean on the next tile)"},
        "duration": {"type": "float", "default": 0.42, "min": 0.05, "max": 10.0,
                     "desc": "seconds for one tile to fall"},
        "start": {"type": "float", "default": 0.0, "min": 0.0, "max": 60.0,
                  "desc": "seconds to wait after frame 1 before the first tile starts"},
        "location": {"type": "vector", "length": 3, "default": [0.0, 0.0, 0.0], "desc": "world offset of the chain"},
        "seed": {"type": "int", "default": 0, "desc": "local seed for pip values"},
    },
    example={"count": 18, "size": 0.8, "delay": 0.08, "fall_angle": 82.0, "duration": 0.42},
    notes="Kinematic (no physics): tiles pivot on the bottom front edge, lean on the next tile (capped so they do not intersect), then collapse into a shingled stack as the next tile falls; the last tile falls to fall_angle. Extends scene frame_end if needed. Sets the camera only when the scene has none. Preview around frame 30-60. AE origin: 3D domino chain scripts.",
)
def op_domino(rt, count=18, spacing=0.0, size=0.8, color="#f3eee4", metallic=0.15, roughness=0.30,
              delay=0.08, fall_angle=82.0, duration=0.42, start=0.0, location=(0.0, 0.0, 0.0), seed=0):
    col_name = "Primitives_Domino"
    col = rt.collection(col_name)
    rng = rt.rng(f"domino:{seed}")
    scene = rt.scene
    fps = float(scene.render.fps)
    W, T, H = size * 0.5, size * 0.22, size
    spacing_eff = spacing if spacing > 0 else size * 0.76
    spacing_eff = max(spacing_eff, W * 1.04)
    lean_limit = math.asin(_clamp((spacing_eff - W * 0.5) / H, 0.0, 1.0))
    fall_rad = math.radians(fall_angle)
    lean_rad = min(fall_rad, lean_limit)
    loc = Vector(location)
    mat = _body_material(rt, color, metallic, roughness, 0.0, coat=0.35)
    pip_mat = _pip_material(rt)
    objs = []
    tiles = []
    for i in range(count):
        name = f"Domino_{i:02d}"
        item = _build_item(rt, col, name, "domino", size, mat, 0.07, rng, pip_mat, pivot_front=True)
        x = (i - (count - 1) * 0.5) * spacing_eff
        obj = item["obj"]
        obj.location = (loc.x + x + W * 0.5, loc.y, loc.z)
        obj.rotation_euler = (0.0, 0.0, 0.0)
        objs.append(obj)
        tiles.append(obj)
    # final shingled angles: tile i rests on the top face of the already-fallen tile i+1
    final_angles = [lean_rad] * count
    final_angles[-1] = fall_rad
    for i in range(count - 2, -1, -1):
        nxt = final_angles[i + 1]
        s = (W - spacing_eff * math.cos(nxt)) / H
        phi = lean_rad
        if abs(s) <= 1.0 and nxt >= lean_rad:
            cand = nxt - math.asin(s)
            u = (-spacing_eff + H * math.sin(cand)) * math.sin(nxt) + H * math.cos(cand) * math.cos(nxt)
            if cand >= lean_rad and 0.0 <= u <= H:
                phi = cand
        final_angles[i] = phi
    # animation: phase 1 = fall onto the next upright tile, phase 2 = collapse into the stack
    last_frame = 1.0
    for i, obj in enumerate(tiles):
        t0 = start + i * delay
        f0 = 1.0 + t0 * fps
        f1 = 1.0 + (t0 + duration) * fps
        first_ang = fall_rad if i == count - 1 else lean_rad
        _insert_angle_keys(obj, f0, f1, 0.0, first_ang, _FALL_STEPS, 2.2)
        last_frame = max(last_frame, f1)
        if i < count - 1 and final_angles[i] > first_ang + 1e-4:
            c0 = f1 + 0.5 * delay * fps
            c1 = c0 + 0.45 * duration * fps
            _insert_angle_keys(obj, c0, c1, first_ang, final_angles[i], _SETTLE_STEPS, 1.7)
            last_frame = max(last_frame, c1)
    try:
        scene.frame_end = max(int(scene.frame_end), int(math.ceil(last_frame)))
    except Exception:
        pass
    # framing: include the space the tiles sweep through while falling
    x_left = -(count - 1) * 0.5 * spacing_eff - W * 0.5
    x_right = (count - 1) * 0.5 * spacing_eff + W * 0.5 + H * math.sin(fall_rad)
    z_top = H
    pts = []
    for x in (x_left, x_right):
        for y in (-T * 0.5, T * 0.5):
            for z in (0.0, z_top):
                pts.append(Vector((loc.x + x, loc.y + y, loc.z + z)))
    _stage_from_points(rt, pts, direction=(0.34, -1.0, 0.38), lens=50.0, margin=1.02)
    return {"count": count, "collection": col_name, "spacing": round(spacing_eff, 4),
            "lean_angle": round(math.degrees(lean_rad), 2), "fall_angle": fall_angle,
            "settle_angle": round(math.degrees(final_angles[0]), 2),
            "duration_frames": round((start + (count - 1) * delay + duration) * fps, 1),
            "last_frame": int(math.ceil(last_frame))}

