"""Particles workstream — Particular-style particle fields, wind-swayed cards, liquid ribbons.

All three ops are Geometry-Nodes driven and animate from Scene Time (no keyframes / bakes).
AE mapping: particle_field ~ Trapcode Particular, wind_sway ~ Wind + AutoSway,
liquid_flow ~ Super Liquids / Trapcode Tao.
"""
from __future__ import annotations

import hashlib
import json
import math

import bpy

from mgkit import core

_TAU = math.tau

# ---------------------------------------------------------------------------
# small geometry-nodes builder helpers
# ---------------------------------------------------------------------------


class _Graph:
    """Tiny wrapper around a GeometryNodeTree that wires sockets from literals."""

    def __init__(self, name):
        old = bpy.data.node_groups.get(name)
        if old is not None:
            bpy.data.node_groups.remove(old)
        self.ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
        self.nodes = self.ng.nodes
        self.links = self.ng.links
        self.ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        self.out = self.nodes.new("NodeGroupOutput")
        self.out.location = (1500, 0)
        self._x = -1200

    def node(self, bl_idname, **props):
        n = self.nodes.new(bl_idname)
        for key, val in props.items():
            setattr(n, key, val)
        n.location = (self._x, 0)
        self._x += 170
        return n

    def set(self, node, key, value, index=None):
        sock = node.inputs[key] if index is None else node.inputs[index]
        if isinstance(value, bpy.types.NodeSocket):
            self.links.new(value, sock)
        else:
            sock.default_value = value
        return sock

    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.set(n, 0, a)
        if b is not None:
            self.set(n, 1, b)
        if c is not None:
            self.set(n, 2, c)
        return n.outputs[0]

    def vmath(self, op, a, b=None, scale=None):
        n = self.node("ShaderNodeVectorMath", operation=op)
        self.set(n, 0, a)
        if b is not None:
            self.set(n, 1, b)
        if scale is not None:
            self.set(n, "Scale", scale)
        return n.outputs[0]

    def xyz(self, x, y, z):
        n = self.node("ShaderNodeCombineXYZ")
        self.set(n, 0, x)
        self.set(n, 1, y)
        self.set(n, 2, z)
        return n.outputs[0]

    def sep(self, vec):
        n = self.node("ShaderNodeSeparateXYZ")
        self.set(n, 0, vec)
        return n.outputs[0], n.outputs[1], n.outputs[2]

    def rand(self, idx, seed, lo=0.0, hi=1.0, vec=False):
        n = self.node("FunctionNodeRandomValue")
        n.data_type = "FLOAT_VECTOR" if vec else "FLOAT"
        self.set(n, "Min", lo)
        self.set(n, "Max", hi)
        self.set(n, "ID", idx)
        self.set(n, "Seed", int(seed) % 2147483647)
        return n.outputs[0]

    def euler(self, x, y, z):
        n = self.node("FunctionNodeEulerToRotation")
        self.set(n, "Euler", self.xyz(x, y, z))
        return n.outputs[0]

    def store(self, geo, name, value, dtype="FLOAT", domain="POINT"):
        n = self.node("GeometryNodeStoreNamedAttribute", data_type=dtype, domain=domain)
        self.set(n, "Geometry", geo)
        n.inputs["Name"].default_value = name
        self.set(n, "Value", value)
        return n.outputs[0]

    def noise4d(self, vec, w, scale=1.0, detail=2.0, roughness=0.5):
        n = self.node("ShaderNodeTexNoise", noise_dimensions="4D")
        self.set(n, "Vector", vec)
        self.set(n, "W", w)
        self.set(n, "Scale", scale)
        self.set(n, "Detail", detail)
        self.set(n, "Roughness", roughness)
        return n.outputs["Color"]

    def finish(self, geo):
        self.links.new(geo, self.out.inputs[0])
        return self.ng


def _hash(*parts):
    raw = json.dumps(parts, sort_keys=True, default=str).encode("utf-8")
    return hashlib.md5(raw).hexdigest()[:8]


def _fresh_object(rt, col_name, obj_name, ng):
    """Create (or replace) a mesh object carrying a Geometry Nodes modifier."""
    col = rt.collection(col_name)
    old = bpy.data.objects.get(obj_name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    old_mesh = bpy.data.meshes.get(obj_name + "_Base")
    if old_mesh is not None and old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)
    mesh = bpy.data.meshes.new(obj_name + "_Base")
    obj = bpy.data.objects.new(obj_name, mesh)
    col.objects.link(obj)
    mod = obj.modifiers.new(obj_name + "_GN", "NODES")
    mod.node_group = ng
    return obj


def _normalize_colors(rt, colors, fallback=("#ffffff",)):
    if not colors:
        colors = list(fallback)
    return [rt.color(c) for c in colors]


def _ramp_material(rt, name, colors, *, emission=0.0, roughness=0.35, metallic=0.0, coat=0.0):
    """Principled material whose colour comes from the per-instance 'mg_t' attribute."""
    first = colors[0]
    emis = first if emission > 0 else None
    mat = rt.material(name, color=first, roughness=roughness, metallic=metallic, coat=coat,
                      emission=emis, emission_strength=emission if emission > 0 else 0.0)
    nt = mat.node_tree
    if nt.nodes.get("MG_ColorRamp") is not None or len(colors) <= 1:
        return mat
    bsdf = nt.nodes.get("Principled BSDF")
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.name = "MG_ColorAttr"
    attr.attribute_type = "GEOMETRY"
    attr.attribute_name = "mg_t"
    attr.location = (-720, 120)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.name = "MG_ColorRamp"
    ramp.location = (-460, 120)
    ramp.color_ramp.interpolation = "CONSTANT"
    els = ramp.color_ramp.elements
    while len(els) > 2:
        els.remove(els[-1])
    n = len(colors)
    els[0].position = 0.0
    els[0].color = colors[0]
    els[1].position = 1.0 / n
    els[1].color = colors[1]
    for i in range(2, n):
        e = els.new(i / n)
        e.color = colors[i]
    nt.links.new(attr.outputs["Factor"], ramp.inputs["Factor"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    if emission > 0 and bsdf.inputs.get("Emission Color") is not None:
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Emission Color"])
    return mat


def _frame_or_default_camera(rt, location, look_at, lens):
    if rt.scene.camera is None:
        rt.set_camera(location=location, look_at=look_at, lens=lens)


# ---------------------------------------------------------------------------
# particle_field
# ---------------------------------------------------------------------------


@core.register(
    "particle_field",
    group="particles",
    summary="Particular-style GN particle field: emitter-shaped cloud swirling in wind, turbulence and gravity, instanced as glowing or lit shards.",
    params={
        "count": {"type": "int", "default": 1600, "min": 1, "max": 20000, "desc": "number of particles"},
        "emitter": {"type": "enum", "choices": ["sphere", "box", "ring", "plane"], "default": "sphere",
                    "desc": "emitter shape the particles spawn on"},
        "spread": {"type": "float", "default": 3.0, "min": 0.1, "max": 30.0, "desc": "emitter radius / half-size in metres"},
        "size": {"type": "float", "default": 0.05, "min": 0.005, "max": 2.0, "desc": "base particle size (radius)"},
        "wind": {"type": "vector", "length": 3, "default": [0.6, 0.0, 0.25],
                 "desc": "wind vector (m): direction + amplitude of the periodic drift"},
        "turbulence": {"type": "float", "default": 0.9, "min": 0.0, "max": 10.0, "desc": "4D noise displacement amplitude (m)"},
        "speed": {"type": "float", "default": 1.0, "min": 0.0, "max": 10.0, "desc": "global motion rate multiplier"},
        "gravity": {"type": "float", "default": 0.4, "min": 0.0, "max": 10.0, "desc": "downward pull amplitude (m, periodic bob)"},
        "shape": {"type": "enum", "choices": ["sphere", "cube", "streak", "shard"], "default": "sphere",
                  "desc": "instanced particle geometry"},
        "colors": {"type": "list", "default": ["#ffd27a", "#ff6b4a", "#a45bff", "#3fd0ff"],
                   "desc": "palette (hex list), randomly assigned per particle"},
        "emission": {"type": "float", "default": 2.2, "min": 0.0, "max": 50.0,
                     "desc": "emission strength; 0 = lit (non-glowing) particles"},
        "swirl": {"type": "float", "default": 1.0, "min": 0.0, "max": 5.0, "desc": "orbit/swirl rate multiplier around Z"},
        "seed": {"type": "int", "default": 0, "desc": "local seed"},
    },
    example={"count": 1600, "emitter": "sphere", "spread": 3.0, "shape": "sphere", "emission": 2.2},
    notes="Points are generated by a Points node and displaced in GN with Scene Time: orbit (Z rotation) + periodic wind oscillation + periodic gravity bob + 4D noise turbulence, so motion is bounded (stays in frame for 150+ frames). Instances are realized so the per-particle palette attribute 'mg_t' can drive a ColorRamp in the material. AE origin: Trapcode Particular.",
)
def op_particle_field(rt, count=1600, emitter="sphere", spread=3.0, size=0.05, wind=(0.6, 0.0, 0.25),
                      turbulence=0.9, speed=1.0, gravity=0.4, shape="sphere", colors=None, emission=2.2,
                      swirl=1.0, seed=0):
    colors = list(colors) if colors else ["#ffd27a", "#ff6b4a", "#a45bff", "#3fd0ff"]
    if not colors:
        colors = ["#ffffff"]
    cols_lin = _normalize_colors(rt, colors)
    wind = tuple(float(w) for w in wind)

    g = _Graph("Particles_Field_GN")
    idx = g.node("GeometryNodeInputIndex").outputs[0]
    t = g.node("GeometryNodeInputSceneTime").outputs["Seconds"]
    pts = g.node("GeometryNodePoints")
    g.set(pts, "Count", count)
    g.set(pts, "Radius", 0.0)

    rseed = int(seed) * 19 + 5
    dir_raw = g.rand(idx, rseed + 1, (-1.0, -1.0, -1.0), (1.0, 1.0, 1.0), vec=True)
    dir_n = g.vmath("NORMALIZE", dir_raw)
    r1 = g.rand(idx, rseed + 2)
    r2 = g.rand(idx, rseed + 3)
    r3 = g.rand(idx, rseed + 4)
    r4 = g.rand(idx, rseed + 5)
    r5 = g.rand(idx, rseed + 6)

    # ---- emitter base position -------------------------------------------
    if emitter == "sphere":
        rr = g.math("MULTIPLY", g.math("POWER", r1, 0.45), spread)
        base = g.vmath("SCALE", dir_n, scale=rr)
    elif emitter == "box":
        base = g.vmath("MULTIPLY", dir_raw, (spread, spread, spread))
    elif emitter == "plane":
        dx, dy, _ = g.sep(dir_n)
        rr = g.math("MULTIPLY", g.math("SQRT", r1), spread)
        base = g.xyz(g.math("MULTIPLY", dx, rr), g.math("MULTIPLY", dy, rr), 0.0)
    else:  # ring (torus in XY)
        ang = g.math("MULTIPLY", r1, _TAU)
        ang2 = g.math("MULTIPLY", r2, _TAU)
        tube = spread * 0.22
        ring_r = g.math("ADD", spread, g.math("MULTIPLY", g.math("COSINE", ang2), tube))
        base = g.xyz(g.math("MULTIPLY", ring_r, g.math("COSINE", ang)),
                     g.math("MULTIPLY", ring_r, g.math("SINE", ang)),
                     g.math("MULTIPLY", g.math("SINE", ang2), tube))

    # ---- orbit around Z --------------------------------------------------
    omega = g.math("MULTIPLY", g.math("ADD", g.math("MULTIPLY", r5, 0.9), 0.55), speed * swirl)
    angle = g.math("ADD", g.math("MULTIPLY", t, omega), g.math("MULTIPLY", r2, _TAU))
    vrot = g.node("ShaderNodeVectorRotate", rotation_type="Z_AXIS")
    g.set(vrot, "Vector", base)
    g.set(vrot, "Angle", angle)
    orbit = vrot.outputs[0]

    # ---- periodic wind drift --------------------------------------------
    wphase = g.math("ADD", g.math("MULTIPLY", t, speed * 1.1), g.math("MULTIPLY", r2, _TAU))
    wind_disp = g.vmath("SCALE", wind, scale=g.math("SINE", wphase))

    # ---- periodic gravity bob -------------------------------------------
    gphase = g.math("ADD", g.math("MULTIPLY", t, speed * 0.9), g.math("MULTIPLY", r3, _TAU))
    gz = g.math("MULTIPLY", g.math("SUBTRACT", g.math("COSINE", gphase), 1.0), gravity * 0.5)
    grav = g.xyz(0.0, 0.0, gz)

    # ---- 4D noise turbulence --------------------------------------------
    nvec = g.vmath("ADD", g.vmath("SCALE", base, scale=0.26),
                   g.xyz(0.0, 0.0, g.math("MULTIPLY", t, speed * 0.30)))
    nw = g.math("ADD", g.math("MULTIPLY", t, speed * 0.22), (seed % 97) * 0.731)
    ncol = g.noise4d(nvec, nw, scale=1.0, detail=2.0, roughness=0.5)
    turb = g.vmath("SCALE", g.vmath("SUBTRACT", ncol, (0.5, 0.5, 0.5)), scale=turbulence * 2.0)

    pos = g.vmath("ADD", orbit, wind_disp)
    pos = g.vmath("ADD", pos, grav)
    pos = g.vmath("ADD", pos, turb)

    sp = g.node("GeometryNodeSetPosition")
    g.set(sp, "Geometry", pts.outputs[0])
    g.set(sp, "Position", pos)
    # palette index: mostly spatial (inner -> outer) with a little per-particle jitter
    color_t = g.math("ADD", g.math("MULTIPLY", r1, 0.72), g.math("MULTIPLY", r4, 0.28), clamp=True)
    geo = g.store(sp.outputs[0], "mg_t", color_t)

    # ---- prototype geometry ---------------------------------------------
    s = g.math("MULTIPLY", size, g.math("ADD", 0.35, g.math("MULTIPLY", g.math("POWER", r3, 2.0), 1.7)))
    rot_sock = None
    if shape == "sphere":
        proto = g.node("GeometryNodeMeshIcoSphere")
        g.set(proto, "Radius", 1.0)
        g.set(proto, "Subdivisions", 2)
        proto_geo = proto.outputs["Mesh"]
        scale_sock = s
    elif shape == "cube":
        proto = g.node("GeometryNodeMeshCube")
        g.set(proto, "Size", (1.5, 1.5, 1.5))
        proto_geo = proto.outputs["Mesh"]
        scale_sock = s
        rot_sock = g.euler(
            g.math("ADD", g.math("MULTIPLY", t, g.math("MULTIPLY", g.math("SUBTRACT", r5, 0.5), 3.0)), g.math("MULTIPLY", r2, _TAU)),
            g.math("ADD", g.math("MULTIPLY", t, g.math("MULTIPLY", g.math("SUBTRACT", r1, 0.5), 2.6)), g.math("MULTIPLY", r4, _TAU)),
            g.math("MULTIPLY", r3, _TAU),
        )
    elif shape == "shard":
        proto = g.node("GeometryNodeMeshIcoSphere")
        g.set(proto, "Radius", 1.0)
        g.set(proto, "Subdivisions", 1)
        proto_geo = proto.outputs["Mesh"]
        scale_sock = g.xyz(g.math("MULTIPLY", s, 1.8), g.math("MULTIPLY", s, 0.8), g.math("MULTIPLY", s, 0.5))
        rot_sock = g.euler(
            g.math("ADD", g.math("MULTIPLY", t, g.math("MULTIPLY", g.math("SUBTRACT", r5, 0.5), 3.2)), g.math("MULTIPLY", r2, _TAU)),
            g.math("ADD", g.math("MULTIPLY", t, g.math("MULTIPLY", g.math("SUBTRACT", r1, 0.5), 2.8)), g.math("MULTIPLY", r4, _TAU)),
            g.math("MULTIPLY", r3, _TAU),
        )
    else:  # streak — cylinder along X, aligned with the orbit tangent
        proto = g.node("GeometryNodeMeshCylinder")
        g.set(proto, "Vertices", 8)
        g.set(proto, "Radius", 0.14)
        g.set(proto, "Depth", 2.0)
        xf = g.node("GeometryNodeTransform")
        g.set(xf, "Geometry", proto.outputs["Mesh"])
        g.set(xf, "Rotation", g.euler(0.0, math.pi / 2.0, 0.0))
        proto_geo = xf.outputs[0]
        scale_sock = g.xyz(g.math("MULTIPLY", s, 5.0), g.math("MULTIPLY", s, 0.55), g.math("MULTIPLY", s, 0.55))
        tilt = g.math("MULTIPLY", g.math("SUBTRACT", r3, 0.5), 0.7)
        rot_sock = g.euler(0.0, tilt, g.math("ADD", angle, math.pi / 2.0))

    mode = "emit" if emission > 0 else "lit"
    mhash = _hash(colors, round(emission, 3), mode)
    mat = _ramp_material(rt, f"Particles_Field_{mode}_{mhash}", cols_lin, emission=emission, roughness=0.3)
    setmat = g.node("GeometryNodeSetMaterial")
    g.set(setmat, "Geometry", proto_geo)
    setmat.inputs["Material"].default_value = mat
    proto_geo = setmat.outputs[0]

    inst = g.node("GeometryNodeInstanceOnPoints")
    g.set(inst, "Points", geo)
    g.set(inst, "Instance", proto_geo)
    if rot_sock is not None:
        g.set(inst, "Rotation", rot_sock)
    g.set(inst, "Scale", scale_sock)
    real = g.node("GeometryNodeRealizeInstances")
    g.set(real, "Geometry", inst.outputs[0])
    ng = g.finish(real.outputs[0])

    obj = _fresh_object(rt, "Particles", "Particles_Field", ng)

    if emission > 0:
        rt.world("#04050b", 0.3)
    else:
        rt.world("#0a0c14", 0.35)
        rt.studio_lights()
    _frame_or_default_camera(rt, (0.4, -15.4, 3.6), (0.0, 0.0, 0.0), 38.0)

    return {"objects": 1, "object": obj.name, "collection": "Particles", "count": count,
            "emitter": emitter, "shape": shape, "emission": emission, "gn": ng.name}


# ---------------------------------------------------------------------------
# wind_sway
# ---------------------------------------------------------------------------


@core.register(
    "wind_sway",
    group="particles",
    summary="Wind / AutoSway style wall of thin cards hanging from a rod, each flapping in Geometry Nodes with position-phase + noise.",
    params={
        "cols": {"type": "int", "default": 16, "min": 1, "max": 80, "desc": "cards per row"},
        "rows": {"type": "int", "default": 8, "min": 1, "max": 40, "desc": "rows of cards"},
        "card_width": {"type": "float", "default": 0.40, "min": 0.02, "max": 5.0, "desc": "card width (m)"},
        "card_height": {"type": "float", "default": 0.58, "min": 0.02, "max": 5.0, "desc": "card height (m)"},
        "amplitude": {"type": "float", "default": 38.0, "min": 0.0, "max": 180.0, "desc": "sway amplitude in degrees"},
        "frequency": {"type": "float", "default": 0.5, "min": 0.0, "max": 5.0, "desc": "sway frequency in Hz"},
        "colors": {"type": "list", "default": ["#ff5a5f", "#ffb347", "#ffe66d", "#5ad1e6", "#7b6cf6"],
                   "desc": "palette (hex list), randomly assigned per card"},
        "seed": {"type": "int", "default": 0, "desc": "local seed"},
        "gap": {"type": "float", "default": 0.18, "min": 0.0, "max": 3.0, "desc": "spacing between cards as a fraction of card size"},
        "emission": {"type": "float", "default": 0.5, "min": 0.0, "max": 20.0, "desc": "card self-illumination strength"},
    },
    example={"cols": 16, "rows": 8, "amplitude": 38.0, "frequency": 0.5},
    notes="A Mesh Grid of pivot points is instanced with a bowed card mesh; each card rotates around its top edge (flap/lean/twist) using Scene Time, a travelling position phase and per-card random offsets. AE origin: Trapcode Wind + AutoSway.",
)
def op_wind_sway(rt, cols=16, rows=8, card_width=0.40, card_height=0.58, amplitude=38.0, frequency=0.5,
                 colors=None, seed=0, gap=0.18, emission=0.5):
    colors = list(colors) if colors else ["#ff5a5f", "#ffb347", "#ffe66d", "#5ad1e6", "#7b6cf6"]
    if not colors:
        colors = ["#ffffff"]
    cols_lin = _normalize_colors(rt, colors)

    dx = card_width * (1.0 + gap)
    dz = card_height * (1.0 + gap)
    wall_w = (cols - 1) * dx + card_width
    wall_h = (rows - 1) * dz + card_height
    amp = math.radians(amplitude)
    omega = _TAU * frequency

    g = _Graph("Particles_WindSway_GN")
    idx = g.node("GeometryNodeInputIndex").outputs[0]
    t = g.node("GeometryNodeInputSceneTime").outputs["Seconds"]
    pos = g.node("GeometryNodeInputPosition").outputs[0]
    px, py, pz = g.sep(pos)

    # ---- pivot grid (XZ plane) ------------------------------------------
    grid = g.node("GeometryNodeMeshGrid")
    g.set(grid, "Size X", (cols - 1) * dx)
    g.set(grid, "Size Y", (rows - 1) * dz)
    g.set(grid, "Vertices X", cols)
    g.set(grid, "Vertices Y", rows)
    xf = g.node("GeometryNodeTransform")
    g.set(xf, "Geometry", grid.outputs["Mesh"])
    g.set(xf, "Rotation", g.euler(math.pi / 2.0, 0.0, 0.0))
    g.set(xf, "Translation", (0.0, 0.0, card_height * 0.5))

    rseed = int(seed) * 23 + 7
    r1 = g.rand(idx, rseed + 1)
    r2 = g.rand(idx, rseed + 2)
    r3 = g.rand(idx, rseed + 3)

    # ---- per-card sway angles -------------------------------------------
    om = g.math("MULTIPLY", omega, g.math("ADD", 0.85, g.math("MULTIPLY", r1, 0.35)))
    phase = g.math("ADD", g.math("MULTIPLY", px, 1.25), g.math("MULTIPLY", pz, 0.85))
    phase = g.math("ADD", phase, (seed % 53) * 0.37)
    ang = g.math("ADD", g.math("MULTIPLY", om, t), phase)

    flap_amp = g.math("MULTIPLY", amp, g.math("ADD", 0.55, g.math("MULTIPLY", r2, 0.45)))
    flap = g.math("ADD",
                  g.math("MULTIPLY", flap_amp, g.math("SINE", ang)),
                  g.math("MULTIPLY", g.math("MULTIPLY", amp, 0.22),
                         g.math("SINE", g.math("ADD", g.math("MULTIPLY", ang, 2.1), g.math("MULTIPLY", r1, 1.3)))))
    lean = g.math("MULTIPLY", g.math("MULTIPLY", amp, 0.62),
                  g.math("SINE", g.math("ADD", g.math("MULTIPLY", ang, 0.85),
                                        g.math("ADD", 0.9, g.math("MULTIPLY", r1, 1.9)))))
    twist = g.math("MULTIPLY", g.math("MULTIPLY", amp, 0.5),
                   g.math("SINE", g.math("ADD", g.math("MULTIPLY", ang, 0.7),
                                         g.math("ADD", 1.7, g.math("MULTIPLY", r2, 2.3)))))
    rot_sock = g.euler(flap, lean, twist)

    # ---- card prototype (bowed, pivot at top edge) ----------------------
    card = g.node("GeometryNodeMeshGrid")
    g.set(card, "Size X", card_width)
    g.set(card, "Size Y", card_height)
    g.set(card, "Vertices X", 3)
    g.set(card, "Vertices Y", 7)
    cxf = g.node("GeometryNodeTransform")
    g.set(cxf, "Geometry", card.outputs["Mesh"])
    g.set(cxf, "Rotation", g.euler(math.pi / 2.0, 0.0, 0.0))
    g.set(cxf, "Translation", (0.0, 0.0, -card_height * 0.5))
    cpos = g.node("GeometryNodeInputPosition").outputs[0]
    cx, cy, cz = g.sep(cpos)
    bow = g.math("MULTIPLY", g.math("COSINE", g.math("MULTIPLY", cx, math.pi / card_width)), -0.12 * card_width)
    csp = g.node("GeometryNodeSetPosition")
    g.set(csp, "Geometry", cxf.outputs[0])
    g.set(csp, "Offset", g.xyz(0.0, bow, 0.0))
    card_geo = csp.outputs[0]

    mhash = _hash(colors, round(emission, 3))
    mat = _ramp_material(rt, f"Particles_Sway_{mhash}", cols_lin, emission=emission, roughness=0.42,
                         metallic=0.0, coat=0.2)
    setmat = g.node("GeometryNodeSetMaterial")
    g.set(setmat, "Geometry", card_geo)
    setmat.inputs["Material"].default_value = mat
    card_geo = setmat.outputs[0]

    geo = g.store(xf.outputs[0], "mg_t", r3)
    inst = g.node("GeometryNodeInstanceOnPoints")
    g.set(inst, "Points", geo)
    g.set(inst, "Instance", card_geo)
    g.set(inst, "Rotation", rot_sock)
    real = g.node("GeometryNodeRealizeInstances")
    g.set(real, "Geometry", inst.outputs[0])
    ng = g.finish(real.outputs[0])

    obj = _fresh_object(rt, "Particles", "Particles_WindSway", ng)

    # hanging rod
    rod_name = "Particles_WindSway_Rod"
    old_rod = bpy.data.objects.get(rod_name)
    if old_rod is not None:
        bpy.data.objects.remove(old_rod, do_unlink=True)
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.045, depth=wall_w + 0.9,
                                        location=(0.0, 0.0, wall_h * 0.5 + 0.085),
                                        rotation=(0.0, math.pi / 2.0, 0.0))
    rod = bpy.context.object
    rt.link(rod, "Particles", rod_name)
    rod.data.materials.clear()
    rod.data.materials.append(rt.material("Particles_Sway_Rod", color="#20232c", metallic=0.85, roughness=0.28))

    rt.world("#05070d", 0.3)
    rt.studio_lights(key=750.0, fill=280.0, rim=480.0)
    _frame_or_default_camera(rt, (1.6, -12.8, 0.9), (0.0, 0.0, 0.0), 38.0)

    return {"objects": 2, "object": obj.name, "collection": "Particles", "cols": cols, "rows": rows,
            "cards": cols * rows, "gn": ng.name}


# ---------------------------------------------------------------------------
# liquid_flow
# ---------------------------------------------------------------------------


@core.register(
    "liquid_flow",
    group="particles",
    summary="Super Liquids style glossy/emissive liquid ribbons: resampled curves displaced by flowing 4D noise with varying radius.",
    params={
        "count": {"type": "int", "default": 5, "min": 1, "max": 14, "desc": "number of liquid ribbons"},
        "length": {"type": "float", "default": 6.5, "min": 0.5, "max": 40.0, "desc": "ribbon length (m)"},
        "thickness": {"type": "float", "default": 0.09, "min": 0.01, "max": 2.0, "desc": "base ribbon radius (m)"},
        "color": {"type": "color", "default": "#3fd8ff", "desc": "liquid colour (hex)"},
        "speed": {"type": "float", "default": 0.8, "min": 0.0, "max": 10.0, "desc": "flow rate multiplier"},
        "turbulence": {"type": "float", "default": 0.6, "min": 0.0, "max": 5.0, "desc": "undulation amplitude (m)"},
        "material": {"type": "enum", "choices": ["glossy", "emissive"], "default": "glossy",
                     "desc": "glossy liquid (lit) or self-glowing emissive"},
        "seed": {"type": "int", "default": 0, "desc": "local seed"},
        "spread": {"type": "float", "default": 2.8, "min": 0.0, "max": 20.0, "desc": "vertical spread of the ribbon stack (m)"},
    },
    example={"count": 5, "length": 6.5, "thickness": 0.09, "color": "#3fd8ff", "material": "glossy"},
    notes="A Curve Line is resampled and duplicated into 'count' splines, displaced per point with Scene Time + flowing 4D noise (travelling waves pinned at the ends); after Curve to Mesh every ring is scaled around its centreline point to a pulsing radius (Blender 5.3 Curve to Mesh ignores curve radius). AE origin: Super Liquids / Trapcode Tao.",
)
def op_liquid_flow(rt, count=5, length=6.5, thickness=0.09, color="#3fd8ff", speed=0.8, turbulence=0.6,
                   material="glossy", seed=0, spread=2.8):
    spacing = spread / max(count - 1, 1)
    nseg = 96                 # resampled points per ribbon = nseg + 1
    npts = nseg + 1
    profile_res = 14          # vertices per ring after Curve to Mesh
    flow_off = (seed % 41) * 0.61
    z_amp_cap = min(turbulence, spacing * 0.4)

    g = _Graph("Particles_LiquidFlow_GN")
    t = g.node("GeometryNodeInputSceneTime").outputs["Seconds"]

    # ------------------------------------------------------------------
    # Curve: straight line -> resample -> duplicate into 'count' splines
    # ------------------------------------------------------------------
    line = g.node("GeometryNodeCurvePrimitiveLine")
    g.set(line, "Start", (-length * 0.5, 0.0, 0.0))
    g.set(line, "End", (length * 0.5, 0.0, 0.0))
    res = g.node("GeometryNodeResampleCurve")
    res.inputs["Mode"].default_value = "Count"
    g.set(res, "Curve", line.outputs[0])
    g.set(res, "Count", npts)

    dup = g.node("GeometryNodeDuplicateElements", domain="SPLINE")
    g.set(dup, "Geometry", res.outputs[0])
    g.set(dup, "Amount", count)   # Duplicate Elements outputs 'Amount' total copies

    # ------------------------------------------------------------------
    # shared fields: centreline offsets (dy, dz) + radius, from (u, sid)
    # ------------------------------------------------------------------
    def fields(u, sid):
        env = g.math("POWER", g.math("MAXIMUM", g.math("SINE", g.math("MULTIPLY", u, math.pi)), 0.0), 0.6)
        flow = g.math("SUBTRACT", g.math("MULTIPLY", u, length * 2.15), g.math("MULTIPLY", t, speed * 2.6))
        flow = g.math("ADD", flow, flow_off)
        w1 = g.math("SINE", g.math("ADD", flow, g.math("MULTIPLY", sid, 1.7)))
        w2 = g.math("SINE", g.math("ADD", g.math("MULTIPLY", flow, 0.61),
                                   g.math("ADD", g.math("MULTIPLY", sid, 2.6), 1.1)))
        xw = g.math("ADD", g.math("MULTIPLY", u, length), -length * 0.5)
        nvec = g.xyz(g.math("SUBTRACT", g.math("MULTIPLY", xw, 0.42), g.math("MULTIPLY", t, speed * 0.45)),
                     g.math("ADD", g.math("MULTIPLY", sid, 4.1), (seed % 31) * 0.77),
                     g.math("MULTIPLY", g.math("MULTIPLY", sid, spacing), 0.5))
        nw = g.math("ADD", g.math("MULTIPLY", t, speed * 0.3), g.math("MULTIPLY", sid, 0.9))
        ncol = g.noise4d(nvec, nw, scale=1.0, detail=2.0, roughness=0.5)
        nx, ny, nz = g.sep(ncol)
        ny = g.math("MULTIPLY", g.math("SUBTRACT", ny, 0.5), 2.0)
        nz = g.math("MULTIPLY", g.math("SUBTRACT", nz, 0.5), 2.0)

        amp = g.math("MULTIPLY", turbulence, env)
        amp_z = g.math("MULTIPLY", z_amp_cap, env)
        dy = g.math("MULTIPLY", g.math("ADD", g.math("MULTIPLY", w1, 0.72), g.math("MULTIPLY", ny, 0.85)), amp)
        dz = g.math("MULTIPLY", g.math("ADD", g.math("MULTIPLY", w2, 0.55), g.math("MULTIPLY", nz, 0.5)), amp_z)
        zoff = g.math("MULTIPLY", g.math("SUBTRACT", sid, (count - 1) * 0.5), spacing)
        env_r = g.math("ADD", 0.34, g.math("MULTIPLY", env, 0.66))
        pulse = g.math("ADD", 0.8, g.math("MULTIPLY",
                                          g.math("SINE", g.math("ADD", g.math("MULTIPLY", flow, 0.8),
                                                                 g.math("MULTIPLY", sid, 3.1))), 0.2))
        rad = g.math("MULTIPLY", g.math("MULTIPLY", thickness, env_r), pulse)
        return dy, dz, zoff, rad

    # curve-point domain
    sparam = g.node("GeometryNodeSplineParameter")
    u_curve = sparam.outputs["Factor"]
    fod = g.node("GeometryNodeFieldOnDomain", data_type="INT", domain="CURVE")
    g.set(fod, "Value", g.node("GeometryNodeInputIndex").outputs[0])
    sid_curve = fod.outputs[0]
    dy, dz, zoff, rad_curve = fields(u_curve, sid_curve)
    p0 = g.node("GeometryNodeInputPosition").outputs[0]
    x0, y0, z0 = g.sep(p0)
    new_pos = g.xyz(x0, dy, g.math("ADD", z0, g.math("ADD", dz, zoff)))
    setp = g.node("GeometryNodeSetPosition")
    g.set(setp, "Geometry", dup.outputs[0])
    g.set(setp, "Position", new_pos)

    # ------------------------------------------------------------------
    # Curve to Mesh (profile radius 1.0; Blender 5.3 ignores curve radius),
    # then scale every ring around its centreline point to 'rad'.
    # ------------------------------------------------------------------
    circle = g.node("GeometryNodeCurvePrimitiveCircle")
    g.set(circle, "Resolution", profile_res)
    g.set(circle, "Radius", 1.0)
    c2m = g.node("GeometryNodeCurveToMesh")
    g.set(c2m, "Curve", setp.outputs[0])
    g.set(c2m, "Profile Curve", circle.outputs["Curve"])
    g.set(c2m, "Fill Caps", True)

    vidx = g.node("GeometryNodeInputIndex").outputs[0]
    ring = g.math("FLOOR", g.math("DIVIDE", vidx, float(profile_res)))
    sid_mesh = g.math("FLOOR", g.math("DIVIDE", ring, float(npts)))
    pidx = g.math("SUBTRACT", ring, g.math("MULTIPLY", sid_mesh, float(npts)))
    u_mesh = g.math("DIVIDE", pidx, float(nseg))
    dy2, dz2, zoff2, rad_mesh = fields(u_mesh, sid_mesh)

    mpos = g.node("GeometryNodeInputPosition").outputs[0]
    mx, my, mz = g.sep(mpos)
    cy = dy2
    cz = g.math("ADD", dz2, zoff2)
    out_pos = g.xyz(mx,
                    g.math("ADD", cy, g.math("MULTIPLY", g.math("SUBTRACT", my, cy), rad_mesh)),
                    g.math("ADD", cz, g.math("MULTIPLY", g.math("SUBTRACT", mz, cz), rad_mesh)))
    setp2 = g.node("GeometryNodeSetPosition")
    g.set(setp2, "Geometry", c2m.outputs[0])
    g.set(setp2, "Position", out_pos)

    smooth = g.node("GeometryNodeSetShadeSmooth")
    g.set(smooth, "Mesh", setp2.outputs[0])

    mhash = _hash(color, material, round(thickness, 4))
    if material == "emissive":
        mat = rt.emissive(f"Particles_Liquid_Emissive_{mhash}", color, 6.0)
    else:
        mat = rt.material(f"Particles_Liquid_Glossy_{mhash}", color=color, roughness=0.05, metallic=0.3,
                          coat=1.0, emission=color, emission_strength=0.14)
    setmat = g.node("GeometryNodeSetMaterial")
    g.set(setmat, "Geometry", smooth.outputs[0])
    setmat.inputs["Material"].default_value = mat
    ng = g.finish(setmat.outputs[0])

    obj = _fresh_object(rt, "Particles", "Particles_LiquidFlow", ng)

    if material == "emissive":
        rt.world("#04050a", 0.3)
    else:
        rt.world("#060d18", 0.35)
        rt.studio_lights(key=1500.0, fill=450.0, rim=800.0)
    _frame_or_default_camera(rt, (0.6, -10.6, 1.9), (0.0, 0.0, -0.05), 44.0)

    return {"objects": 1, "object": obj.name, "collection": "Particles", "count": count,
            "material": material, "gn": ng.name}
