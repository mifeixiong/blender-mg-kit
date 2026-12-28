"""networks — Plexus-style proximity networks and connector-array traces.

Two ops:

* plexus     – points in a volume/surface, KDTree nearest-neighbour edges, Geometry Nodes
               turns the edge mesh into bevelled tubes, instanced glowing nodes and
               animated pulse segments (Trim Curve driven by Scene Time).
* connector  – cols x rows node grid (optionally tilted) with circuit / direct links;
               circuit traces are orthogonal + 45 degree polylines, corners are rounded
               with Fillet Curve, pulses grow along each path.

Both ops are deterministic (rt.rng + seed), build one namespaced collection and one
Geometry Nodes modifier per object, and never bake per-frame geometry.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector, kdtree

from mgkit import core


# ---------------------------------------------------------------------------
# small shared helpers
# ---------------------------------------------------------------------------

def _clear_collection(rt, name):
    col = bpy.data.collections.get(name)
    if col is not None:
        for obj in list(col.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
    return rt.collection(name)


def _remove_if_exists(datablocks, name):
    old = datablocks.get(name)
    if old is not None:
        datablocks.remove(old)


def _lighten(color, amount):
    """Mix a linear RGBA with white by amount (0..1)."""
    return tuple(c + (1.0 - c) * amount for c in color[:3]) + (1.0,)


def _new_material(name):
    _remove_if_exists(bpy.data.materials, name)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for node in list(nt.nodes):
        if node.bl_idname != "ShaderNodeOutputMaterial":
            nt.nodes.remove(node)
    out = nt.nodes.get("Material Output")
    if out is None:
        out = nt.nodes.new("ShaderNodeOutputMaterial")
    return mat, nt, out


def _emission_material(name, color, strength, color_b=None, axis=(1.0, 0.0, 0.0), span=1.0):
    """Pure Emission material; with color_b it blends color -> color_b along axis in object space."""
    mat, nt, out = _new_material(name)
    nodes, links = nt.nodes, nt.links
    em = nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = float(strength)
    if color_b is None:
        em.inputs["Color"].default_value = tuple(color[:3]) + (1.0,)
    else:
        tc = nodes.new("ShaderNodeTexCoord")
        dot = nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        links.new(tc.outputs["Object"], dot.inputs[0])
        dot.inputs[1].default_value = tuple(axis)
        mr = nodes.new("ShaderNodeMapRange")
        mr.clamp = True
        links.new(dot.outputs["Value"], mr.inputs["Value"])
        mr.inputs["From Min"].default_value = -float(span)
        mr.inputs["From Max"].default_value = float(span)
        mr.inputs["To Min"].default_value = 0.0
        mr.inputs["To Max"].default_value = 1.0
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = tuple(color[:3]) + (1.0,)
        ramp.color_ramp.elements[1].position = 1.0
        ramp.color_ramp.elements[1].color = tuple(color_b[:3]) + (1.0,)
        links.new(mr.outputs["Result"], ramp.inputs["Factor"])
        links.new(ramp.outputs["Color"], em.inputs["Color"])
    links.new(em.outputs["Emission"], out.inputs["Surface"])
    mat.diffuse_color = tuple(color[:3]) + (1.0,)
    return mat


def _new_group(name, float_inputs=()):
    """Geometry-node group with a Geometry input/output and exposed float inputs."""
    _remove_if_exists(bpy.data.node_groups, name)
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    for sname, default in float_inputs:
        sock = ng.interface.new_socket(name=sname, in_out="INPUT", socket_type="NodeSocketFloat")
        sock.default_value = float(default)
    ng.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    return ng


def _put(ng, node, key, value):
    """Connect a socket or set a default value on node.inputs[key]."""
    sock = node.inputs[key]
    if isinstance(value, bpy.types.NodeSocket):
        ng.links.new(value, sock)
    else:
        sock.default_value = value
    return sock


def _math(ng, op, a, b=None, c=None, clamp=False):
    node = ng.nodes.new("ShaderNodeMath")
    node.operation = op
    node.use_clamp = clamp
    _put(ng, node, 0, float(a) if not isinstance(a, bpy.types.NodeSocket) else a)
    if b is not None:
        _put(ng, node, 1, float(b) if not isinstance(b, bpy.types.NodeSocket) else b)
    if c is not None:
        _put(ng, node, 2, float(c) if not isinstance(c, bpy.types.NodeSocket) else c)
    return node.outputs[0]


def _pulse_branch(ng, curve_socket, gin, *, radius_socket, material, seed, phase_range=64.0,
                  pulse_length_socket=None, pulse_speed_socket=None, random_direction=True):
    """Curve -> animated Trim Curve segment -> bevelled tube with pulse material.

    Returns the Set Material geometry socket.  A Random Value field on the spline domain
    gives every spline its own phase (and direction) without any baked animation.
    """
    nodes, links = ng.nodes, ng.links
    phase = nodes.new("FunctionNodeRandomValue")
    phase.data_type = "FLOAT"
    phase.inputs["Min"].default_value = 0.0
    phase.inputs["Max"].default_value = phase_range
    phase.inputs["Seed"].default_value = int(seed)
    phase.location = (-700, 260)

    time = nodes.new("GeometryNodeInputSceneTime")
    time.location = (-700, 60)
    t = _math(ng, "MULTIPLY", time.outputs["Seconds"], gin.outputs[pulse_speed_socket])
    if random_direction:
        flag = nodes.new("FunctionNodeRandomValue")
        flag.data_type = "FLOAT"
        flag.inputs["Min"].default_value = 0.0
        flag.inputs["Max"].default_value = 1.0
        flag.inputs["Seed"].default_value = int(seed) + 17
        flag.location = (-700, 420)
        gt = _math(ng, "GREATER_THAN", flag.outputs[0], 0.5)
        direction = _math(ng, "MULTIPLY_ADD", gt, -2.0, 1.0)
        t = _math(ng, "MULTIPLY", t, direction)
    x = _math(ng, "ADD", t, phase.outputs[0])
    start = _math(ng, "FRACT", x)
    end = _math(ng, "ADD", start, gin.outputs[pulse_length_socket])

    trim = nodes.new("GeometryNodeTrimCurve")
    trim.mode = "FACTOR"
    trim.location = (-260, 120)
    links.new(curve_socket, trim.inputs["Curve"])
    links.new(start, trim.inputs["Start"])
    links.new(end, trim.inputs["End"])

    prof = nodes.new("GeometryNodeCurvePrimitiveCircle")
    prof.mode = "RADIUS"
    prof.inputs["Resolution"].default_value = 5
    links.new(radius_socket, prof.inputs["Radius"])

    c2m = nodes.new("GeometryNodeCurveToMesh")
    c2m.inputs["Fill Caps"].default_value = True
    links.new(trim.outputs[0], c2m.inputs["Curve"])
    links.new(prof.outputs["Curve"], c2m.inputs["Profile Curve"])

    setm = nodes.new("GeometryNodeSetMaterial")
    setm.inputs["Material"].default_value = material
    links.new(c2m.outputs[0], setm.inputs["Geometry"])
    return setm.outputs[0]


def _tube_branch(ng, curve_socket, radius_socket, material, resolution=4, fill_caps=False):
    nodes, links = ng.nodes, ng.links
    prof = nodes.new("GeometryNodeCurvePrimitiveCircle")
    prof.mode = "RADIUS"
    prof.inputs["Resolution"].default_value = int(resolution)
    links.new(radius_socket, prof.inputs["Radius"])
    c2m = nodes.new("GeometryNodeCurveToMesh")
    c2m.inputs["Fill Caps"].default_value = bool(fill_caps)
    links.new(curve_socket, c2m.inputs["Curve"])
    links.new(prof.outputs["Curve"], c2m.inputs["Profile Curve"])
    setm = nodes.new("GeometryNodeSetMaterial")
    setm.inputs["Material"].default_value = material
    links.new(c2m.outputs[0], setm.inputs["Geometry"])
    return setm.outputs[0]


def _node_points_branch(ng, mesh_socket, size_socket, material, subdivisions=2):
    """Mesh vertices -> instanced icospheres with the given material."""
    nodes, links = ng.nodes, ng.links
    m2p = nodes.new("GeometryNodeMeshToPoints")
    links.new(mesh_socket, m2p.inputs["Mesh"])
    ico = nodes.new("GeometryNodeMeshIcoSphere")
    ico.inputs["Radius"].default_value = 1.0
    ico.inputs["Subdivisions"].default_value = int(subdivisions)
    setm = nodes.new("GeometryNodeSetMaterial")
    setm.inputs["Material"].default_value = material
    links.new(ico.outputs["Mesh"], setm.inputs["Geometry"])
    iop = nodes.new("GeometryNodeInstanceOnPoints")
    links.new(m2p.outputs[0], iop.inputs["Points"])
    links.new(setm.outputs[0], iop.inputs["Instance"])
    comb = nodes.new("ShaderNodeCombineXYZ")
    links.new(size_socket, comb.inputs[0])
    links.new(size_socket, comb.inputs[1])
    links.new(size_socket, comb.inputs[2])
    links.new(comb.outputs[0], iop.inputs["Scale"])
    return iop.outputs[0]


def _mesh_object(rt, collection, name, verts, edges):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [tuple(e) for e in edges], [])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    rt.collection(collection).objects.link(obj)
    return obj


def _add_gn(obj, ng, name="Networks_GN"):
    mod = obj.modifiers.new(name, "NODES")
    mod.node_group = ng
    return mod


def _ensure_world_and_camera(rt, corners, *, elev=8.0, azim=0.0, lens=50.0, margin=1.1,
                             target=(0.0, 0.0, 0.0)):
    """Set a dark emission world only if the scene has none; frame only if no camera exists."""
    if rt.scene.world is None:
        rt.world("#04050a", 0.25)
    if rt.scene.camera is not None:
        return
    e = math.radians(elev)
    a = math.radians(azim)
    dir_cam = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
    fwd = -dir_cam
    right = Vector((math.cos(a), math.sin(a), 0.0))
    up = right.cross(fwd)
    tgt = Vector(target)
    tan_h = 18.0 / float(lens)
    tan_v = tan_h * 9.0 / 16.0
    dist = 0.0
    for c in corners:
        rel = Vector(c) - tgt
        z = rel.dot(-fwd)  # positive = closer to the camera
        dist = max(dist, z + abs(rel.dot(right)) / tan_h, z + abs(rel.dot(up)) / tan_v)
    dist = max(dist * float(margin), 0.5)
    rt.set_camera(location=tuple(tgt - fwd * dist), look_at=tuple(tgt), lens=lens)


# ---------------------------------------------------------------------------
# plexus
# ---------------------------------------------------------------------------

_PLEXUS_PARAMS = {
    "count": {"type": "int", "default": 90, "min": 4, "max": 600, "desc": "number of nodes"},
    "shape": {"type": "enum", "choices": ["sphere", "box", "plane", "helix"], "default": "sphere",
              "desc": "volume / surface the nodes are scattered in"},
    "size": {"type": "float", "default": 2.2, "min": 0.3, "max": 20.0,
             "desc": "sphere radius / box half-extent / helix radius"},
    "max_distance": {"type": "float", "default": 0.95, "min": 0.05, "max": 10.0,
                     "desc": "KDTree neighbour radius for edges"},
    "max_links": {"type": "int", "default": 3, "min": 1, "max": 8,
                  "desc": "max edges added per node (caps density)"},
    "node_size": {"type": "float", "default": 0.05, "min": 0.0, "max": 1.0, "desc": "node sphere radius"},
    "line_width": {"type": "float", "default": 0.012, "min": 0.001, "max": 0.3, "desc": "edge tube radius"},
    "color_a": {"type": "color", "default": "#27e0ff", "desc": "gradient start colour (linear end of axis)"},
    "color_b": {"type": "color", "default": "#ff3bd4", "desc": "gradient end colour"},
    "glow": {"type": "float", "default": 4.0, "min": 0.0, "max": 40.0, "desc": "emission scale"},
    "pulse_speed": {"type": "float", "default": 0.35, "min": 0.0, "max": 10.0,
                    "desc": "pulse travel speed in spline lengths per second"},
    "pulse_length": {"type": "float", "default": 0.22, "min": 0.02, "max": 1.0,
                     "desc": "pulse length as a fraction of the edge"},
    "pulse_width": {"type": "float", "default": 2.2, "min": 0.5, "max": 8.0,
                    "desc": "pulse tube radius as a multiple of line_width"},
    "pulse_strength": {"type": "float", "default": 1.2, "min": 0.0, "max": 10.0,
                       "desc": "pulse emission as a multiple of glow"},
    "seed": {"type": "int", "default": 0, "desc": "local seed"},
}


def _plexus_candidate(shape, size, rng, i, count):
    if shape == "sphere":
        while True:
            v = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1)))
            if 0.05 < v.length <= 1.0:
                break
        r = size * (0.52 + 0.48 * rng.random() ** (1.0 / 3.0))
        return v.normalized() * r
    if shape == "box":
        return Vector((rng.uniform(-size, size), rng.uniform(-size, size), rng.uniform(-size, size)))
    if shape == "plane":
        return Vector((rng.uniform(-size, size), rng.uniform(-0.02 * size, 0.02 * size),
                       rng.uniform(-size * 0.56, size * 0.56)))
    # helix
    t = (i + rng.random()) / count
    ang = t * 1.6 * 2.0 * math.pi
    rad = size * (0.62 + rng.uniform(-0.12, 0.12))
    return Vector((rad * math.cos(ang), rad * math.sin(ang),
                   (t - 0.5) * 1.8 * size + rng.uniform(-0.08, 0.08) * size))


def _plexus_points(shape, count, size, rng):
    """Stratified random points: rejection sampling keeps a minimum separation so the
    network reads as an even mesh instead of clumps."""
    if shape == "sphere":
        min_sep = 0.9 * size * count ** (-1.0 / 3.0)
    elif shape == "box":
        min_sep = 0.95 * size * count ** (-1.0 / 3.0)
    elif shape == "plane":
        min_sep = 0.9 * size * count ** (-0.5)
    else:
        min_sep = 0.35 * size / count * 6.0
    pts = []
    for i in range(count):
        best = None
        best_d = -1.0
        for _attempt in range(24):
            cand = _plexus_candidate(shape, size, rng, i, count)
            if not pts:
                best = cand
                break
            d = min((cand - p).length for p in pts)
            if d >= min_sep:
                best = cand
                break
            if d > best_d:
                best_d = d
                best = cand
        pts.append(best)
    return pts


def _plexus_edges(points, max_distance, max_links):
    n = len(points)
    kd = kdtree.KDTree(n)
    for i, p in enumerate(points):
        kd.insert(p, i)
    kd.balance()
    edges = set()
    deg = [0] * n
    for i, p in enumerate(points):
        near = sorted((dist, j) for _co, j, dist in kd.find_range(p, max_distance) if j != i)
        for _dist, j in near:
            if deg[i] >= max_links:
                break
            e = (i, j) if i < j else (j, i)
            if e not in edges:
                edges.add(e)
                deg[i] += 1
                deg[j] += 1
    # no lonely nodes: every isolated node gets one edge to its nearest neighbour
    for i in range(n):
        if deg[i] == 0 and n > 1:
            _co, j, _d = kd.find_n(points[i], 2)[1]
            e = (i, j) if i < j else (j, i)
            if e not in edges:
                edges.add(e)
                deg[i] += 1
                deg[j] += 1
    return sorted(edges)


@core.register(
    "plexus",
    group="networks",
    summary="Plexus-style proximity network: scattered nodes, KDTree nearest-neighbour edges, "
            "neon tubes, instanced nodes and pulses travelling along the edges.",
    params=_PLEXUS_PARAMS,
    example={"count": 90, "shape": "sphere", "max_distance": 0.95, "max_links": 3,
             "color_a": "#27e0ff", "color_b": "#ff3bd4"},
    notes="AE Plexus replacement. Points + edges are generated once in Python (deterministic KDTree); "
          "Geometry Nodes (Mesh to Curve -> Curve to Mesh, Instance on Points, Trim Curve + Scene Time) "
          "does the tubes, nodes and pulses, so playback is light and nothing is baked per frame. "
          "max_distance is in metres; keep count * max_links below ~800 edges for clean frames.",
)
def op_plexus(rt, count=90, shape="sphere", size=2.2, max_distance=0.95, max_links=3,
              node_size=0.05, line_width=0.012, color_a="#27e0ff", color_b="#ff3bd4", glow=4.0,
              pulse_speed=0.35, pulse_length=0.22, pulse_width=2.2, pulse_strength=1.2, seed=0):
    col = "Plexus"
    _clear_collection(rt, col)
    rng = rt.rng("plexus:%d" % int(seed))

    points = _plexus_points(shape, count, size, rng)
    edges = _plexus_edges(points, max_distance, max_links)

    ca = rt.color(color_a)
    cb = rt.color(color_b)
    axis = (0.45, 0.15, 0.88)
    axis_len = math.sqrt(sum(a * a for a in axis))
    axis = tuple(a / axis_len for a in axis)

    mat_edge = _emission_material("Plexus_Edge", ca, glow * 0.2, color_b=cb, axis=axis, span=size * 1.05)
    mat_node = _emission_material("Plexus_Node", ca, glow * 0.38, color_b=cb, axis=axis, span=size * 1.05)
    mat_pulse = _emission_material("Plexus_Pulse", _lighten(cb, 0.16), glow * pulse_strength)

    obj = _mesh_object(rt, col, "Plexus_Network", points, edges)

    ng = _new_group("Plexus_GN", float_inputs=[
        ("line_width", line_width),
        ("node_size", node_size),
        ("pulse_speed", pulse_speed),
        ("pulse_length", pulse_length),
        ("pulse_width", pulse_width),
    ])
    nodes, links = ng.nodes, ng.links
    gin = nodes.new("NodeGroupInput")
    gout = nodes.new("NodeGroupOutput")
    gin.location = (-1300, 0)
    gout.location = (1100, 0)

    m2c = nodes.new("GeometryNodeMeshToCurve")
    m2c.location = (-1000, 60)
    links.new(gin.outputs["Geometry"], m2c.inputs["Mesh"])

    base = _tube_branch(ng, m2c.outputs[0], gin.outputs["line_width"], mat_edge, resolution=4)
    pulse_radius = _math(ng, "MULTIPLY", gin.outputs["line_width"], gin.outputs["pulse_width"])
    pulse = _pulse_branch(ng, m2c.outputs[0], gin, radius_socket=pulse_radius, material=mat_pulse,
                          seed=7, pulse_length_socket="pulse_length", pulse_speed_socket="pulse_speed")
    nodes_geo = _node_points_branch(ng, gin.outputs["Geometry"], gin.outputs["node_size"], mat_node)

    join = nodes.new("GeometryNodeJoinGeometry")
    join.location = (800, 0)
    for sock in (base, pulse, nodes_geo):
        links.new(sock, join.inputs[0])
    links.new(join.outputs[0], gout.inputs[0])

    _add_gn(obj, ng)

    azim = {"sphere": 12.0, "box": 18.0, "plane": 0.0, "helix": 22.0}.get(shape, 10.0)
    _ensure_world_and_camera(rt, points, elev=7.0, azim=azim, lens=50.0, margin=1.07)

    return {
        "objects": 1,
        "collection": col,
        "shape": shape,
        "nodes": len(points),
        "edges": len(edges),
        "pulses": len(edges),
    }


# ---------------------------------------------------------------------------
# connector
# ---------------------------------------------------------------------------

_CONNECTOR_PARAMS = {
    "cols": {"type": "int", "default": 9, "min": 2, "max": 40, "desc": "node columns"},
    "rows": {"type": "int", "default": 6, "min": 2, "max": 40, "desc": "node rows"},
    "spacing": {"type": "float", "default": 0.95, "min": 0.1, "max": 10.0, "desc": "grid pitch in metres"},
    "tilt": {"type": "float", "default": 18.0, "min": -80.0, "max": 80.0,
             "desc": "tilt of the array around X in degrees (top edge leans away)"},
    "yaw": {"type": "float", "default": 0.0, "min": -80.0, "max": 80.0,
            "desc": "yaw of the array around Z in degrees"},
    "style": {"type": "enum", "choices": ["circuit", "direct"], "default": "circuit",
              "desc": "circuit = orthogonal/45-degree routed traces, direct = straight lines"},
    "links": {"type": "int", "default": 34, "min": 0, "max": 400, "desc": "number of connections"},
    "reach": {"type": "int", "default": 2, "min": 1, "max": 12,
              "desc": "max node hops (Chebyshev) a link may span"},
    "show_nodes": {"type": "bool", "default": True, "desc": "draw instanced node pads"},
    "node_size": {"type": "float", "default": 0.085, "min": 0.0, "max": 1.0, "desc": "node pad radius"},
    "line_width": {"type": "float", "default": 0.022, "min": 0.001, "max": 0.3, "desc": "trace tube radius"},
    "fillet": {"type": "float", "default": 0.16, "min": 0.0, "max": 1.0,
               "desc": "corner rounding radius of circuit traces (metres)"},
    "color": {"type": "color", "default": "#35e6ff", "desc": "trace / node colour"},
    "pulse_color": {"type": "color", "default": "#ff58d8", "desc": "pulse colour"},
    "glow": {"type": "float", "default": 1.45, "min": 0.0, "max": 40.0, "desc": "trace emission strength"},
    "pulse_speed": {"type": "float", "default": 0.5, "min": 0.0, "max": 10.0,
                    "desc": "pulse travel speed in path lengths per second"},
    "pulse_length": {"type": "float", "default": 0.2, "min": 0.02, "max": 1.0,
                     "desc": "pulse length as a fraction of the path"},
    "pulse_width": {"type": "float", "default": 2.0, "min": 0.5, "max": 8.0,
                    "desc": "pulse tube radius as a multiple of line_width"},
    "pulse_strength": {"type": "float", "default": 3.4, "min": 0.0, "max": 10.0,
                       "desc": "pulse emission as a multiple of glow"},
    "seed": {"type": "int", "default": 0, "desc": "local seed"},
}


def _circuit_path(rng, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    adx, ady = abs(dx), abs(dy)
    sx = 1.0 if dx >= 0 else -1.0
    sy = 1.0 if dy >= 0 else -1.0
    if adx < 1e-6 or ady < 1e-6:
        return [a, b]
    pat = rng.choice(["z", "z", "diag_h", "diag_v", "l"])
    if pat == "diag_h" and adx > ady + 1e-6:
        lead = rng.uniform(0.1, 0.45) * (adx - ady)
        x1 = ax + sx * lead
        x2 = x1 + sx * ady
        pts = [a, (x1, ay), (x2, by), b]
    elif pat == "diag_v" and ady > adx + 1e-6:
        lead = rng.uniform(0.1, 0.45) * (ady - adx)
        y1 = ay + sy * lead
        y2 = y1 + sy * adx
        pts = [a, (ax, y1), (bx, y2), b]
    elif pat == "l":
        pts = [a, (bx, ay), b] if rng.random() < 0.5 else [a, (ax, by), b]
    elif adx >= ady:
        mx = ax + dx * rng.uniform(0.3, 0.7)
        pts = [a, (mx, ay), (mx, by), b]
    else:
        my = ay + dy * rng.uniform(0.3, 0.7)
        pts = [a, (ax, my), (bx, my), b]
    out = [pts[0]]
    for p in pts[1:]:
        if abs(p[0] - out[-1][0]) > 1e-6 or abs(p[1] - out[-1][1]) > 1e-6:
            out.append(p)
    return out


def _connector_routes(rng, nodes2d, cols, rows, links, reach, style):
    n = cols * rows
    used = set()
    touched = set()
    routes = []
    attempts = 0
    while len(routes) < links and attempts < max(links * 50, 100):
        attempts += 1
        free = [k for k in range(n) if k not in touched]
        a = rng.choice(free) if free and rng.random() < 0.65 else rng.randrange(n)
        ca, ra = a % cols, a // cols
        cands = []
        for dr in range(-reach, reach + 1):
            for dc in range(-reach, reach + 1):
                if dr == 0 and dc == 0:
                    continue
                if max(abs(dc), abs(dr)) > reach:
                    continue
                c2, r2 = ca + dc, ra + dr
                if 0 <= c2 < cols and 0 <= r2 < rows:
                    cands.append(r2 * cols + c2)
        if not cands:
            continue
        b = rng.choice(cands)
        key = (a, b) if a < b else (b, a)
        if key in used:
            continue
        used.add(key)
        touched.add(a)
        touched.add(b)
        path = [nodes2d[a], nodes2d[b]] if style == "direct" else _circuit_path(rng, nodes2d[a], nodes2d[b])
        routes.append((a, b, path))
    return routes


def _grid_world(x, y, tilt_deg, yaw_deg):
    t = math.radians(tilt_deg)
    yw = math.radians(yaw_deg)
    yy = y * math.cos(t)
    zz = y * math.sin(t)
    xx = x * math.cos(yw) - yy * math.sin(yw)
    y2 = x * math.sin(yw) + yy * math.cos(yw)
    return Vector((xx, y2, zz))


@core.register(
    "connector",
    group="networks",
    summary="Array node connector (Dojo Array / circuitFX style): cols x rows node grid with "
            "circuit-routed or direct links and glowing pulses growing along every path.",
    params=_CONNECTOR_PARAMS,
    example={"cols": 9, "rows": 6, "links": 34, "style": "circuit", "tilt": 18,
             "color": "#35e6ff", "pulse_color": "#ff58d8"},
    notes="AE Dojo Array Connector / circuitFX replacement. Routes are baked as edge polylines once; "
          "Geometry Nodes (Mesh to Curve -> Fillet Curve -> Curve to Mesh, Instance on Points, "
          "Trim Curve + Scene Time) handles rounded tubes, node pads and pulses without per-frame baking. "
          "style='circuit' uses right-angle + 45-degree segments with rounded corners; style='direct' uses "
          "straight lines. Traces may cross each other like PCB routing.",
)
def op_connector(rt, cols=9, rows=6, spacing=0.95, tilt=18.0, yaw=0.0, style="circuit", links=34,
                 reach=2, show_nodes=True, node_size=0.085, line_width=0.022, fillet=0.16,
                 color="#35e6ff", pulse_color="#ff58d8", glow=1.45, pulse_speed=0.5,
                 pulse_length=0.2, pulse_width=2.0, pulse_strength=3.4, seed=0):
    col = "Connector"
    _clear_collection(rt, col)
    rng = rt.rng("connector:%d" % int(seed))

    half_w = (cols - 1) * spacing * 0.5
    half_h = (rows - 1) * spacing * 0.5

    def world_xy(x, y):
        return _grid_world(x, y, tilt, yaw)

    nodes2d = []
    for r in range(rows):
        for c in range(cols):
            nodes2d.append(((c - (cols - 1) * 0.5) * spacing, (r - (rows - 1) * 0.5) * spacing))

    routes = _connector_routes(rng, nodes2d, cols, rows, links, reach, style)

    verts = []
    edges = []
    for _a, _b, path in routes:
        start = len(verts)
        for (x, y) in path:
            verts.append(world_xy(x, y))
        for k in range(start, len(verts) - 1):
            edges.append((k, k + 1))

    base = rt.color(color)
    pulse = rt.color(pulse_color)
    span = max(half_w, 0.5)
    mat_trace = _emission_material("Connector_Trace", base, glow, color_b=_lighten(base, 0.2),
                                   axis=(1.0, 0.0, 0.0), span=span)
    mat_pulse = _emission_material("Connector_Pulse", _lighten(pulse, 0.12), glow * pulse_strength)
    mat_node = _emission_material("Connector_Node", _lighten(base, 0.28), glow * 1.5)

    objects = 0
    if edges:
        trace_obj = _mesh_object(rt, col, "Connector_Traces", verts, edges)
        ng = _new_group("Connector_GN", float_inputs=[
            ("line_width", line_width),
            ("pulse_speed", pulse_speed),
            ("pulse_length", pulse_length),
            ("pulse_width", pulse_width),
            ("fillet", fillet),
        ])
        nodes, links_n = ng.nodes, ng.links
        gin = nodes.new("NodeGroupInput")
        gout = nodes.new("NodeGroupOutput")
        gin.location = (-1400, 0)
        gout.location = (1100, 0)

        m2c = nodes.new("GeometryNodeMeshToCurve")
        links_n.new(gin.outputs["Geometry"], m2c.inputs["Mesh"])

        fil = nodes.new("GeometryNodeFilletCurve")
        fil.inputs["Mode"].default_value = "Poly"
        fil.inputs["Limit Radius"].default_value = True
        fil.inputs["Count"].default_value = 4
        links_n.new(m2c.outputs[0], fil.inputs["Curve"])
        links_n.new(gin.outputs["fillet"], fil.inputs["Radius"])

        base_geo = _tube_branch(ng, fil.outputs[0], gin.outputs["line_width"], mat_trace, resolution=4)
        pulse_radius = _math(ng, "MULTIPLY", gin.outputs["line_width"], gin.outputs["pulse_width"])
        pulse_geo = _pulse_branch(ng, fil.outputs[0], gin, radius_socket=pulse_radius, material=mat_pulse,
                                  seed=11, pulse_length_socket="pulse_length",
                                  pulse_speed_socket="pulse_speed", random_direction=(style == "circuit"))
        join = nodes.new("GeometryNodeJoinGeometry")
        links_n.new(base_geo, join.inputs[0])
        links_n.new(pulse_geo, join.inputs[0])
        links_n.new(join.outputs[0], gout.inputs[0])
        _add_gn(trace_obj, ng)
        objects += 1

    if show_nodes and node_size > 0.0:
        node_verts = [world_xy(x, y) for (x, y) in nodes2d]
        node_obj = _mesh_object(rt, col, "Connector_Nodes", node_verts, [])
        ngn = _new_group("Connector_Nodes_GN", float_inputs=[("node_size", node_size)])
        n_nodes, n_links = ngn.nodes, ngn.links
        ngin = n_nodes.new("NodeGroupInput")
        ngout = n_nodes.new("NodeGroupOutput")
        geo = _node_points_branch(ngn, ngin.outputs["Geometry"], ngin.outputs["node_size"], mat_node,
                                  subdivisions=2)
        n_links.new(geo, ngout.inputs[0])
        _add_gn(node_obj, ngn)
        objects += 1

    pad = node_size if show_nodes else 0.0
    corners = [world_xy(sx * (half_w + pad), sy * (half_h + pad))
               for sx in (-1.0, 1.0) for sy in (-1.0, 1.0)]
    _ensure_world_and_camera(rt, corners, elev=8.0, azim=0.0, lens=50.0, margin=1.07)

    return {
        "objects": objects,
        "collection": col,
        "style": style,
        "nodes": cols * rows,
        "links": len(routes),
        "segments": len(edges),
    }
