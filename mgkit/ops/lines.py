"""lines — flowing neon lines, path-growth and light trails (Geometry Nodes + curves).

Ops:
  super_lines  many flowing neon streamlines displaced by 4D noise, gradient colour, varying width
  line_growth  multi-path reveal animation (spiral / arc / wave / circle / zigzag) via Trim Curve + Scene Time
  light_trails comet-style tapered glowing trails that loop across the frame

AE equivalents: Super Lines, foxReveal / path-grow scripts, Speed Lines / Trails, Super Liquids' flow lines.
All animation is driven by Geometry Nodes Scene Time (no per-frame keyframes / bakes).
"""
from __future__ import annotations

import colorsys
import math

import bpy

from mgkit import core

TAU = math.tau
PI = math.pi


# ---------------------------------------------------------------------------
# small helpers: colours, node groups, materials, objects
# ---------------------------------------------------------------------------
def _mix_rgb(a, b, t):
    return tuple(a[i] * (1.0 - t) + b[i] * t for i in range(3)) + (1.0,)


def _scale_rgb(a, k):
    return (a[0] * k, a[1] * k, a[2] * k, 1.0)


def _lin_to_srgb(c):
    c = max(0.0, min(1.0, c))
    return c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _srgb_to_lin(c):
    c = max(0.0, min(1.0, c))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _hsv_mix(a, b, t):
    """Interpolate two linear RGBA colours through HSV (shortest hue path) to stay saturated."""
    ha, sa, va = colorsys.rgb_to_hsv(_lin_to_srgb(a[0]), _lin_to_srgb(a[1]), _lin_to_srgb(a[2]))
    hb, sb, vb = colorsys.rgb_to_hsv(_lin_to_srgb(b[0]), _lin_to_srgb(b[1]), _lin_to_srgb(b[2]))
    dh = ((hb - ha + 0.5) % 1.0) - 0.5
    h = (ha + dh * t) % 1.0
    s = sa + (sb - sa) * t
    v = va + (vb - va) * t
    r, g, bl = colorsys.hsv_to_rgb(h, s, v)
    return (_srgb_to_lin(r), _srgb_to_lin(g), _srgb_to_lin(bl), 1.0)


def _remove_mat(name):
    mat = bpy.data.materials.get(name)
    if mat is not None:
        bpy.data.materials.remove(mat)


def _remove_group(name):
    ng = bpy.data.node_groups.get(name)
    if ng is not None:
        bpy.data.node_groups.remove(ng)


def _hex_key(col):
    return "".join(f"{int(round(max(0.0, min(1.0, c)) * 255)):02x}" for c in col[:3])


def _group_ids(ng):
    return {it.name: it.identifier for it in ng.interface.items_tree
            if it.item_type == "SOCKET" and it.in_out == "INPUT"}


def _remove_object(name):
    old = bpy.data.objects.get(name)
    if old is not None:
        data = old.data
        bpy.data.objects.remove(old, do_unlink=True)
        if isinstance(data, bpy.types.Curve) and data.users == 0:
            bpy.data.curves.remove(data)


class _G:
    """Tiny geometry-node graph builder."""

    def __init__(self, ng):
        self.ng = ng
        self.nodes = ng.nodes
        self.links = ng.links

    def add(self, bl_idname, **props):
        n = self.nodes.new(bl_idname)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def feed(self, value, socket):
        if isinstance(value, (int, float)):
            socket.default_value = float(value)
        elif isinstance(value, (tuple, list)):
            socket.default_value = value
        else:
            self.links.new(value, socket)

    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.nodes.new("ShaderNodeMath")
        n.operation = op
        n.use_clamp = bool(clamp)
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            self.feed(v, n.inputs[i])
        return n.outputs[0]

    def vmath(self, op, a, b=None, scale=None):
        n = self.nodes.new("ShaderNodeVectorMath")
        n.operation = op
        self.feed(a, n.inputs[0])
        if b is not None:
            self.feed(b, n.inputs[1])
        if scale is not None:
            self.feed(scale, n.inputs["Scale"])
        return n.outputs[0]

    def map_range(self, value, from_min, from_max, to_min, to_max, smooth=True, clamp=True):
        n = self.nodes.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP" if smooth else "LINEAR"
        n.clamp = bool(clamp)
        self.feed(value, n.inputs["Value"])
        self.feed(from_min, n.inputs["From Min"])
        self.feed(from_max, n.inputs["From Max"])
        self.feed(to_min, n.inputs["To Min"])
        self.feed(to_max, n.inputs["To Max"])
        return n.outputs["Result"]

    def noise4d(self, vector, w, scale, detail=1.6, roughness=0.55, distortion=0.3):
        n = self.nodes.new("ShaderNodeTexNoise")
        n.noise_dimensions = "4D"
        self.feed(vector, n.inputs["Vector"])
        self.feed(w, n.inputs["W"])
        self.feed(scale, n.inputs["Scale"])
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = roughness
        n.inputs["Distortion"].default_value = distortion
        return n


def _iface(ng, inputs):
    """Add Geometry in/out + named inputs; return {name: identifier} for inputs."""
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    ids = {}
    for name, stype, default in inputs:
        sock = ng.interface.new_socket(name, in_out="INPUT", socket_type=stype)
        if default is not None:
            sock.default_value = default
        ids[name] = sock.identifier
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    return ids


def _apply_inputs(mod, ids, values):
    props = mod.properties.inputs
    for key, value in values.items():
        getattr(props, ids[key]).value = value


def _tube_tail(g, curve_socket, scale_socket, material_socket, grad_socket, extra_store=None):
    """Shared tail of the graphs: store attributes -> Curve to Mesh -> material -> smooth."""
    geo = curve_socket
    if grad_socket is not None:
        st = g.add("GeometryNodeStoreNamedAttribute", data_type="FLOAT", domain="POINT")
        st.inputs["Name"].default_value = "grad"
        g.links.new(geo, st.inputs["Geometry"])
        g.links.new(grad_socket, st.inputs["Value"])
        geo = st.outputs[0]
    for attr_name, attr_socket in (extra_store or []):
        st = g.add("GeometryNodeStoreNamedAttribute", data_type="FLOAT", domain="POINT")
        st.inputs["Name"].default_value = attr_name
        g.links.new(geo, st.inputs["Geometry"])
        g.links.new(attr_socket, st.inputs["Value"])
        geo = st.outputs[0]
    circle = g.add("GeometryNodeCurvePrimitiveCircle")
    circle.inputs["Resolution"].default_value = 8
    circle.inputs["Radius"].default_value = 1.0
    c2m = g.add("GeometryNodeCurveToMesh")
    c2m.inputs["Fill Caps"].default_value = True
    g.links.new(geo, c2m.inputs["Curve"])
    g.links.new(circle.outputs[0], c2m.inputs["Profile Curve"])
    g.links.new(scale_socket, c2m.inputs["Scale"])
    setmat = g.add("GeometryNodeSetMaterial")
    g.links.new(c2m.outputs[0], setmat.inputs["Geometry"])
    g.links.new(material_socket, setmat.inputs["Material"])
    smooth = g.add("GeometryNodeSetShadeSmooth")
    smooth.inputs["Shade Smooth"].default_value = True
    g.links.new(setmat.outputs[0], smooth.inputs["Geometry"])
    return smooth.outputs[0]


def _curve_object(rt, name, collection, points):
    _remove_object(name)
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.resolution_u = 12
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for p, co in zip(sp.points, points):
        p.co = (float(co[0]), float(co[1]), float(co[2]), 1.0)
        p.radius = 1.0
    obj = bpy.data.objects.new(name, cu)
    rt.collection(collection).objects.link(obj)
    return obj


def _add_gn(obj, ng, ids, values, mod_name="Lines_GN"):
    mod = obj.modifiers.new(mod_name, "NODES")
    mod.node_group = ng
    _apply_inputs(mod, ids, values)
    return mod


def _setup_stage(rt):
    rt.world("#04050c", 0.35)
    if rt.scene.camera is None:
        rt.set_camera(location=(0.0, -11.0, 0.0), look_at=(0.0, 0.0, 0.0), lens=50.0)


# ---------------------------------------------------------------------------
# shader material builders
# ---------------------------------------------------------------------------
def _ramp(nt, stops, interpolation="LINEAR"):
    n = nt.nodes.new("ShaderNodeValToRGB")
    cr = n.color_ramp
    cr.interpolation = interpolation
    els = cr.elements
    while len(els) > 2:
        els.remove(els[-1])
    els[0].position = stops[0][0]
    els[0].color = stops[0][1]
    els[1].position = stops[-1][0]
    els[1].color = stops[-1][1]
    for pos, col in stops[1:-1]:
        e = els.new(pos)
        e.color = col
    return n


def _attr(nt, name):
    n = nt.nodes.new("ShaderNodeAttribute")
    n.attribute_type = "GEOMETRY"
    n.attribute_name = name
    return n


def _new_material(name, blended):
    _remove_mat(name)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED" if blended else "DITHERED"
    if hasattr(mat, "use_transparent_shadow"):
        mat.use_transparent_shadow = False
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = False
    mat.diffuse_color = (0.3, 0.7, 1.0, 1.0)
    return mat, nt, out


def _flow_material(name, c1, c2, glow):
    """super_lines: colour cycles c2 -> c1 -> c2 along 'grad', alpha/brightness fade via 'fade'."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    mat, nt, out = _new_material(name, blended=True)
    ag = _attr(nt, "grad")
    af = _attr(nt, "fade")
    # cycle colour2 -> colour1 -> colour2 along the line through HSV (keeps mid-blends saturated)
    steps = 14
    stops = []
    for k in range(steps + 1):
        f = k / steps
        stops.append((f, _hsv_mix(c2, c1, 1.0 - abs(2.0 * f - 1.0))))
    ramp = _ramp(nt, stops, "LINEAR")
    ramp.location = (-80, 120)
    nt.links.new(ag.outputs["Factor"], ramp.inputs[0])
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (180, 160)
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    strength = nt.nodes.new("ShaderNodeMath")
    strength.operation = "MULTIPLY"
    strength.location = (-80, -140)
    nt.links.new(af.outputs["Factor"], strength.inputs[0])
    strength.inputs[1].default_value = float(glow)
    nt.links.new(strength.outputs[0], em.inputs["Strength"])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.location = (180, -80)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (360, 40)
    clamp = nt.nodes.new("ShaderNodeClamp")
    clamp.location = (-80, -320)
    nt.links.new(af.outputs["Factor"], clamp.inputs["Value"])
    nt.links.new(clamp.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def _growth_material(name, base, glow):
    """line_growth: base colour with a white-hot growing tip (opaque emission)."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    mat, nt, out = _new_material(name, blended=False)
    ag = _attr(nt, "grad")
    white = (1.0, 1.0, 1.0, 1.0)
    ramp = _ramp(nt, [(0.0, base), (0.74, base), (0.94, _mix_rgb(base, white, 0.38)),
                      (1.0, _mix_rgb(base, white, 0.8))], "EASE")
    ramp.location = (-80, 120)
    nt.links.new(ag.outputs["Factor"], ramp.inputs[0])
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (220, 100)
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.interpolation_type = "SMOOTHSTEP"
    mr.clamp = True
    mr.location = (-80, -160)
    mr.inputs["From Min"].default_value = 0.35
    mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = float(glow) * 0.5
    mr.inputs["To Max"].default_value = float(glow) * 1.75
    nt.links.new(ag.outputs["Factor"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], em.inputs["Strength"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return mat


def _trail_material(name, color, head, glow):
    """light_trails: transparent tail -> saturated body -> white-hot head, alpha & strength ramps."""
    existing = bpy.data.materials.get(name)
    if existing is not None:
        return existing
    mat, nt, out = _new_material(name, blended=True)
    ag = _attr(nt, "grad")
    ramp = _ramp(nt, [(0.0, _scale_rgb(color, 0.35)), (0.35, color), (0.80, _mix_rgb(color, head, 0.5)),
                      (1.0, head)], "EASE")
    ramp.location = (-80, 180)
    nt.links.new(ag.outputs["Factor"], ramp.inputs[0])
    em = nt.nodes.new("ShaderNodeEmission")
    em.location = (220, 180)
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    # strength = smoothstep(0.02..0.72) * headboost(0.72..1.0 -> 1..2.1) * glow
    s_base = nt.nodes.new("ShaderNodeMapRange")
    s_base.interpolation_type = "SMOOTHSTEP"
    s_base.clamp = True
    s_base.location = (-80, -120)
    s_base.inputs["From Min"].default_value = 0.02
    s_base.inputs["From Max"].default_value = 0.72
    s_base.inputs["To Min"].default_value = 0.0
    s_base.inputs["To Max"].default_value = 1.0
    nt.links.new(ag.outputs["Factor"], s_base.inputs["Value"])
    s_boost = nt.nodes.new("ShaderNodeMapRange")
    s_boost.interpolation_type = "SMOOTHSTEP"
    s_boost.clamp = True
    s_boost.location = (-80, -420)
    s_boost.inputs["From Min"].default_value = 0.72
    s_boost.inputs["From Max"].default_value = 1.0
    s_boost.inputs["To Min"].default_value = 1.0
    s_boost.inputs["To Max"].default_value = 1.85
    nt.links.new(ag.outputs["Factor"], s_boost.inputs["Value"])
    m1 = nt.nodes.new("ShaderNodeMath")
    m1.operation = "MULTIPLY"
    m1.location = (120, -260)
    nt.links.new(s_base.outputs["Result"], m1.inputs[0])
    nt.links.new(s_boost.outputs["Result"], m1.inputs[1])
    m2 = nt.nodes.new("ShaderNodeMath")
    m2.operation = "MULTIPLY"
    m2.location = (300, -260)
    nt.links.new(m1.outputs[0], m2.inputs[0])
    m2.inputs[1].default_value = float(glow)
    nt.links.new(m2.outputs[0], em.inputs["Strength"])
    # alpha ramp
    ar = _ramp(nt, [(0.0, (0.0, 0.0, 0.0, 1.0)), (0.16, (0.16, 0.16, 0.16, 1.0)),
                    (0.52, (0.70, 0.70, 0.70, 1.0)), (0.86, (1.0, 1.0, 1.0, 1.0)),
                    (1.0, (1.0, 1.0, 1.0, 1.0))], "EASE")
    ar.location = (-80, -720)
    nt.links.new(ag.outputs["Factor"], ar.inputs[0])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.location = (220, -40)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (380, 60)
    nt.links.new(ar.outputs["Color"], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# super_lines
# ---------------------------------------------------------------------------
def _super_lines_group():
    name = "Lines_SuperFlow_GN"
    existing = bpy.data.node_groups.get(name)
    if existing is not None:
        return existing, _group_ids(existing)
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ids = _iface(ng, [
        ("Material", "NodeSocketMaterial", None),
        ("Radius", "NodeSocketFloat", 0.03),
        ("WOffset", "NodeSocketFloat", 0.0),
        ("GradOffset", "NodeSocketFloat", 0.0),
        ("Gain", "NodeSocketFloat", 1.0),
        ("Turb", "NodeSocketFloat", 0.4),
        ("NoiseScale", "NodeSocketFloat", 0.36),
        ("FlowSpeed", "NodeSocketFloat", 0.32),
        ("ResampleCount", "NodeSocketInt", 110),
    ])
    g = _G(ng)
    gin = g.add("NodeGroupInput")
    gout = g.add("NodeGroupOutput")

    res = g.add("GeometryNodeResampleCurve")
    res.inputs["Mode"].default_value = "Count"
    g.links.new(gin.outputs["Geometry"], res.inputs["Curve"])
    g.links.new(gin.outputs["ResampleCount"], res.inputs["Count"])

    secs = g.add("GeometryNodeInputSceneTime").outputs["Seconds"]
    pos_in = g.add("GeometryNodeInputPosition").outputs["Position"]

    # 4D noise flow field: W advances with Scene Time
    w = g.math("ADD", g.math("MULTIPLY", secs, gin.outputs["FlowSpeed"]), gin.outputs["WOffset"])
    noise = g.noise4d(pos_in, w, gin.outputs["NoiseScale"], detail=1.8, roughness=0.55, distortion=0.35)
    centred = g.vmath("SUBTRACT", noise.outputs["Color"], (0.5, 0.5, 0.5))
    offset = g.vmath("SCALE", centred, scale=g.math("MULTIPLY", gin.outputs["Turb"], 2.2))

    setpos = g.add("GeometryNodeSetPosition")
    g.links.new(res.outputs[0], setpos.inputs["Geometry"])
    g.links.new(offset, setpos.inputs["Offset"])

    sp = g.add("GeometryNodeSplineParameter")
    factor = sp.outputs["Factor"]

    # width: end taper * noise-driven thickness variation
    edge = g.math("POWER", g.math("MAXIMUM", g.math("SINE", g.math("MULTIPLY", factor, PI)), 0.0), 0.55)
    thick_mod = g.math("ADD", 0.45, g.math("MULTIPLY", noise.outputs["Factor"], 0.75))
    end_mod = g.math("ADD", 0.35, g.math("MULTIPLY", edge, 0.65))
    scale = g.math("MULTIPLY", g.math("MULTIPLY", gin.outputs["Radius"], thick_mod), end_mod)

    grad = g.math("FRACT", g.math("ADD", factor, gin.outputs["GradOffset"]))
    fade = g.math("MINIMUM", g.math("MULTIPLY", edge, g.math("MULTIPLY", gin.outputs["Gain"], 1.35)), 1.0)

    geo = _tube_tail(g, setpos.outputs[0], scale, gin.outputs["Material"], grad,
                     extra_store=[("fade", fade)])
    g.links.new(geo, gout.inputs["Geometry"])
    return ng, ids


@core.register(
    "super_lines",
    group="lines",
    summary="Many flowing neon streamlines: 4D-noise displaced curves with gradient colour, tapered width and glow.",
    params={
        "count": {"type": "int", "default": 26, "min": 1, "max": 120, "desc": "number of flowing lines"},
        "length": {"type": "float", "default": 6.6, "min": 0.5, "max": 20.0, "desc": "base line length in metres (jittered per line)"},
        "thickness": {"type": "float", "default": 0.03, "min": 0.004, "max": 0.3, "desc": "base tube radius in metres"},
        "color1": {"type": "color", "default": "#00e5ff", "desc": "primary (mid-line) neon colour"},
        "color2": {"type": "color", "default": "#ff1f8f", "desc": "secondary (line ends / cycling) neon colour"},
        "speed": {"type": "float", "default": 1.0, "min": 0.0, "max": 10.0, "desc": "flow speed of the 4D noise field"},
        "turbulence": {"type": "float", "default": 0.42, "min": 0.0, "max": 4.0, "desc": "noise displacement amplitude in metres"},
        "noise_scale": {"type": "float", "default": 0.36, "min": 0.05, "max": 3.0, "desc": "spatial frequency of the flow noise (smaller = longer waves)"},
        "glow": {"type": "float", "default": 3.6, "min": 0.0, "max": 50.0, "desc": "emission strength (bloom picks this up)"},
        "seed": {"type": "int", "default": 0, "desc": "layout / phase seed"},
    },
    example={"count": 26, "length": 6.6, "thickness": 0.03, "color1": "#00e5ff", "color2": "#ff1f8f",
             "speed": 1.0, "turbulence": 0.42, "seed": 0},
    notes="Curves are resampled in Geometry Nodes, displaced by a 4D Noise Texture whose W is driven by Scene Time, "
          "then swept with Curve to Mesh (per-point Scale gives the width taper/variation). Colour cycles colour2 -> colour1 -> colour2 "
          "via the 'grad' attribute, alpha fades at both ends. Loops seamlessly in time (noise W keeps advancing). "
          "AE origin: Super Lines / Trapcode 3D Stroke flowing neon ribbons.",
)
def op_super_lines(rt, count=26, length=6.6, thickness=0.03, color1="#00e5ff", color2="#ff1f8f",
                   speed=1.0, turbulence=0.42, noise_scale=0.36, glow=3.6, seed=0):
    rng = rt.rng(f"super_lines:{seed}")
    _setup_stage(rt)
    c1 = rt.color(color1)
    c2 = rt.color(color2)
    mat = _flow_material(f"Lines_SuperFlow_Mat_{_hex_key(c1)}_{_hex_key(c2)}_{glow:g}", c1, c2, glow)
    ng, ids = _super_lines_group()
    col = "SuperLines"
    base_index = len(rt.collection(col).objects)
    n = 0
    for i in range(count):
        lane = ((i + 0.5) / count) * 2.0 - 1.0
        z0 = max(-2.02, min(2.02, lane * 1.92 + rng.uniform(-0.10, 0.10)))
        ln = length * rng.uniform(0.55, 1.05)
        xc = rng.uniform(-1.0, 1.0)
        amp = rng.uniform(0.08, 0.40)
        freq = rng.uniform(0.35, 1.05)
        phase = rng.uniform(0.0, TAU)
        y0 = rng.uniform(-1.4, 1.4)
        ydrift = rng.uniform(-0.35, 0.35)
        pts = []
        m = 40
        for k in range(m):
            f = k / (m - 1)
            x = xc + (f - 0.5) * ln
            z = z0 + amp * math.sin(TAU * freq * f + phase)
            y = y0 + ydrift * math.sin(PI * f + phase * 0.5)
            pts.append((x, y, z))
        depth = 1.0 - 0.42 * (y0 + 1.4) / 2.8  # nearer lines (smaller y) are brighter
        gain = rng.uniform(0.6, 1.05) * depth
        radius = thickness * rng.uniform(0.75, 1.35)
        obj = _curve_object(rt, f"SuperLines_{base_index + i:02d}", col, pts)
        _add_gn(obj, ng, ids, {
            "Material": mat,
            "Radius": radius,
            "WOffset": rng.uniform(0.0, 80.0),
            "GradOffset": rng.uniform(0.0, 1.0),
            "Gain": gain,
            "Turb": turbulence * rng.uniform(0.7, 1.25),
            "NoiseScale": noise_scale,
            "FlowSpeed": 0.32 * speed,
            "ResampleCount": 110,
        }, mod_name="SuperLines_GN")
        n += 1
    return {"objects": n, "collection": col, "op": "super_lines", "count": count,
            "animated": "Scene Time -> 4D noise W (continuous flow, no bake)"}


# ---------------------------------------------------------------------------
# line_growth
# ---------------------------------------------------------------------------
def _growth_group():
    name = "Lines_Growth_GN"
    existing = bpy.data.node_groups.get(name)
    if existing is not None:
        return existing, _group_ids(existing)
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ids = _iface(ng, [
        ("Material", "NodeSocketMaterial", None),
        ("Radius", "NodeSocketFloat", 0.035),
        ("Delay", "NodeSocketFloat", 0.0),
        ("Duration", "NodeSocketFloat", 2.6),
        ("Loop", "NodeSocketBool", False),
        ("Turb", "NodeSocketFloat", 0.04),
        ("WOffset", "NodeSocketFloat", 0.0),
        ("ResampleCount", "NodeSocketInt", 160),
    ])
    g = _G(ng)
    gin = g.add("NodeGroupInput")
    gout = g.add("NodeGroupOutput")

    res = g.add("GeometryNodeResampleCurve")
    res.inputs["Mode"].default_value = "Count"
    g.links.new(gin.outputs["Geometry"], res.inputs["Curve"])
    g.links.new(gin.outputs["ResampleCount"], res.inputs["Count"])

    secs = g.add("GeometryNodeInputSceneTime").outputs["Seconds"]
    prog = g.math("DIVIDE", g.math("SUBTRACT", secs, gin.outputs["Delay"]), gin.outputs["Duration"])
    prog = g.math("MAXIMUM", prog, 0.0)
    end_clamped = g.math("MINIMUM", prog, 1.0)
    end_loop = g.math("FRACT", prog)
    end = g.add("GeometryNodeSwitch", input_type="FLOAT")
    g.links.new(gin.outputs["Loop"], end.inputs["Switch"])
    g.links.new(end_clamped, end.inputs["False"])
    g.links.new(end_loop, end.inputs["True"])

    trim = g.add("GeometryNodeTrimCurve", mode="FACTOR")
    g.links.new(res.outputs[0], trim.inputs["Curve"])
    trim.inputs["Start"].default_value = 0.0
    g.links.new(end.outputs[0], trim.inputs["End"])

    # gentle wobble so the grown line feels alive (amplitude is small by default)
    pos_in = g.add("GeometryNodeInputPosition").outputs["Position"]
    w = g.math("ADD", g.math("MULTIPLY", secs, 0.18), gin.outputs["WOffset"])
    noise = g.noise4d(pos_in, w, 0.9, detail=1.2, roughness=0.5, distortion=0.2)
    centred = g.vmath("SUBTRACT", noise.outputs["Color"], (0.5, 0.5, 0.5))
    offset = g.vmath("SCALE", centred, scale=g.math("MULTIPLY", gin.outputs["Turb"], 2.0))
    setpos = g.add("GeometryNodeSetPosition")
    g.links.new(trim.outputs[0], setpos.inputs["Geometry"])
    g.links.new(offset, setpos.inputs["Offset"])

    sp = g.add("GeometryNodeSplineParameter")
    factor = sp.outputs["Factor"]  # 0 at path start, 1 at the growing tip (relative to trimmed curve)

    scale = g.math("MULTIPLY", gin.outputs["Radius"], g.math("ADD", 0.45, g.math("MULTIPLY", factor, 0.55)))
    geo = _tube_tail(g, setpos.outputs[0], scale, gin.outputs["Material"], factor)
    g.links.new(geo, gout.inputs["Geometry"])
    return ng, ids


def _growth_paths(shape, count, rng):
    """Return a list of point lists (world coords) for the requested shape, framed for the front camera."""
    paths = []
    if shape == "spiral":
        for i in range(count):
            frac = 0.5 if count == 1 else i / (count - 1)
            cx = (-2.72 + 5.44 * frac + rng.uniform(-0.08, 0.08)) if count > 1 else 0.0
            row = (1 if i % 2 else -1) if count > 1 else 0
            cz = row * 0.84 + rng.uniform(-0.08, 0.08) if count > 1 else 0.0
            rmax = rng.uniform(0.74, 0.98) if count > 2 else rng.uniform(1.35, 1.65)
            turns = rng.uniform(1.7, 2.5)
            theta0 = rng.uniform(0.0, TAU)
            tilt = rng.uniform(-0.55, 0.55)
            y0 = rng.uniform(-0.9, 0.9)
            n = 120
            pts = []
            for k in range(n):
                f = k / (n - 1)
                th = theta0 + f * turns * TAU
                r = rmax * (0.05 + 0.95 * f ** 0.92)
                px = r * math.cos(th)
                pz = r * math.sin(th)
                pts.append((cx + px, y0 + pz * math.sin(tilt), cz + pz * math.cos(tilt)))
            paths.append(pts)
    elif shape == "arc":
        for i in range(count):
            frac = 0.5 if count == 1 else i / (count - 1)
            off = -2.3 + 4.6 * frac + rng.uniform(-0.12, 0.12)
            rad = rng.uniform(2.2, 3.6)
            a0 = math.radians(rng.uniform(32.0, 68.0))
            sweep = math.radians(rng.uniform(55.0, 100.0))
            mid = a0 + sweep * 0.5
            cx = off - rad * math.cos(mid)
            cz = -1.95 + rng.uniform(-0.1, 0.1)
            y0 = rng.uniform(-1.0, 1.0)
            tilt = rng.uniform(-0.3, 0.3)
            n = 72
            pts = []
            for k in range(n):
                f = k / (n - 1)
                a = a0 + f * sweep
                px = rad * math.cos(a)
                pz = rad * math.sin(a)
                pts.append((cx + px, y0 + px * math.sin(tilt), cz + pz))
            paths.append(pts)
    elif shape == "wave":
        for i in range(count):
            frac = 0.5 if count == 1 else i / (count - 1)
            zk = -1.72 + 3.44 * frac + rng.uniform(-0.08, 0.08)
            amp = rng.uniform(0.16, 0.34)
            freq = rng.uniform(0.65, 1.35)  # cycles per metre
            phase = rng.uniform(0.0, TAU)
            x0 = -3.45 + rng.uniform(0.0, 0.5)
            x1 = 3.45 - rng.uniform(0.0, 0.5)
            y0 = rng.uniform(-0.9, 0.9)
            ydrift = rng.uniform(-0.3, 0.3)
            n = 110
            pts = []
            for k in range(n):
                f = k / (n - 1)
                x = x0 + (x1 - x0) * f
                pts.append((x, y0 + ydrift * math.sin(PI * f + phase), zk + amp * math.sin(TAU * freq * (x - x0) + phase)))
            paths.append(pts)
    elif shape == "circle":
        for i in range(count):
            frac = 0.5 if count == 1 else i / (count - 1)
            rad = 0.42 + 1.25 * frac
            cx = rng.uniform(-0.35, 0.35)
            cz = rng.uniform(-0.28, 0.28)
            tilt = rng.uniform(-0.45, 0.45)
            y0 = rng.uniform(-0.8, 0.8)
            a0 = rng.uniform(0.0, TAU)
            direction = 1.0 if rng.random() < 0.75 else -1.0
            n = 96
            pts = []
            for k in range(n):
                f = k / (n - 1)
                a = a0 + direction * f * TAU
                px = rad * math.cos(a)
                pz = rad * math.sin(a)
                pts.append((cx + px, y0 + pz * math.sin(tilt), cz + pz * math.cos(tilt)))
            paths.append(pts)
    else:  # zigzag
        for i in range(count):
            frac = 0.5 if count == 1 else i / (count - 1)
            zk = -1.72 + 3.44 * frac + rng.uniform(-0.06, 0.06)
            amp = rng.uniform(0.16, 0.32)
            wl = rng.uniform(0.85, 1.4)  # full wavelength
            x0 = -3.45 + rng.uniform(0.0, 0.3)
            x1 = 3.45 - rng.uniform(0.0, 0.3)
            phase = rng.randint(0, 1)
            y0 = rng.uniform(-0.9, 0.9)
            n_seg = max(2, int(round((x1 - x0) / (wl * 0.5))))
            pts = []
            for k in range(n_seg + 1):
                x = x0 + (x1 - x0) * k / n_seg
                z = zk + (amp if (k + phase) % 2 else -amp)
                pts.append((x, y0, z))
            paths.append(pts)
    return paths


@core.register(
    "line_growth",
    group="lines",
    summary="Path-grow reveal: multiple spiral/arc/wave/circle/zigzag paths grow on with staggered Trim Curve driven by Scene Time.",
    params={
        "shape": {"type": "enum", "choices": ["spiral", "arc", "wave", "circle", "zigzag"], "default": "spiral",
                  "desc": "path family to grow"},
        "count": {"type": "int", "default": 6, "min": 1, "max": 40, "desc": "number of paths"},
        "thickness": {"type": "float", "default": 0.038, "min": 0.004, "max": 0.3, "desc": "tube radius in metres"},
        "color1": {"type": "color", "default": "#6ff2ff", "desc": "colour of the first path"},
        "color2": {"type": "color", "default": "#ff5ec4", "desc": "colour of the last path (blended across paths)"},
        "duration": {"type": "float", "default": 2.4, "min": 0.2, "max": 20.0, "desc": "seconds for one path to fully grow"},
        "stagger": {"type": "float", "default": 0.22, "min": 0.0, "max": 5.0, "desc": "seconds between successive path starts"},
        "loop": {"type": "bool", "default": False, "desc": "if true each path regrows continuously; if false it holds fully grown"},
        "turbulence": {"type": "float", "default": 0.04, "min": 0.0, "max": 2.0, "desc": "small wobble amplitude in metres"},
        "glow": {"type": "float", "default": 5.0, "min": 0.0, "max": 50.0, "desc": "emission strength"},
        "seed": {"type": "int", "default": 0, "desc": "layout seed"},
    },
    example={"shape": "spiral", "count": 6, "thickness": 0.038, "color1": "#6ff2ff", "color2": "#ff5ec4",
             "duration": 2.4, "stagger": 0.22, "loop": False, "seed": 0},
    notes="Each path is a poly curve; Geometry Nodes resamples it and applies Trim Curve (Factor, Start=0) whose End = "
          "clamp((Scene Time - Delay) / Duration) (or fract() when loop=true), so growth is driven purely by Scene Time. "
          "The 'grad' attribute (Spline Parameter on the trimmed curve) drives a white-hot growing tip. "
          "Total finish time = (count-1)*stagger + duration seconds. Preview at ~frame 30 for partial growth. "
          "AE origin: foxReveal / path-grow 'Trim Paths' scripts.",
)
def op_line_growth(rt, shape="spiral", count=6, thickness=0.038, color1="#6ff2ff", color2="#ff5ec4",
                   duration=2.4, stagger=0.22, loop=False, turbulence=0.04, glow=5.0, seed=0):
    rng = rt.rng(f"line_growth:{seed}:{shape}")
    _setup_stage(rt)
    ng, ids = _growth_group()
    col = "LineGrowth"
    paths = _growth_paths(shape, count, rng)
    c1 = rt.color(color1)
    c2 = rt.color(color2)
    base_index = len(rt.collection(col).objects)
    for i, pts in enumerate(paths):
        t = 0.5 if count == 1 else i / (count - 1)
        base = _hsv_mix(c1, c2, t)
        mat = _growth_material(f"Lines_Growth_Mat_{base_index + i:02d}_{_hex_key(base)}_{glow:g}", base, glow)
        obj = _curve_object(rt, f"LineGrowth_{shape}_{base_index + i:02d}", col, pts)
        plen = sum(math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
        _add_gn(obj, ng, ids, {
            "Material": mat,
            "Radius": thickness * rng.uniform(0.82, 1.15),
            "Delay": i * stagger,
            "Duration": duration * rng.uniform(0.85, 1.1),
            "Loop": bool(loop),
            "Turb": turbulence,
            "WOffset": rng.uniform(0.0, 30.0),
            "ResampleCount": int(max(80, min(480, round(plen * 22)))),
        }, mod_name="LineGrowth_GN")
    finish = (count - 1) * stagger + duration * 1.1
    return {"objects": len(paths), "collection": col, "op": "line_growth", "shape": shape,
            "count": count, "finish_seconds": round(finish, 2), "loop": bool(loop),
            "animated": "Scene Time -> Trim Curve End (no bake)"}


# ---------------------------------------------------------------------------
# light_trails
# ---------------------------------------------------------------------------
def _trails_group():
    name = "Lines_Trails_GN"
    existing = bpy.data.node_groups.get(name)
    if existing is not None:
        return existing, _group_ids(existing)
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ids = _iface(ng, [
        ("Material", "NodeSocketMaterial", None),
        ("Radius", "NodeSocketFloat", 0.05),
        ("Phase", "NodeSocketFloat", 0.0),
        ("TrailFrac", "NodeSocketFloat", 0.16),
        ("Speed", "NodeSocketFloat", 8.5),
        ("PathLength", "NodeSocketFloat", 32.0),
        ("Taper", "NodeSocketFloat", 1.6),
        ("Turb", "NodeSocketFloat", 0.22),
        ("WOffset", "NodeSocketFloat" if False else "NodeSocketFloat", 0.0),
        ("ResampleCount", "NodeSocketInt", 160),
    ])
    g = _G(ng)
    gin = g.add("NodeGroupInput")
    gout = g.add("NodeGroupOutput")

    res = g.add("GeometryNodeResampleCurve")
    res.inputs["Mode"].default_value = "Count"
    g.links.new(gin.outputs["Geometry"], res.inputs["Curve"])
    g.links.new(gin.outputs["ResampleCount"], res.inputs["Count"])

    # moving trim window: Start = fract(secs * Speed / PathLength + Phase); End = min(Start + TrailFrac, 1)
    secs = g.add("GeometryNodeInputSceneTime").outputs["Seconds"]
    prog = g.math("ADD", g.math("DIVIDE", g.math("MULTIPLY", secs, gin.outputs["Speed"]), gin.outputs["PathLength"]),
                  gin.outputs["Phase"])
    start = g.math("FRACT", prog)
    end = g.math("MINIMUM", g.math("ADD", start, gin.outputs["TrailFrac"]), 1.0)

    trim = g.add("GeometryNodeTrimCurve", mode="FACTOR")
    g.links.new(res.outputs[0], trim.inputs["Curve"])
    g.links.new(start, trim.inputs["Start"])
    g.links.new(end, trim.inputs["End"])

    sp = g.add("GeometryNodeSplineParameter")
    factor = sp.outputs["Factor"]  # 0 = tail, 1 = head (relative to the trimmed trail)

    # wispy turbulence, stronger toward the tail
    pos_in = g.add("GeometryNodeInputPosition").outputs["Position"]
    w = g.math("ADD", g.math("MULTIPLY", secs, 0.55), gin.outputs["WOffset"])
    noise = g.noise4d(pos_in, w, 0.55, detail=1.4, roughness=0.5, distortion=0.25)
    centred = g.vmath("SUBTRACT", noise.outputs["Color"], (0.5, 0.5, 0.5))
    tail_amp = g.math("MULTIPLY", gin.outputs["Turb"], g.math("SUBTRACT", 2.5, g.math("MULTIPLY", factor, 1.5)))
    offset = g.vmath("SCALE", centred, scale=tail_amp)
    setpos = g.add("GeometryNodeSetPosition")
    g.links.new(trim.outputs[0], setpos.inputs["Geometry"])
    g.links.new(offset, setpos.inputs["Offset"])

    sp2 = g.add("GeometryNodeSplineParameter")
    factor2 = sp2.outputs["Factor"]
    taper = g.math("POWER", g.math("MAXIMUM", factor2, 0.0001), gin.outputs["Taper"])
    thick_mod = g.math("ADD", 0.8, g.math("MULTIPLY", noise.outputs["Factor"], 0.4))
    scale = g.math("MULTIPLY", g.math("MULTIPLY", gin.outputs["Radius"], taper), thick_mod)

    geo = _tube_tail(g, setpos.outputs[0], scale, gin.outputs["Material"], factor2)
    g.links.new(geo, gout.inputs["Geometry"])
    return ng, ids


@core.register(
    "light_trails",
    group="lines",
    summary="Comet-style light trails: tapered glowing streaks with white-hot heads and transparent tails that loop across frame.",
    params={
        "count": {"type": "int", "default": 16, "min": 1, "max": 80, "desc": "number of comets / trails"},
        "length": {"type": "float", "default": 5.0, "min": 0.5, "max": 20.0, "desc": "trail length in metres (tail to head)"},
        "thickness": {"type": "float", "default": 0.05, "min": 0.005, "max": 0.4, "desc": "head tube radius in metres"},
        "color": {"type": "color", "default": "#66e6ff", "desc": "trail body colour"},
        "head_color": {"type": "color", "default": "#ffffff", "desc": "hot core colour at the head"},
        "speed": {"type": "float", "default": 8.5, "min": 0.5, "max": 40.0, "desc": "head speed in metres per second"},
        "taper": {"type": "float", "default": 2.8, "min": 0.2, "max": 6.0, "desc": "radius falloff exponent along the trail (larger = thinner tail)"},
        "turbulence": {"type": "float", "default": 0.22, "min": 0.0, "max": 3.0, "desc": "wispy noise displacement amplitude in metres (stronger near tail)"},
        "bend": {"type": "float", "default": 1.1, "min": 0.0, "max": 3.0, "desc": "vertical curvature of the travel paths"},
        "glow": {"type": "float", "default": 5.2, "min": 0.0, "max": 50.0, "desc": "emission strength"},
        "seed": {"type": "int", "default": 0, "desc": "layout / phase seed"},
    },
    example={"count": 16, "length": 5.0, "thickness": 0.05, "color": "#66e6ff", "speed": 8.5,
             "taper": 2.8, "turbulence": 0.22, "seed": 0},
    notes="Each comet travels along a long (32 m) gently curved path that extends ~12 m beyond both frame edges. "
          "Trim Curve Start = fract(Scene Time * speed / path_length + phase), End = Start + length/path_length: "
          "the trail loops off-screen so nothing pops in view. Radius = thickness * Factor^taper, alpha/strength/colour ramp "
          "from transparent tail (Factor 0) to white-hot head (Factor 1). 4D noise adds wispy turbulence that is stronger near the tail. "
          "Loop period = path_length / speed seconds (default ~3.8 s). AE origin: Trails / Speed Lines / Trapcode Particular trail streaks.",
)
def op_light_trails(rt, count=16, length=5.0, thickness=0.05, color="#66e6ff", head_color="#ffffff",
                    speed=8.5, taper=2.8, turbulence=0.22, bend=1.1, glow=5.2, seed=0):
    rng = rt.rng(f"light_trails:{seed}")
    _setup_stage(rt)
    colr = rt.color(color)
    head = rt.color(head_color)
    mat = _trail_material(f"Lines_Trail_Mat_{_hex_key(colr)}_{_hex_key(head)}_{glow:g}", colr, head, glow)
    ng, ids = _trails_group()
    col = "LightTrails"
    base_index = len(rt.collection(col).objects)
    half = 12.0
    path_len_default = 2.0 * half
    for i in range(count):
        lane = ((i + 0.5) / count) * 2.0 - 1.0
        z0 = lane * 1.5 + rng.uniform(-0.1, 0.1)
        bend_amp = bend * rng.uniform(0.3, 0.62) * rng.choice([-1.0, 1.0])
        cycles = rng.uniform(1.0, 2.0)
        ph = rng.uniform(0.0, TAU)
        y0 = rng.uniform(-1.1, 1.1)
        ybend = rng.uniform(-0.5, 0.5)
        pts = []
        m = 65
        for k in range(m):
            f = k / (m - 1)
            x = -half + 2.0 * half * f
            z = z0 + bend_amp * math.sin(TAU * cycles * f + ph)
            y = y0 + ybend * math.sin(PI * f + ph * 0.5)
            pts.append((x, y, z))
        plen = sum(math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
        trail_frac = max(0.02, min(0.5, length / plen))
        obj = _curve_object(rt, f"LightTrails_{base_index + i:02d}", col, pts)
        _add_gn(obj, ng, ids, {
            "Material": mat,
            "Radius": thickness * rng.uniform(0.72, 1.28),
            "Phase": rng.random(),
            "TrailFrac": trail_frac,
            "Speed": speed,
            "PathLength": plen,
            "Taper": taper,
            "Turb": turbulence * rng.uniform(0.7, 1.25),
            "WOffset": rng.uniform(0.0, 60.0),
            "ResampleCount": 160,
        }, mod_name="LightTrails_GN")
    period = path_len_default / speed
    return {"objects": count, "collection": col, "op": "light_trails", "count": count,
            "loop_seconds": round(period, 2),
            "animated": "Scene Time -> Trim Curve Start/End window (no bake)"}
