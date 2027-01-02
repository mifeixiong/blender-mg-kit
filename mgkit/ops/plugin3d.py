"""Plugin-3D workstream — Trapcode Suite style 3D motion-graphics generators.

Ops (all headless-safe, deterministic, idempotent, namespaced under MG3D_*):
  form_field    Trapcode Form     — particle sculpture (torus/sphere/grid/helix/text) with morph + turbulence
  mir_surface   Trapcode Mir      — glowing wireframe/solid noise-wave terrain (GN displacement + Wireframe)
  tao_ribbon    Trapcode Tao      — glowing 3D ribbons/tubes along helix/spiral/wave/circle paths with reveal
  echospace     Trapcode Echospace— N trailing copies along line/arc/spiral with incremental spin + colour fade
  lux_beams     Trapcode Lux      — N volumetric light cones from a rig with additive/blended emission
  horizon_grid  Trapcode Horizon  — retro perspective grid floor + gradient sky + striped synthwave sun

Animation is driven by Geometry Nodes Scene Time (form_field, mir_surface) or F-Curve keyframes
(tao_ribbon, echospace, lux_beams, horizon_grid), so every op stays deterministic and loops cleanly.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

from mgkit import core

TAU = math.tau
PHI = 0.6180339887498949


# ---------------------------------------------------------------------------
# generic helpers
# ---------------------------------------------------------------------------


def _blended(mat):
    for attr, value in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
        if hasattr(mat, attr):
            try:
                setattr(mat, attr, value)
            except Exception:
                pass
    try:
        mat.use_backface_culling = False
    except Exception:
        pass
    return mat


def _purge(prefix):
    """Remove everything this op created before (idempotent reruns)."""
    for ob in [o for o in bpy.data.objects if o.name.startswith(prefix)]:
        data = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll_name in ("node_groups", "meshes", "curves", "materials"):
        coll = getattr(bpy.data, coll_name)
        for item in [x for x in coll if x.name.startswith(prefix) and x.users == 0]:
            try:
                coll.remove(item)
            except Exception:
                pass


def _new_mat(name):
    old = bpy.data.materials.get(name)
    if old is not None:
        bpy.data.materials.remove(old)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return mat, nt


def _fcurves_of(idblock):
    ad = getattr(idblock, "animation_data", None)
    if ad is None or ad.action is None:
        return []
    act = ad.action
    slot = getattr(ad, "action_slot", None)
    out = []
    if hasattr(act, "layers"):
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    if slot is None or bag.slot == slot:
                        out.extend(bag.fcurves)
    elif hasattr(act, "fcurves"):
        out.extend(act.fcurves)
    return out


def _set_interp(idblock, data_path, interp="LINEAR"):
    for fc in _fcurves_of(idblock):
        if data_path is not None and fc.data_path != data_path:
            continue
        for kp in fc.keyframe_points:
            kp.interpolation = interp


def _insert_keys(idblock, data_path, frames, values, index=None, interp=None):
    for f, v in zip(frames, values):
        if index is None:
            setattr(idblock, data_path, v)
            idblock.keyframe_insert(data_path=data_path, frame=f)
        else:
            prop = getattr(idblock, data_path)
            prop[index] = v
            idblock.keyframe_insert(data_path=data_path, index=index, frame=f)
    if interp:
        _set_interp(idblock, data_path, interp)


def _lerp_rgba(a, b, t):
    return tuple(a[i] * (1.0 - t) + b[i] * t for i in range(3)) + (1.0,)


def _scale_rgb(c, k):
    return (c[0] * k, c[1] * k, c[2] * k, 1.0)


def _scene_span(rt):
    scene = rt.scene
    fps = float(scene.render.fps or 25)
    if fps <= 0:
        fps = 25.0
    f0, f1 = int(scene.frame_start), int(scene.frame_end)
    if f1 <= f0:
        f1 = f0 + 1
    return f0, f1, fps, (f1 - f0) / fps


def _auto_camera(rt, location, target, lens):
    """Create / frame the scene camera only when the scene has none (other ops keep theirs)."""
    if rt.scene.camera is not None:
        return rt.scene.camera
    cam = rt.get_camera()
    cam.location = Vector(location)
    rt.look_at(cam, target)
    cam.data.lens = float(lens)
    cam.data.clip_end = 500.0
    return cam


def _mesh_obj(rt, col_name, name, verts, faces, mat=None):
    me = bpy.data.meshes.new(name + "_Mesh")
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.update()
    ob = bpy.data.objects.new(name, me)
    rt.collection(col_name).objects.link(ob)
    if mat is not None:
        me.materials.append(mat)
    return ob


# ---------------------------------------------------------------------------
# material helpers
# ---------------------------------------------------------------------------


def _attr_ramp(nt, attr_name, color_a, color_b):
    a = nt.nodes.new("ShaderNodeAttribute")
    a.attribute_type = "GEOMETRY"
    a.attribute_name = attr_name
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = color_a
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = color_b
    nt.links.new(a.outputs["Fac"], ramp.inputs["Fac"])
    return ramp.outputs["Color"]


def _axis_ramp(nt, axis, lo, hi, color_a, color_b):
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    nt.links.new(sep.outputs["XYZ".index(axis)], mr.inputs["Value"])
    mr.inputs["From Min"].default_value = float(lo)
    mr.inputs["From Max"].default_value = float(hi)
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = color_a
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = color_b
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    return ramp.outputs["Color"], mr.outputs["Result"]


def _emit_mat(name, color_a, color_b=None, strength=4.0, *, alpha=1.0, additive=False,
              attr=None, axis=None, lo=0.0, hi=1.0):
    """Emission material. Gradient source: per-point attribute ('attr') or object axis ('axis').
    additive=True builds Emission + Transparent (Add Shader); alpha<1 builds a blended Mix Shader."""
    mat, nt = _new_mat(name)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = float(strength)
    em.inputs["Color"].default_value = color_a
    if color_b is not None:
        if attr:
            nt.links.new(_attr_ramp(nt, attr, color_a, color_b), em.inputs["Color"])
        elif axis:
            col, _ = _axis_ramp(nt, axis, lo, hi, color_a, color_b)
            nt.links.new(col, em.inputs["Color"])
    if additive:
        em.inputs["Strength"].default_value = float(strength) * float(alpha)
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        add = nt.nodes.new("ShaderNodeAddShader")
        nt.links.new(em.outputs[0], add.inputs[0])
        nt.links.new(tr.outputs[0], add.inputs[1])
        nt.links.new(add.outputs[0], out.inputs["Surface"])
        _blended(mat)
    elif alpha < 0.999:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs[0].default_value = float(alpha)
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        _blended(mat)
    else:
        nt.links.new(em.outputs[0], out.inputs["Surface"])
    return mat


def _principled_ramp(name, color_a, color_b, strength, *, axis="Z", lo=-1.0, hi=1.0,
                     metallic=0.55, roughness=0.22, coat=0.4):
    mat, nt = _new_mat(name)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = float(metallic)
    bsdf.inputs["Roughness"].default_value = float(roughness)
    if bsdf.inputs.get("Coat Weight") is not None:
        bsdf.inputs["Coat Weight"].default_value = float(coat)
    col, _ = _axis_ramp(nt, axis, lo, hi, color_a, color_b)
    nt.links.new(col, bsdf.inputs["Base Color"])
    if bsdf.inputs.get("Emission Color") is not None:
        nt.links.new(col, bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = float(strength)
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    mat.diffuse_color = color_a
    return mat


def _world_ramp(rt, stops, strength=1.0):
    """Vertical screen-space world gradient driven by Window Y (0 = bottom, 1 = top).

    Window coordinates are stable in Nemo's decor sky copy (its direction-rotation helper only touches
    Generated/Normal/Object outputs), so the horizon gradient stays put while the camera bobs.
    """
    w = rt.world("#000000", strength)
    nt = w.node_tree
    for n in list(nt.nodes):
        if n.name.startswith("MG3D_"):
            nt.nodes.remove(n)
    bg = nt.nodes.get("Background")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.name = "MG3D_TC"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.name = "MG3D_Sep"
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.name = "MG3D_Map"
    mr.clamp = True
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.name = "MG3D_Ramp"
    ramp.color_ramp.interpolation = "EASE"
    nt.links.new(tc.outputs["Window"], sep.inputs[0])
    nt.links.new(sep.outputs["Y"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    els = ramp.color_ramp.elements
    while len(els) > 2:
        els.remove(els[-1])
    els[0].position = float(stops[0][0])
    els[0].color = stops[0][1]
    els[1].position = float(stops[1][0])
    els[1].color = stops[1][1]
    for pos, col in stops[2:]:
        e = els.new(float(pos))
        e.color = col
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = float(strength)
    return w


# ---------------------------------------------------------------------------
# geometry-nodes builder
# ---------------------------------------------------------------------------


class _GN:
    def __init__(self, name):
        old = bpy.data.node_groups.get(name)
        if old is not None:
            bpy.data.node_groups.remove(old)
        self.ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
        self.nodes = self.ng.nodes
        self.links = self.ng.links
        self.ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        self.ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        self.out = self.nodes.new("NodeGroupOutput")
        self.inp = self.nodes.new("NodeGroupInput")
        self._x = -1500

    def node(self, bl_idname, **props):
        n = self.nodes.new(bl_idname)
        for k, v in props.items():
            setattr(n, k, v)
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
        n = self.node("ShaderNodeMath", operation=op, use_clamp=bool(clamp))
        for i, v in enumerate((a, b, c)):
            if v is not None:
                self.set(n, i, v)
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

    def rand(self, idx, seed, lo=0.0, hi=1.0):
        n = self.node("FunctionNodeRandomValue", data_type="FLOAT")
        self.set(n, "Min", float(lo))
        self.set(n, "Max", float(hi))
        self.set(n, "ID", idx)
        self.set(n, "Seed", int(seed) % 2147483647)
        return n.outputs[0]

    def named(self, name, dtype="FLOAT"):
        n = self.node("GeometryNodeInputNamedAttribute", data_type=dtype)
        n.inputs["Name"].default_value = name
        return n.outputs["Attribute"]

    def noise4d(self, vec, w, scale=1.0, detail=2.0, roughness=0.5):
        n = self.node("ShaderNodeTexNoise", noise_dimensions="4D")
        self.set(n, "Vector", vec)
        self.set(n, "W", w)
        self.set(n, "Scale", scale)
        self.set(n, "Detail", detail)
        self.set(n, "Roughness", roughness)
        return n.outputs["Color"]

    def store(self, geo, name, value, dtype="FLOAT", domain="POINT"):
        n = self.node("GeometryNodeStoreNamedAttribute", data_type=dtype, domain=domain)
        self.set(n, "Geometry", geo)
        n.inputs["Name"].default_value = name
        self.set(n, "Value", value)
        return n.outputs[0]

    def finish(self, geo):
        self.links.new(geo, self.out.inputs[0])
        return self.ng


# ---------------------------------------------------------------------------
# 1) form_field — Trapcode Form style particle sculpture
# ---------------------------------------------------------------------------


def _text_points(text, count, rng):
    """Sample area-weighted points on the triangulated surface of a text curve."""
    name = "MG3D_TmpText"
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    old_cu = bpy.data.curves.get(name)
    if old_cu is not None and old_cu.users == 0:
        bpy.data.curves.remove(old_cu)
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = text or "FORM"
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.size = 1.0
    cu.extrude = 0.0
    cu.resolution_u = 3
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ev = ob.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev, depsgraph=dg)
    me.calc_loop_triangles()
    verts = [v.co.copy() for v in me.vertices]
    tris = []
    total = 0.0
    for tri in me.loop_triangles:
        a = float(tri.area)
        if a <= 1e-10:
            continue
        total += a
        tris.append((tri.vertices[0], tri.vertices[1], tri.vertices[2], total))
    pts = []
    if tris and total > 0.0:
        import bisect
        cumulative = [t[3] for t in tris]
        for _ in range(count):
            k = bisect.bisect_left(cumulative, rng.random() * total)
            k = min(k, len(tris) - 1)
            i0, i1, i2, _ = tris[k]
            r1, r2 = rng.random(), rng.random()
            if r1 + r2 > 1.0:
                r1, r2 = 1.0 - r1, 1.0 - r2
            v0, v1, v2 = verts[i0], verts[i1], verts[i2]
            pts.append((v0.x + r1 * (v1.x - v0.x) + r2 * (v2.x - v0.x),
                        v0.y + r1 * (v1.y - v0.y) + r2 * (v2.y - v0.y)))
    bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.curves.remove(cu)
    bpy.data.meshes.remove(me)
    return pts


def _shape_points(shape, count, radius, rng, text="FORM"):
    pts = []
    if shape == "torus":
        R, r = radius, radius * 0.25
        for i in range(count):
            u = TAU * ((i * PHI) % 1.0) + rng.uniform(-0.02, 0.02)
            v = TAU * ((i * 0.7548776662) % 1.0) + rng.uniform(-0.02, 0.02)
            rr = R + r * math.cos(v)
            pts.append((rr * math.cos(u), rr * math.sin(u), r * math.sin(v)))
    elif shape == "sphere":
        for i in range(count):
            z = 1.0 - 2.0 * (i + 0.5) / count
            rad = math.sqrt(max(0.0, 1.0 - z * z))
            th = i * PHI * TAU
            pts.append((radius * rad * math.cos(th), radius * rad * math.sin(th), radius * z))
    elif shape == "grid":
        n = max(2, int(round(count ** (1.0 / 3.0))))
        for i in range(count):
            j = i % (n * n * n)
            ix, iy, iz = j % n, (j // n) % n, j // (n * n)
            pts.append((((ix + 0.5) / n - 0.5) * 2.0 * radius,
                        ((iy + 0.5) / n - 0.5) * 2.0 * radius,
                        ((iz + 0.5) / n - 0.5) * 2.0 * radius))
    elif shape == "helix":
        strands, turns = 3, 2.4
        per = max(count // strands, 1)
        for i in range(count):
            s = i % strands
            u = min((i // strands) / per, 1.0)
            th = u * TAU * turns + s * TAU / strands
            jr = 1.0 + rng.uniform(-0.02, 0.02)
            pts.append((radius * jr * math.cos(th), radius * jr * math.sin(th),
                        (u - 0.5) * radius * 2.1))
    else:  # text
        raw = _text_points(text, count, rng)
        if not raw:
            return _shape_points("torus", count, radius, rng)
        xs = [p[0] for p in raw]
        ys = [p[1] for p in raw]
        cx = 0.5 * (min(xs) + max(xs))
        cy = 0.5 * (min(ys) + max(ys))
        span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
        s = (2.0 * radius) / span
        for x, y in raw:
            pts.append(((x - cx) * s, rng.uniform(-0.015, 0.015) * radius, (y - cy) * s))
    return pts


_FORM_SECONDARY = {"torus": "sphere", "sphere": "torus", "grid": "sphere",
                  "helix": "torus", "text": "sphere"}


@core.register(
    "form_field",
    group="plugin3d",
    summary="Trapcode Form style 3D particle sculpture: count particles arranged as torus/sphere/grid/helix/text, with Scene-Time rotation, morph toward a second shape, 4D-noise turbulence and colour ramp.",
    params={
        "shape": {"type": "enum", "choices": ["torus", "sphere", "grid", "helix", "text"], "default": "torus",
                  "desc": "target form the particles assemble into"},
        "count": {"type": "int", "default": 6000, "min": 100, "max": 30000, "desc": "number of particles"},
        "size": {"type": "float", "default": 0.02, "min": 0.004, "max": 0.4, "desc": "particle radius (m)"},
        "radius": {"type": "float", "default": 2.2, "min": 0.3, "max": 12.0, "desc": "overall form radius / half-size (m)"},
        "turbulence": {"type": "float", "default": 0.35, "min": 0.0, "max": 4.0, "desc": "4D noise displacement amplitude (m)"},
        "frequency": {"type": "float", "default": 0.55, "min": 0.05, "max": 6.0, "desc": "noise spatial frequency"},
        "speed": {"type": "float", "default": 1.0, "min": 0.0, "max": 10.0, "desc": "global motion rate multiplier (rotation + morph + noise)"},
        "morph": {"type": "float", "default": 0.35, "min": 0.0, "max": 1.0,
                  "desc": "0 = static form, 1 = particles fully pulse between the form and its secondary shape"},
        "color_a": {"type": "color", "default": "#22d3ee", "desc": "gradient colour A (low mg_t)"},
        "color_b": {"type": "color", "default": "#ff4fd8", "desc": "gradient colour B (high mg_t)"},
        "emission": {"type": "float", "default": 1.6, "min": 0.05, "max": 20.0, "desc": "particle emission strength (AgX: ~1-2 is already bright; overlap adds up)"},
        "tilt": {"type": "float", "default": 58.0, "min": 0.0, "max": 180.0, "desc": "initial X tilt of the form in degrees so rings/lattices face the camera (ignored for text)"},
        "text": {"type": "str", "default": "FORM", "desc": "text used when shape='text' (built-in font)"},
        "seed": {"type": "int", "default": 0, "desc": "local seed"},
    },
    example={"shape": "torus", "count": 4200, "size": 0.02, "radius": 2.2, "morph": 0.4, "speed": 1.0, "tilt": 58},
    notes=(
        "AE origin: Trapcode Form. Points are a vertex-only mesh (torus/sphere/lattice/helix or area-weighted "
        "samples of the text mesh) displaced in Geometry Nodes with Scene Time: whole-cloud Z rotation, "
        "per-particle morph toward a secondary shape (mg_b / mg_ph attributes), and 4D noise turbulence. "
        "Core + low-alpha halo icospheres are instanced and realized so the per-particle 'mg_t' attribute "
        "drives a two-colour emission ramp. Text uses Blender's built-in font (no google_font)."
    ),
)
def op_form_field(rt, shape="torus", count=6000, size=0.02, radius=2.2, turbulence=0.35,
                  frequency=0.55, speed=1.0, morph=0.35, color_a="#22d3ee", color_b="#ff4fd8",
                  emission=1.6, text="FORM", tilt=58.0, seed=0):
    prefix = "MG3D_Form"
    _purge(prefix)
    col = rt.collection("MG3D_Form")
    rng = rt.rng("form_field:%d" % int(seed))
    ca = rt.color(color_a)
    cb = rt.color(color_b)

    base = _shape_points(shape, count, radius, rng, text)
    if shape != "text" and tilt:
        ta = math.radians(tilt)
        ct_, st_ = math.cos(ta), math.sin(ta)
        base = [(x, y * ct_ - z * st_, y * st_ + z * ct_) for (x, y, z) in base]
    sec = _shape_points(_FORM_SECONDARY.get(shape, "sphere"), count, radius * 0.92, rng, "FORM")
    phases = [rng.uniform(0.0, TAU) for _ in range(count)]

    me = bpy.data.meshes.new("MG3D_Form_Base")
    me.from_pydata(base, [], [])
    me.update()
    attr_b = me.attributes.new(name="mg_b", type="FLOAT_VECTOR", domain="POINT")
    attr_b.data.foreach_set("vector", [c for p in sec for c in p])
    attr_ph = me.attributes.new(name="mg_ph", type="FLOAT", domain="POINT")
    attr_ph.data.foreach_set("value", phases)
    ob = bpy.data.objects.new("MG3D_Form_Particles", me)
    col.objects.link(ob)

    mat_core = _emit_mat("MG3D_Form_Core", ca, cb, emission, attr="mg_t")
    mat_halo = _emit_mat("MG3D_Form_Halo", ca, cb, 2.0, alpha=0.045, additive=True, attr="mg_t")

    g = _GN("MG3D_Form_GN")
    t = g.node("GeometryNodeInputSceneTime").outputs["Seconds"]
    pos = g.node("GeometryNodeInputPosition").outputs[0]
    rot = g.node("ShaderNodeVectorRotate", rotation_type="Z_AXIS")
    g.set(rot, "Vector", pos)
    g.set(rot, "Angle", g.math("MULTIPLY", t, speed * 0.32))
    p = rot.outputs[0]
    if morph > 0.0:
        bvec = g.named("mg_b", "FLOAT_VECTOR")
        ph = g.named("mg_ph", "FLOAT")
        f = g.math("MULTIPLY", g.math("ADD", 0.5, g.math("MULTIPLY", g.math("COSINE",
                  g.math("ADD", g.math("MULTIPLY", t, speed * 1.3), ph)), -0.5)), morph)
        p = g.vmath("ADD", p, g.vmath("SCALE", g.vmath("SUBTRACT", bvec, p), scale=f))
    nvec = g.vmath("SCALE", p, scale=frequency)
    nw = g.math("ADD", g.math("MULTIPLY", t, speed * 0.55), (seed % 97) * 0.37)
    ncol = g.noise4d(nvec, nw, scale=1.0, detail=2.0, roughness=0.5)
    turb = g.vmath("SCALE", g.vmath("SUBTRACT", ncol, (0.5, 0.5, 0.5)), scale=turbulence * 2.0)
    p = g.vmath("ADD", p, turb)
    sp = g.node("GeometryNodeSetPosition")
    # the modifier's incoming geometry (vertex-only base mesh) is the point source
    g.set(sp, "Geometry", g.inp.outputs[0])
    g.set(sp, "Position", p)

    idx = g.node("GeometryNodeInputIndex").outputs[0]
    rnd = g.rand(idx, int(seed) * 17 + 3)
    px, py, pz = g.sep(p)
    ht = g.math("ADD", g.math("MULTIPLY", pz, 1.0 / (radius * 2.2)), 0.5, clamp=True)
    ct = g.math("ADD", g.math("MULTIPLY", rnd, 0.48), g.math("MULTIPLY", ht, 0.52), clamp=True)
    geo = g.store(sp.outputs[0], "mg_t", ct)

    s = g.math("MULTIPLY", size, g.math("ADD", 0.55, g.math("MULTIPLY", g.rand(idx, int(seed) * 17 + 4), 0.9)))
    subdiv = 2 if count <= 6000 else 1
    ico = g.node("GeometryNodeMeshIcoSphere")
    g.set(ico, "Radius", 1.0)
    g.set(ico, "Subdivisions", subdiv)
    sm = g.node("GeometryNodeSetMaterial")
    g.set(sm, "Geometry", ico.outputs["Mesh"])
    sm.inputs["Material"].default_value = mat_core
    inst = g.node("GeometryNodeInstanceOnPoints")
    g.set(inst, "Points", geo)
    g.set(inst, "Instance", sm.outputs[0])
    g.set(inst, "Scale", s)

    ico2 = g.node("GeometryNodeMeshIcoSphere")
    g.set(ico2, "Radius", 1.0)
    g.set(ico2, "Subdivisions", 2)
    sm2 = g.node("GeometryNodeSetMaterial")
    g.set(sm2, "Geometry", ico2.outputs["Mesh"])
    sm2.inputs["Material"].default_value = mat_halo
    inst2 = g.node("GeometryNodeInstanceOnPoints")
    g.set(inst2, "Points", geo)
    g.set(inst2, "Instance", sm2.outputs[0])
    g.set(inst2, "Scale", g.math("MULTIPLY", s, 3.4))

    join = g.node("GeometryNodeJoinGeometry")
    g.links.new(inst.outputs[0], join.inputs[0])
    g.links.new(inst2.outputs[0], join.inputs[0])
    real = g.node("GeometryNodeRealizeInstances")
    g.set(real, "Geometry", join.outputs[0])
    ng = g.finish(real.outputs[0])

    mod = ob.modifiers.new("MG3D_Form_GN_Mod", "NODES")
    mod.node_group = ng

    rt.world("#04050d", 0.55)
    _auto_camera(rt, (0.6, -17.4, 3.0), (0.0, 0.0, -0.15), 46.0)

    return {"objects": 1, "object": ob.name, "collection": "MG3D_Form", "count": count,
            "shape": shape, "gn": ng.name}


# ---------------------------------------------------------------------------
# 2) mir_surface — Trapcode Mir style glowing wire terrain
# ---------------------------------------------------------------------------


def _mir_gn(name, mat, pattern, size, res, amplitude, frequency, speed, seed):
    g = _GN(name)
    t = g.node("GeometryNodeInputSceneTime").outputs["Seconds"]
    grid = g.node("GeometryNodeMeshGrid")
    g.set(grid, "Size X", float(size))
    g.set(grid, "Size Y", float(size))
    g.set(grid, "Vertices X", int(res))
    g.set(grid, "Vertices Y", int(res))
    pos = g.node("GeometryNodeInputPosition").outputs[0]
    px, py, pz = g.sep(pos)

    nvec = g.xyz(g.math("MULTIPLY", px, frequency), g.math("MULTIPLY", py, frequency), 0.0)
    nw = g.math("ADD", g.math("MULTIPLY", t, speed * 0.9), (seed % 31) * 0.53)
    ncol = g.noise4d(nvec, nw, scale=1.0, detail=2.0, roughness=0.55)
    nx, ny, nz = g.sep(ncol)
    nval = g.math("MULTIPLY", g.math("SUBTRACT", nz, 0.5), 2.0)

    wa = g.math("SINE", g.math("ADD", g.math("MULTIPLY", px, frequency * 2.1), g.math("MULTIPLY", t, speed * 2.0)))
    wb = g.math("COSINE", g.math("ADD", g.math("MULTIPLY", py, frequency * 1.6), g.math("MULTIPLY", t, speed * -1.5)))
    wv = g.math("MULTIPLY", wa, wb)
    wv = g.math("ADD", wv, g.math("MULTIPLY", 0.4, g.math("SINE", g.math("ADD",
              g.math("MULTIPLY", g.math("ADD", px, py), frequency * 1.2), g.math("MULTIPLY", t, speed * 2.7)))))

    d = g.math("SQRT", g.math("ADD", g.math("MULTIPLY", px, px), g.math("MULTIPLY", py, py)))
    rip = g.math("MULTIPLY", g.math("SINE", g.math("SUBTRACT", g.math("MULTIPLY", d, frequency * 3.2),
                                                   g.math("MULTIPLY", t, speed * 2.8))),
                 g.math("EXPONENT", g.math("MULTIPLY", d, -frequency * 0.38)))

    if pattern == "noise":
        pat = nval
    elif pattern == "wave":
        pat = wv
    elif pattern == "ripple":
        pat = rip
    else:
        pat = g.math("ADD", g.math("MULTIPLY", nval, 0.85), g.math("MULTIPLY", wv, 0.6))

    z = g.math("MULTIPLY", pat, amplitude)
    sp = g.node("GeometryNodeSetPosition")
    g.set(sp, "Geometry", grid.outputs["Mesh"])
    g.set(sp, "Position", g.xyz(px, py, z))
    sm = g.node("GeometryNodeSetMaterial")
    g.set(sm, "Geometry", sp.outputs[0])
    sm.inputs["Material"].default_value = mat
    return g.finish(sm.outputs[0])


@core.register(
    "mir_surface",
    group="plugin3d",
    summary="Trapcode Mir style glowing terrain: GN grid displaced by 4D noise / travelling wave / ripple (Scene Time), rendered as an emissive wireframe or glossy solid with a height colour ramp.",
    params={
        "size": {"type": "float", "default": 12.0, "min": 2.0, "max": 40.0, "desc": "terrain footprint (m)"},
        "resolution": {"type": "int", "default": 56, "min": 12, "max": 160, "desc": "grid vertices per side"},
        "amplitude": {"type": "float", "default": 0.9, "min": 0.0, "max": 6.0, "desc": "displacement height (m)"},
        "frequency": {"type": "float", "default": 0.55, "min": 0.05, "max": 5.0, "desc": "noise / wave spatial frequency"},
        "speed": {"type": "float", "default": 0.9, "min": 0.0, "max": 8.0, "desc": "wave travel speed multiplier"},
        "pattern": {"type": "enum", "choices": ["mixed", "noise", "wave", "ripple"], "default": "mixed",
                    "desc": "displacement source: mixed noise+wave, pure noise, wave, or concentric ripple"},
        "wire": {"type": "bool", "default": True, "desc": "True = emissive wireframe grid (+ additive glow wires); False = glossy solid terrain"},
        "color_a": {"type": "color", "default": "#2ee6ff", "desc": "low-elevation colour"},
        "color_b": {"type": "color", "default": "#ff3fd0", "desc": "high-elevation colour"},
        "emission": {"type": "float", "default": 4.0, "min": 0.2, "max": 30.0, "desc": "emission strength (wireframe / solid glow)"},
        "seed": {"type": "int", "default": 0, "desc": "local seed"},
    },
    example={"size": 12.0, "resolution": 56, "amplitude": 0.9, "frequency": 0.55, "speed": 0.9, "wire": True},
    notes=(
        "AE origin: Trapcode Mir. A Geometry Nodes Mesh Grid is displaced in Z by 4D noise and/or travelling "
        "waves driven by Scene Time. With wire=True a Wireframe modifier turns every grid edge into an emissive "
        "tube (height ramp via Object Z); a second, 4x thicker additive copy acts as glow. With wire=False the "
        "same displaced grid is shaded with a glossy Principled material and a height emission ramp. "
        "Camera is auto-framed only when the scene has none."
    ),
)
def op_mir_surface(rt, size=12.0, resolution=56, amplitude=0.9, frequency=0.55, speed=0.9,
                   pattern="mixed", wire=True, color_a="#2ee6ff", color_b="#ff3fd0",
                   emission=4.0, seed=0):
    prefix = "MG3D_Mir"
    _purge(prefix)
    col = rt.collection("MG3D_Mir")
    ca = rt.color(color_a)
    cb = rt.color(color_b)
    lo, hi = -max(amplitude, 0.05), max(amplitude, 0.05)

    base = bpy.data.meshes.new("MG3D_Mir_Base")
    base.from_pydata([(0.0, 0.0, 0.0)], [], [])
    base.update()

    def make_obj(name, ng, mat, wire_thickness=None, additive_glow=False):
        ob = bpy.data.objects.new(name, base)
        col.objects.link(ob)
        mod = ob.modifiers.new(name + "_GN", "NODES")
        mod.node_group = ng
        if wire_thickness is not None:
            wm = ob.modifiers.new(name + "_Wire", "WIREFRAME")
            wm.thickness = float(wire_thickness)
            wm.use_replace = True
            wm.use_even_offset = False
            wm.use_relative_offset = False
            wm.offset = 0.0
            wm.use_boundary = True
        try:
            ob.visible_shadow = False
        except Exception:
            pass
        return ob

    objects = []
    wire_t = max(0.007, size / max(resolution - 1, 1) * 0.13)
    if wire:
        mat_core = _emit_mat("MG3D_Mir_Core", ca, cb, emission, axis="Z", lo=lo, hi=hi)
        ng_core = _mir_gn("MG3D_Mir_GN", mat_core, pattern, size, resolution, amplitude, frequency, speed, seed)
        objects.append(make_obj("MG3D_Mir_Core", ng_core, mat_core, wire_t))

        mat_glow = _emit_mat("MG3D_Mir_Glow", ca, cb, 2.5, alpha=0.05, additive=True, axis="Z", lo=lo, hi=hi)
        ng_glow = _mir_gn("MG3D_Mir_GN_Glow", mat_glow, pattern, size, resolution, amplitude, frequency, speed, seed)
        glow = make_obj("MG3D_Mir_Glow", ng_glow, mat_glow, wire_t * 4.2)
        glow.parent = objects[0]
        objects.append(glow)
    else:
        mat_solid = _principled_ramp("MG3D_Mir_Solid", ca, cb, emission, axis="Z", lo=lo, hi=hi,
                                     metallic=0.55, roughness=0.2, coat=0.5)
        ng_solid = _mir_gn("MG3D_Mir_GN", mat_solid, pattern, size, resolution, amplitude, frequency, speed, seed)
        objects.append(make_obj("MG3D_Mir_Solid", ng_solid, mat_solid))

    if wire:
        rt.world("#03040a", 0.5)
    else:
        rt.world("#050814", 0.5)
        rt.studio_lights(key=1600.0, fill=500.0, rim=900.0)
    _auto_camera(rt, (0.0, -size * 1.60, size * 0.55), (0.0, size * 0.08, -0.2), 40.0)

    return {"objects": len(objects), "object": objects[0].name, "collection": "MG3D_Mir",
            "pattern": pattern, "wire": bool(wire), "resolution": resolution,
            "gn": ng_core.name if wire else ng_solid.name}


# ---------------------------------------------------------------------------
# 3) tao_ribbon — Trapcode Tao + 3D Stroke style glowing ribbons
# ---------------------------------------------------------------------------


def _tao_spline(path, strand, strands, radius, twist):
    pts = []
    n = 150
    if path == "helix":
        turns = 2.6
        ph = TAU * strand / strands
        for k in range(n + 1):
            u = k / n
            th = u * TAU * turns
            rr = radius * (1.0 + 0.10 * math.sin(twist * th * 0.5 + ph))
            pts.append((rr * math.cos(th + ph), rr * math.sin(th + ph), (u - 0.5) * radius * 2.1))
    elif path == "spiral":
        ph = TAU * strand / strands
        for k in range(n + 1):
            u = k / n
            th = u * TAU * 2.2
            rr = radius * (0.12 + 0.88 * u)
            wob = 0.14 * radius * math.sin(twist * th * 0.5 + ph)
            pts.append((rr * math.cos(th + ph * 0.15), wob, rr * math.sin(th + ph * 0.15)))
    elif path == "wave":
        ph = TAU * strand / strands
        for k in range(n + 1):
            u = k / n
            x = (u - 0.5) * radius * 3.4
            y = 0.50 * radius * math.sin(x * 1.15 + ph) + 0.36 * radius * (strand - (strands - 1) * 0.5) * 0.55
            z = 0.50 * radius * math.sin(x * 1.6 + ph * 1.3 + 0.7) + 0.14 * radius * math.sin(x * 3.1 * twist + ph)
            pts.append((x, y, z))
    else:  # circle
        ph = TAU * strand / strands
        rr = radius * (0.86 + 0.16 * strand / max(strands, 1))
        for k in range(n + 1):
            th = TAU * k / n
            pts.append((rr * math.cos(th + ph), 0.16 * radius * math.sin(twist * th + ph), rr * math.sin(th + ph)))
    return pts


def _tao_curve(rt, col, name, splines, bevel, mat, taper, fps, f0, f1, duration, loop, phase=0.0):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.resolution_u = 10
    cu.bevel_depth = float(bevel)
    cu.bevel_resolution = 3
    cu.use_fill_caps = True
    cu.taper_object = taper
    for pts in splines:
        sp = cu.splines.new("NURBS")
        sp.points.add(len(pts) - 1)
        for p, co in zip(sp.points, pts):
            p.co = (float(co[0]), float(co[1]), float(co[2]), 1.0)
        sp.order_u = 4
        sp.use_endpoint_u = True
        sp.resolution_u = 6
    cu.materials.append(mat)
    ob = bpy.data.objects.new(name, cu)
    col.objects.link(ob)

    dur_f = max(1, int(round(duration * fps)))
    keys = []
    if loop:
        cycle = dur_f + 1
        c = 0
        while True:
            s = f0 + int(round(phase * dur_f)) + c * cycle
            if s > f1:
                break
            e = s + dur_f
            if s >= f0:
                keys.append((s, 0.0))
            keys.append((min(e, f1), 1.0))
            if e >= f1:
                break
            c += 1
        if not keys:
            keys = [(f0, 0.0), (min(f0 + dur_f, f1), 1.0)]
    else:
        s = f0 + int(round(phase * dur_f))
        keys = [(s, 0.0), (min(s + dur_f, f1), 1.0)]
        if s + dur_f < f1:
            keys.append((f1, 1.0))
    cu.bevel_factor_start = 0.0
    cu.bevel_factor_end = keys[0][1]
    for f, v in keys:
        cu.bevel_factor_end = float(v)
        cu.keyframe_insert(data_path="bevel_factor_end", frame=int(f))
    _set_interp(cu, "bevel_factor_end", "LINEAR")
    return ob


@core.register(
    "tao_ribbon",
    group="plugin3d",
    summary="Trapcode Tao + 3D Stroke style glowing ribbons: NURBS paths (helix/spiral/wave/circle) with bevel, taper and an animated bevel_factor_end reveal (loopable), multi-strand, twisted, gradient emission + additive glow shell.",
    params={
        "path": {"type": "enum", "choices": ["helix", "spiral", "wave", "circle"], "default": "helix",
                 "desc": "3D path family"},
        "width": {"type": "float", "default": 0.055, "min": 0.005, "max": 0.6, "desc": "ribbon / tube radius (m)"},
        "strands": {"type": "int", "default": 3, "min": 1, "max": 12, "desc": "number of parallel ribbons"},
        "twist": {"type": "float", "default": 1.0, "min": 0.0, "max": 8.0, "desc": "radial twist / undulation amount"},
        "radius": {"type": "float", "default": 2.2, "min": 0.4, "max": 10.0, "desc": "path size (m)"},
        "color_a": {"type": "color", "default": "#7c3aed", "desc": "gradient colour at the start of the axis"},
        "color_b": {"type": "color", "default": "#22e6ff", "desc": "gradient colour at the end of the axis"},
        "glow": {"type": "float", "default": 3.6, "min": 0.1, "max": 30.0, "desc": "emission strength of the ribbon core (AgX: ~3-4 is bright, higher clips to white)"},
        "duration": {"type": "float", "default": 2.0, "min": 0.2, "max": 30.0, "desc": "seconds for one 0→1 reveal"},
        "loop": {"type": "bool", "default": True, "desc": "repeat the reveal for the whole scene range"},
        "speed": {"type": "float", "default": 0.3, "min": 0.0, "max": 4.0, "desc": "whole-ribbon Z rotation in revolutions over the scene"},
        "seed": {"type": "int", "default": 0, "desc": "local seed (reveal stagger)"},
    },
    example={"path": "helix", "width": 0.055, "strands": 3, "twist": 1.0, "duration": 2.0, "loop": True},
    notes=(
        "AE origin: Trapcode Tao / 3D Stroke. Each strand is a NURBS spline on a single 3D curve object with "
        "bevel_depth=width and a Bezier taper object (thin ends, thick middle). Reveal = keyframed "
        "bevel_factor_end 0→1 over 'duration' seconds, looping by a 1-frame reset; a glow copy (bevel 3.2x, "
        "additive low-alpha emission) shares the same taper and reveal. Colour ramp runs along the path's "
        "bounding axis via Object coordinates. Whole-object Z rotation is keyed linearly over the scene."
    ),
)
def op_tao_ribbon(rt, path="helix", width=0.055, strands=3, twist=1.0, radius=2.2,
                  color_a="#7c3aed", color_b="#22e6ff", glow=3.6, duration=2.0, loop=True,
                  speed=0.3, seed=0):
    prefix = "MG3D_Tao"
    _purge(prefix)
    col = rt.collection("MG3D_Tao")
    ca = rt.color(color_a)
    cb = rt.color(color_b)
    f0, f1, fps, _dur = _scene_span(rt)
    rng = rt.rng("tao_ribbon:%d" % int(seed))

    # taper object: thin -> thick -> thin along the spline
    taper = bpy.data.objects.new("MG3D_Tao_Taper", bpy.data.curves.new("MG3D_Tao_Taper", "CURVE"))
    tc = taper.data
    tc.dimensions = "2D"
    sp = tc.splines.new("BEZIER")
    tpts = [(0.0, 0.16), (0.22, 1.0), (0.68, 0.9), (1.0, 0.06)]
    sp.bezier_points.add(len(tpts) - 1)
    for bp, (x, y) in zip(sp.bezier_points, tpts):
        bp.co = (x, y, 0.0)
        bp.handle_left_type = "AUTO"
        bp.handle_right_type = "AUTO"
    col.objects.link(taper)
    taper.hide_render = True

    splines = [_tao_spline(path, s, strands, radius, twist) for s in range(strands)]

    if path in ("helix", "circle"):
        axis, lo, hi = "Z", -radius * 1.12, radius * 1.12
    elif path == "wave":
        axis, lo, hi = "X", -radius * 1.75, radius * 1.75
    else:
        axis, lo, hi = "X", -radius, radius

    mat_core = _emit_mat("MG3D_Tao_Core", ca, cb, glow, axis=axis, lo=lo, hi=hi)
    mat_glow = _emit_mat("MG3D_Tao_Glow", ca, cb, 2.6, alpha=0.085, additive=True, axis=axis, lo=lo, hi=hi)

    phase = 0.0  # reveal starts at the first scene frame (loops every duration + 1 frame)
    core = _tao_curve(rt, col, "MG3D_Tao_Core", splines, width, mat_core, taper, fps, f0, f1,
                      duration, loop, phase)
    glow_ob = _tao_curve(rt, col, "MG3D_Tao_Glow", splines, width * 2.8, mat_glow, taper, fps, f0, f1,
                         duration, loop, phase)
    glow_ob.parent = core
    for ob in (core, glow_ob):
        try:
            ob.visible_shadow = False
        except Exception:
            pass

    # slow whole-object Z rotation (revolutions over the scene)
    if speed > 0.0:
        _insert_keys(core, "rotation_euler", [f0, f1], [0.0, TAU * speed], index=2, interp="LINEAR")

    rt.world("#04030c", 0.5)
    _auto_camera(rt, (0.4, -17.6, 2.6), (0.0, 0.0, -0.15), 46.0)

    return {"objects": 2, "object": core.name, "collection": "MG3D_Tao", "path": path,
            "strands": strands, "duration": duration, "loop": bool(loop)}


# ---------------------------------------------------------------------------
# 4) echospace — Trapcode Echospace style trailing copies
# ---------------------------------------------------------------------------


def _torus_mesh(name, major=1.0, minor=0.36, nu=64, nv=20):
    verts, faces = [], []
    for i in range(nu):
        th = TAU * i / nu
        for j in range(nv):
            ph = TAU * j / nv
            rr = major + minor * math.cos(ph)
            verts.append((rr * math.cos(th), rr * math.sin(th), minor * math.sin(ph)))
    for i in range(nu):
        for j in range(nv):
            a = i * nv + j
            b = i * nv + (j + 1) % nv
            c = ((i + 1) % nu) * nv + (j + 1) % nv
            d = ((i + 1) % nu) * nv + j
            faces.append((a, b, c, d))
    return verts, faces


def _sphere_mesh(radius=1.0, rings=20, segs=32):
    verts = [(0.0, 0.0, radius)]
    for r in range(1, rings):
        lat = math.pi * r / rings
        z = radius * math.cos(lat)
        rad = radius * math.sin(lat)
        for s in range(segs):
            th = TAU * s / segs
            verts.append((rad * math.cos(th), rad * math.sin(th), z))
    verts.append((0.0, 0.0, -radius))
    bottom = len(verts) - 1
    faces = []
    for s in range(segs):
        faces.append((0, 1 + s, 1 + (s + 1) % segs))
    for r in range(rings - 2):
        base = 1 + r * segs
        nxt = base + segs
        for s in range(segs):
            faces.append((base + s, nxt + s, nxt + (s + 1) % segs, base + (s + 1) % segs))
    base = 1 + (rings - 2) * segs
    for s in range(segs):
        faces.append((bottom, base + (s + 1) % segs, base + s))
    return verts, faces


def _cube_mesh(half=0.8):
    v = [(x * half, y * half, z * half) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return v, f


@core.register(
    "echospace",
    group="plugin3d",
    summary="Trapcode Echospace style echo chain: N copies of a torus/ring/cube/sphere arranged along a line/arc/spiral, each with incremental rotation, shrinking scale, colour fade and per-copy spin, all parented to a slowly rotating rig.",
    params={
        "source": {"type": "enum", "choices": ["torus", "cube", "ring", "sphere"], "default": "torus",
                   "desc": "source geometry that gets repeated"},
        "count": {"type": "int", "default": 9, "min": 2, "max": 40, "desc": "number of echo copies"},
        "spacing": {"type": "float", "default": 1.15, "min": 0.2, "max": 6.0, "desc": "distance between copies (m)"},
        "shape": {"type": "enum", "choices": ["line", "arc", "spiral"], "default": "spiral",
                  "desc": "layout of the echo chain"},
        "arc": {"type": "float", "default": 150.0, "min": 20.0, "max": 360.0, "desc": "arc sweep in degrees (shape='arc')"},
        "size": {"type": "float", "default": 0.52, "min": 0.08, "max": 3.0, "desc": "base copy scale (m)"},
        "twist": {"type": "float", "default": 24.0, "min": 0.0, "max": 180.0, "desc": "incremental Z rotation per copy (degrees)"},
        "color_a": {"type": "color", "default": "#ffb347", "desc": "colour of the first copy"},
        "color_b": {"type": "color", "default": "#7b2ff7", "desc": "colour of the last copy"},
        "emission": {"type": "float", "default": 1.8, "min": 0.0, "max": 20.0, "desc": "emission strength of the first copy (fades toward the tail; AgX: ~1-2 keeps colour)"},
        "spin": {"type": "float", "default": 0.6, "min": 0.0, "max": 6.0, "desc": "spin revolutions over the scene (per copy scaled by index; rig turns 0.22x)"},
        "seed": {"type": "int", "default": 0, "desc": "local seed (arc/spiral jitter)"},
    },
    example={"source": "torus", "count": 9, "spacing": 1.15, "shape": "spiral", "size": 0.5, "spin": 0.6},
    notes=(
        "AE origin: Trapcode Echospace. Each copy is a separate mesh object (torus / thin ring / bevelled cube / "
        "UV sphere) with its own interpolated Principled material (emission fades from color_a to color_b). "
        "Copies are laid out on a line, an arc in the XZ plane or an Archimedean spiral, then parented to an "
        "Empty rig. Per-copy Z rotation and the rig's rotation/bob are keyframed linearly/bezier over the scene "
        "range, so the chain trails, twists and breathes deterministically. A three-point studio rig is added "
        "only when the scene has no lights."
    ),
)
def op_echospace(rt, source="torus", count=9, spacing=1.15, shape="spiral", arc=150.0, size=0.52,
                 twist=24.0, color_a="#ffb347", color_b="#7b2ff7", emission=1.8, spin=0.6, seed=0):
    prefix = "MG3D_Echo"
    _purge(prefix)
    col = rt.collection("MG3D_Echo")
    f0, f1, fps, _dur = _scene_span(rt)
    dur_sec = max((f1 - f0) / fps, 1e-3)
    rng = rt.rng("echospace:%d" % int(seed))
    ca = rt.color(color_a)
    cb = rt.color(color_b)

    if source == "torus":
        verts, faces = _torus_mesh("t", 1.0, 0.36, 56, 18)
    elif source == "ring":
        verts, faces = _torus_mesh("r", 1.0, 0.07, 72, 12)
    elif source == "sphere":
        verts, faces = _sphere_mesh(1.0, 20, 32)
    else:
        verts, faces = _cube_mesh(0.8)

    # layout in XZ plane (+ some depth for the spiral)
    pos = []
    total = math.radians(arc)
    if shape == "line":
        for i in range(count):
            pos.append(((i - (count - 1) * 0.5) * spacing, 0.0, 0.0))
    elif shape == "arc":
        R = max(spacing * count / max(total, 0.2), spacing * 0.6)
        for i in range(count):
            a = -total * 0.5 + total * i / max(count - 1, 1)
            pos.append((R * math.sin(a), 0.0, R * (math.cos(a) - 1.0)))
    else:
        for i in range(count):
            a = i * 0.62 + rng.uniform(-0.05, 0.05)
            r = spacing * (0.5 + 0.42 * i)
            pos.append((r * math.cos(a), -0.22 * spacing * i, r * math.sin(a)))
    cx = sum(p[0] for p in pos) / count
    cy = sum(p[1] for p in pos) / count
    cz = sum(p[2] for p in pos) / count
    pos = [(p[0] - cx, p[1] - cy, p[2] - cz) for p in pos]

    rig = bpy.data.objects.new("MG3D_Echo_Rig", None)
    rig.empty_display_size = 0.5
    col.objects.link(rig)

    objects = []
    for i in range(count):
        t = i / max(count - 1, 1)
        verts_i, faces_i = verts, faces
        me = bpy.data.meshes.new("MG3D_Echo_%02d_Mesh" % i)
        me.from_pydata(verts_i, [], faces_i)
        me.update()
        colr = _lerp_rgba(ca, cb, t)
        strength = emission * (1.0 - 0.62 * t)
        mat = rt.material("MG3D_Echo_Mat_%02d" % i, color=colr, emission=colr,
                          emission_strength=max(strength, 0.02), metallic=0.55, roughness=0.24, coat=0.35)
        me.materials.append(mat)
        ob = bpy.data.objects.new("MG3D_Echo_%02d" % i, me)
        col.objects.link(ob)
        if source == "cube":
            bev = ob.modifiers.new("MG3D_Echo_Bevel", "BEVEL")
            bev.width = 0.07
            bev.segments = 3
        ob.parent = rig
        ob.location = pos[i]
        s = size * (1.0 - 0.045 * i)
        ob.scale = (s, s, s)
        ang0 = math.radians(twist) * i
        # ZYX: the ring first spins about its own normal (Z), then tilts toward the camera (X)
        ob.rotation_mode = "ZYX"
        tilt_base = 1.22 if source in ("torus", "ring") else 0.55
        tilt = tilt_base + 0.14 * math.sin(i * 1.7)
        ob.rotation_euler = (tilt, 0.0, ang0)
        if spin > 0.0:
            ang1 = ang0 + TAU * spin * (0.38 + 0.09 * i) * (dur_sec / 3.0)
            _insert_keys(ob, "rotation_euler", [f0, f1], [ang0, ang1], index=2, interp="LINEAR")
            _insert_keys(ob, "rotation_euler", [f0, (f0 + f1) // 2, f1], [tilt, tilt - 0.12, tilt], index=0, interp="BEZIER")
        objects.append(ob)

    # rig: slow counter-rotation + gentle bob
    if spin > 0.0:
        _insert_keys(rig, "rotation_euler", [f0, f1], [0.0, -TAU * 0.22 * spin * (dur_sec / 3.0)],
                     index=2, interp="LINEAR")
    _insert_keys(rig, "location", [f0, (f0 + f1) // 2, f1], [0.0, 0.18, 0.0], index=2, interp="BEZIER")

    half_z = max(abs(p[2]) for p in pos) + size * 1.5
    half_x = max(abs(p[0]) for p in pos) + size * 1.5
    lens = 44.0
    k = (18.0 * 9.0 / 16.0) / lens  # half-height per metre of distance (16:9 sensor fit)
    dist = max(half_z * 1.22, half_x * 1.22 * 9.0 / 16.0) / k
    rt.world("#04050d", 0.55)
    rt.studio_lights(key=950.0, fill=320.0, rim=750.0)
    _auto_camera(rt, (half_x * 0.42, -dist, half_z * 0.55), (0.0, 0.0, 0.0), lens)

    return {"objects": count + 1, "object": objects[0].name, "collection": "MG3D_Echo",
            "source": source, "count": count, "shape": shape, "rig": rig.name}


# ---------------------------------------------------------------------------
# 5) lux_beams — Trapcode Lux style volumetric light cones
# ---------------------------------------------------------------------------


def _cone_mesh(name, length, radius, segs=48, cap=True):
    verts = [(0.0, 0.0, 0.0)]
    for i in range(segs):
        a = TAU * i / segs
        verts.append((radius * math.cos(a), radius * math.sin(a), -length))
    faces = []
    for i in range(segs):
        faces.append((0, 1 + i, 1 + (i + 1) % segs))
    if cap:
        faces.append(tuple(1 + i for i in reversed(range(segs))))
    me = bpy.data.meshes.new(name + "_Mesh")
    me.from_pydata(verts, [], faces)
    me.update()
    return me


def _lux_mat(name, color, intensity, length, *, additive=True, alpha=0.6, power=1.7):
    """Cone material: emission fading from the apex (Object Z = 0) toward the far base (Z = -length)."""
    mat, nt = _new_mat(name)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value = -float(length)
    mr.inputs["From Max"].default_value = 0.0
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    fall = nt.nodes.new("ShaderNodeMath")
    fall.operation = "POWER"
    fall.inputs[1].default_value = float(power)
    nt.links.new(mr.outputs["Result"], fall.inputs[0])
    # colour ramp: dim edge tint at the far end -> full colour at the apex
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].color = _scale_rgb(color, 0.35)
    ramp.color_ramp.elements[1].color = color
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    if additive:
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = float(intensity)
        nt.links.new(fall.outputs[0], mul.inputs[0])
        nt.links.new(mul.outputs[0], em.inputs["Strength"])
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        add = nt.nodes.new("ShaderNodeAddShader")
        nt.links.new(em.outputs[0], add.inputs[0])
        nt.links.new(tr.outputs[0], add.inputs[1])
        nt.links.new(add.outputs[0], out.inputs["Surface"])
        _blended(mat)
    else:
        em.inputs["Strength"].default_value = float(intensity)
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = float(alpha)
        mul.use_clamp = True
        nt.links.new(fall.outputs[0], mul.inputs[0])
        nt.links.new(mul.outputs[0], mix.inputs[0])
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        _blended(mat)
    return mat


@core.register(
    "lux_beams",
    group="plugin3d",
    summary="Trapcode Lux style volumetric light rig: N additive (or blended) emission cones fanning out from a point/lamp origin, each with a gradient falloff along its length, per-beam sway and a slowly rotating rig.",
    params={
        "beams": {"type": "int", "default": 9, "min": 1, "max": 32, "desc": "number of light beams"},
        "spread": {"type": "float", "default": 46.0, "min": 0.0, "max": 85.0, "desc": "max tilt of a beam away from the main axis (-Z) in degrees; beams are distributed around the full azimuth"},
        "length": {"type": "float", "default": 8.5, "min": 2.0, "max": 40.0, "desc": "beam length (m)"},
        "radius": {"type": "float", "default": 0.5, "min": 0.05, "max": 4.0, "desc": "outer cone radius at the far end (m)"},
        "color": {"type": "color", "default": "#ffc46b", "desc": "warm beam colour"},
        "color_b": {"type": "color", "default": "#7fc8ff", "desc": "cool beam colour (some beams are tinted toward it)"},
        "color_mix": {"type": "float", "default": 0.5, "min": 0.0, "max": 1.0, "desc": "how far individual beams drift from color toward color_b (0 = all warm, 1 = strong warm/cool mix)"},
        "intensity": {"type": "float", "default": 1.0, "min": 0.05, "max": 20.0, "desc": "emission strength at the apex (additive: ~0.6-1.5 is bright; shells and overlapping beams add up)"},
        "blend": {"type": "enum", "choices": ["additive", "blended"], "default": "additive",
                  "desc": "additive = Add Shader glow (best on dark backgrounds); blended = alpha-mixed cones"},
        "origin": {"type": "enum", "choices": ["center", "lamp"], "default": "center",
                   "desc": "center = rig at top-centre; lamp = rig at upper-right lamp position"},
        "speed": {"type": "float", "default": 0.6, "min": 0.0, "max": 6.0, "desc": "per-beam sway speed (cycles per second)"},
        "spin": {"type": "float", "default": 0.3, "min": 0.0, "max": 6.0, "desc": "rig revolutions over the scene"},
        "seed": {"type": "int", "default": 0, "desc": "local seed"},
    },
    example={"beams": 9, "spread": 46.0, "length": 8.5, "radius": 0.5, "color": "#ffc46b", "color_b": "#7fc8ff", "color_mix": 0.5, "intensity": 1.0},
    notes=(
        "AE origin: Trapcode Lux. Each beam is a child cone (apex at the rig origin, base 'length' below) of an "
        "Empty rig; four nested cone shells (1.0 / 0.78 / 0.56 / 0.34 x radius with 0.14 / 0.24 / 0.38 / 0.58 x "
        "intensity) give a soft volumetric silhouette (bright core, transparent rim). The material fades emission "
        "along Object Z with a power curve (~1.5-2.35), so beams die out before the bottom of the frame. Beams "
        "alternate between color and color_b by 'color_mix'; "
        "additive mode uses Emission + Transparent through Add Shader, blended mode uses Mix Shader. Beam tilt "
        "and azimuth are keyed every 3 frames with sine sway; the rig Z-rotation is linear. A small emissive "
        "sphere marks the origin. Beams have shadow casting disabled."
    ),
)
def op_lux_beams(rt, beams=9, spread=46.0, length=8.5, radius=0.5, color="#ffc46b", color_b="#7fc8ff",
                 color_mix=0.5, intensity=1.0, blend="additive", origin="center", speed=0.6, spin=0.3, seed=0):
    prefix = "MG3D_Lux"
    _purge(prefix)
    col = rt.collection("MG3D_Lux")
    f0, f1, fps, _dur = _scene_span(rt)
    dur_sec = max((f1 - f0) / fps, 1e-3)
    rng = rt.rng("lux_beams:%d" % int(seed))
    cc = rt.color(color)
    cb = rt.color(color_b)
    additive = blend == "additive"

    if origin == "lamp":
        rig_pos = Vector((2.5, 0.3, 2.85))
        az_off = -0.55
    else:
        rig_pos = Vector((0.0, 0.0, 2.55))
        az_off = 0.0

    rig = bpy.data.objects.new("MG3D_Lux_Rig", None)
    rig.empty_display_size = 0.4
    rig.location = rig_pos
    col.objects.link(rig)

    # four nested cone shells -> soft radial falloff (bright core, transparent rim)
    shell_specs = (
        ("Outer", 1.0, 1.0, 0.14, 0.22, 1.5),
        ("Mid", 0.78, 0.995, 0.24, 0.34, 1.85),
        ("Inner", 0.56, 0.985, 0.38, 0.50, 2.1),
        ("Core", 0.34, 0.97, 0.58, 0.68, 2.35),
    )

    frames = list(range(f0, f1 + 1, 3))
    if frames[-1] != f1:
        frames.append(f1)
    times = [(f - f0) / fps for f in frames]

    n_obj = 0
    for i in range(beams):
        col_i = _lerp_rgba(cc, cb, ((i * PHI) % 1.0) * color_mix)
        az0 = az_off + TAU * i / beams + rng.uniform(-0.28, 0.28)
        tilt0 = math.radians(spread) * (0.16 + 0.84 * ((i * PHI) % 1.0)) + rng.uniform(-0.03, 0.03)
        sway = math.radians(min(spread * 0.28, 11.0))
        ph1 = rng.uniform(0.0, TAU)
        ph2 = rng.uniform(0.0, TAU)
        tilts = [tilt0 + sway * math.sin(TAU * speed * t + ph1 + i * 0.7) for t in times]
        azs = [az0 + 0.38 * math.sin(TAU * speed * 0.5 * t + ph2) for t in times]
        for tag, r_fac, l_fac, i_fac, alpha, power in shell_specs:
            mesh = _cone_mesh("MG3D_Lux_%s_%02d" % (tag, i), length * l_fac, radius * r_fac, 56, cap=False)
            mat = _lux_mat("MG3D_Lux_Mat_%s_%02d" % (tag, i), col_i, intensity * i_fac, length * l_fac,
                           additive=additive, alpha=alpha, power=power)
            mesh.materials.append(mat)
            ob = bpy.data.objects.new("MG3D_Lux_%s_%02d" % (tag, i), mesh)
            col.objects.link(ob)
            ob.parent = rig
            ob.location = (0.0, 0.0, 0.0)
            ob.rotation_euler = (tilts[0], 0.0, azs[0])
            try:
                ob.visible_shadow = False
            except Exception:
                pass
            _insert_keys(ob, "rotation_euler", frames, tilts, index=0, interp="LINEAR")
            _insert_keys(ob, "rotation_euler", frames, azs, index=2, interp="LINEAR")
            n_obj += 1

    # small glowing source sphere at the apex
    gv, gf = _sphere_mesh(0.085, 10, 16)
    sme = bpy.data.meshes.new("MG3D_Lux_Source_Mesh")
    sme.from_pydata(gv, [], gf)
    sme.update()
    src_mat = rt.emissive("MG3D_Lux_Source", color=tuple(min(1.0, c * 0.6 + 0.4) for c in cc[:3]) + (1.0,),
                          strength=max(intensity * 2.6, 2.0))
    sme.materials.append(src_mat)
    src = bpy.data.objects.new("MG3D_Lux_Source", sme)
    col.objects.link(src)
    src.parent = rig
    try:
        src.visible_shadow = False
    except Exception:
        pass

    if spin > 0.0:
        _insert_keys(rig, "rotation_euler", [f0, f1], [0.0, TAU * spin], index=2, interp="LINEAR")

    rt.world("#02030a", 0.5)
    _auto_camera(rt, (0.6, -15.0, 0.8), (0.25 if origin == "lamp" else 0.0, 0.0, 0.4), 38.0)

    return {"objects": n_obj + 2, "collection": "MG3D_Lux", "beams": beams, "rig": rig.name,
            "blend": blend, "origin": origin}


# ---------------------------------------------------------------------------
# 6) horizon_grid — Trapcode Horizon / Sky style retro horizon
# ---------------------------------------------------------------------------


def _sun_mat(name, sun_color, horizon_color, radius, strength=4.0):
    mat, nt = _new_mat(name)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value = -float(radius)
    mr.inputs["From Max"].default_value = float(radius)
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    z01 = mr.outputs["Result"]
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    els = ramp.color_ramp.elements
    els[0].position = 0.0
    els[0].color = _lerp_rgba(horizon_color, sun_color, 0.25)
    els[1].position = 1.0
    els[1].color = sun_color
    mid = els.new(0.5)
    mid.color = _lerp_rgba(horizon_color, sun_color, 0.62)
    nt.links.new(z01, ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    em.inputs["Strength"].default_value = float(strength)
    # horizontal retro stripes: gaps in the lower 60% of the disc, solid top
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = 8.0
    nt.links.new(z01, mul.inputs[0])
    addh = nt.nodes.new("ShaderNodeMath")
    addh.operation = "ADD"
    addh.inputs[1].default_value = 0.5
    nt.links.new(mul.outputs[0], addh.inputs[0])
    fract = nt.nodes.new("ShaderNodeMath")
    fract.operation = "FRACT"
    nt.links.new(addh.outputs[0], fract.inputs[0])
    stripe = nt.nodes.new("ShaderNodeMath")
    stripe.operation = "GREATER_THAN"
    stripe.inputs[1].default_value = 0.42
    nt.links.new(fract.outputs[0], stripe.inputs[0])
    solid = nt.nodes.new("ShaderNodeMapRange")
    solid.clamp = True
    solid.inputs["From Min"].default_value = 0.58
    solid.inputs["From Max"].default_value = 0.72
    solid.inputs["To Min"].default_value = 0.0
    solid.inputs["To Max"].default_value = 1.0
    nt.links.new(z01, solid.inputs["Value"])
    vis = nt.nodes.new("ShaderNodeMath")
    vis.operation = "MAXIMUM"
    nt.links.new(stripe.outputs[0], vis.inputs[0])
    nt.links.new(solid.outputs["Result"], vis.inputs[1])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(vis.outputs[0], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    _blended(mat)
    return mat


def _grid_mat(name, color, size, near_strength=0.35, far_strength=2.4):
    mat, nt = _new_mat(name)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value = -float(size) * 0.5
    mr.inputs["From Max"].default_value = float(size) * 0.5
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    nt.links.new(sep.outputs["Y"], mr.inputs["Value"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    els = ramp.color_ramp.elements
    els[0].position = 0.0
    els[0].color = _scale_rgb(color, 0.32)
    els[1].position = 1.0
    els[1].color = color
    nt.links.new(mr.outputs["Result"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    sm = nt.nodes.new("ShaderNodeMapRange")
    sm.clamp = True
    sm.inputs["To Min"].default_value = float(near_strength)
    sm.inputs["To Max"].default_value = float(far_strength)
    nt.links.new(mr.outputs["Result"], sm.inputs["Value"])
    nt.links.new(sm.outputs["Result"], em.inputs["Strength"])
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    return mat


@core.register(
    "horizon_grid",
    group="plugin3d",
    summary="Trapcode Horizon/Sky style retro horizon: scrolling perspective wireframe floor (GN grid + Wireframe, distance-faded emission), vertical gradient sky, striped gradient sun disc, and a gently bobbing auto-framed camera.",
    params={
        "grid_size": {"type": "float", "default": 70.0, "min": 10.0, "max": 200.0, "desc": "floor grid footprint (m)"},
        "grid_divisions": {"type": "int", "default": 44, "min": 8, "max": 120, "desc": "grid cells per side"},
        "horizon_color": {"type": "color", "default": "#ff4d8d", "desc": "horizon glow + grid line colour"},
        "sun_color": {"type": "color", "default": "#ffc247", "desc": "top colour of the sun disc"},
        "sun_size": {"type": "float", "default": 3.2, "min": 0.4, "max": 12.0, "desc": "sun disc radius (m)"},
        "sky_color": {"type": "color", "default": "#070620", "desc": "zenith sky colour"},
        "camera_height": {"type": "float", "default": 2.0, "min": 0.4, "max": 20.0, "desc": "camera height above the floor (m)"},
        "speed": {"type": "float", "default": 1.2, "min": 0.0, "max": 12.0, "desc": "floor scroll speed in grid cells per second (snapped to whole cells for a seamless loop)"},
        "seed": {"type": "int", "default": 0, "desc": "local seed"},
    },
    example={"grid_size": 70.0, "grid_divisions": 44, "horizon_color": "#ff4d8d", "sun_color": "#ffc247", "sun_size": 3.2},
    notes=(
        "AE origin: Trapcode Horizon / Sky. Floor = Geometry Nodes Mesh Grid (flat, z=0) + Wireframe modifier with a "
        "distance-faded emission material (Object Y ramp). Scrolling is a linear Y keyframe of an integer number of "
        "cells (periodic grid → seamless loop). The sky is a world shader gradient driven by view-direction Z with "
        "the horizon band at 0.5; the sun is an XZ disc with a horizon→sun vertical gradient and horizontal "
        "transparency stripes. If the scene already has a camera it is left untouched; otherwise an auto-framed "
        "camera is created and gently bobbed (location keys every 4 frames) while the sun bobs/pulses."
    ),
)
def op_horizon_grid(rt, grid_size=70.0, grid_divisions=44, horizon_color="#ff4d8d", sun_color="#ffc247",
                    sun_size=3.2, sky_color="#070620", camera_height=2.0, speed=1.2, seed=0):
    prefix = "MG3D_Horizon"
    _purge(prefix)
    col = rt.collection("MG3D_Horizon")
    f0, f1, fps, dur_sec = _scene_span(rt)
    hc = rt.color(horizon_color)
    sc = rt.color(sun_color)
    sk = rt.color(sky_color)

    # ---- floor grid --------------------------------------------------------
    mat_grid = _grid_mat("MG3D_Horizon_GridMat", hc, grid_size, 0.14, 1.5)
    g = _GN("MG3D_Horizon_GN")
    grid = g.node("GeometryNodeMeshGrid")
    g.set(grid, "Size X", float(grid_size))
    g.set(grid, "Size Y", float(grid_size))
    g.set(grid, "Vertices X", int(grid_divisions))
    g.set(grid, "Vertices Y", int(grid_divisions))
    sm = g.node("GeometryNodeSetMaterial")
    g.set(sm, "Geometry", grid.outputs["Mesh"])
    sm.inputs["Material"].default_value = mat_grid
    ng = g.finish(sm.outputs[0])

    floor_mesh = bpy.data.meshes.new("MG3D_Horizon_FloorBase")
    floor_mesh.from_pydata([(0.0, 0.0, 0.0)], [], [])
    floor_mesh.update()
    floor = bpy.data.objects.new("MG3D_Horizon_Floor", floor_mesh)
    col.objects.link(floor)
    mod = floor.modifiers.new("MG3D_Horizon_GN_Mod", "NODES")
    mod.node_group = ng
    wm = floor.modifiers.new("MG3D_Horizon_Wire", "WIREFRAME")
    wm.thickness = max(0.006, grid_size / max(grid_divisions - 1, 1) * 0.030)
    wm.use_replace = True
    wm.use_even_offset = False
    wm.use_relative_offset = False
    wm.offset = 0.0
    wm.use_boundary = True
    try:
        floor.visible_shadow = False
    except Exception:
        pass
    cell = grid_size / max(grid_divisions - 1, 1)
    n_cells = int(round(speed * dur_sec))
    if n_cells > 0:
        _insert_keys(floor, "location", [f0, f1], [0.0, -cell * n_cells], index=1, interp="LINEAR")

    # ---- sun disc ----------------------------------------------------------
    segs = 96
    sverts = [(sun_size * math.cos(TAU * i / segs), 0.0, sun_size * math.sin(TAU * i / segs)) for i in range(segs)]
    sfaces = [tuple(range(segs))]
    sun_mesh = bpy.data.meshes.new("MG3D_Horizon_Sun_Mesh")
    sun_mesh.from_pydata(sverts, [], sfaces)
    sun_mesh.update()
    mat_sun = _sun_mat("MG3D_Horizon_SunMat", sc, hc, sun_size, 2.3)
    sun_mesh.materials.append(mat_sun)
    sun = bpy.data.objects.new("MG3D_Horizon_Sun", sun_mesh)
    col.objects.link(sun)
    sun_y = grid_size * 0.5 + 1.0
    sun_z = sun_size * 0.78 + 0.35
    sun.location = (0.0, sun_y, sun_z)
    try:
        sun.visible_shadow = False
    except Exception:
        pass
    _insert_keys(sun, "location", [f0, (f0 + f1) // 2, f1], [sun_z, sun_z + 0.28, sun_z], index=2, interp="BEZIER")
    _insert_keys(sun, "scale", [f0, (f0 + f1) // 2, f1], [1.0, 1.035, 1.0], index=0, interp="BEZIER")

    # ---- sky ---------------------------------------------------------------
    _world_ramp(rt, [
        (0.00, _scale_rgb(sk, 0.30)),
        (0.32, _scale_rgb(sk, 0.62)),
        (0.405, _scale_rgb(hc, 0.12)),
        (0.452, _scale_rgb(hc, 0.55)),
        (0.472, hc),
        (0.495, _scale_rgb(hc, 0.50)),
        (0.55, _lerp_rgba(sk, hc, 0.26)),
        (0.68, _lerp_rgba(sk, hc, 0.06)),
        (1.00, sk),
    ], 1.0)

    # ---- camera ------------------------------------------------------------
    cam = rt.scene.camera
    created_cam = False
    if cam is None:
        cam = rt.get_camera()
        cam.data.lens = 40.0
        cam.data.clip_end = 1000.0
        cam.location = (0.0, -grid_size * 0.32, camera_height)
        rt.look_at(cam, (0.0, grid_size * 0.42, camera_height * 0.42))
        created_cam = True
        frames = list(range(f0, f1 + 1, 4))
        if frames[-1] != f1:
            frames.append(f1)
        xs, zs = [], []
        for f in frames:
            t = (f - f0) / fps
            xs.append(0.35 * math.sin(TAU * t * 0.14))
            zs.append(camera_height + 0.18 * math.sin(TAU * t * 0.28))
        _insert_keys(cam, "location", frames, xs, index=0, interp="BEZIER")
        _insert_keys(cam, "location", frames, zs, index=2, interp="BEZIER")

    return {"objects": 2, "collection": "MG3D_Horizon", "floor": floor.name, "sun": sun.name,
            "scroll_cells": n_cells, "camera": cam.name, "camera_created": created_cam}
