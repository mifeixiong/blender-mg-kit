"""mgkit.core — shared runtime, operator registry, materials, camera helpers.

Every generator in mgkit.ops registers itself with @register(...).  The CLI
(mgkit/cli.py) is the single entry point for agents: it resolves defaults,
validates parameters, runs the ops, then optionally saves / renders.
"""
from __future__ import annotations

import json
import math
import random
import re

import bpy
from mathutils import Vector

VERSION = "0.2.0"

_REGISTRY = {}
_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


class ParamError(ValueError):
    """Raised when an op receives an unknown or malformed parameter."""


def _srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def parse_color(value, alpha=1.0):
    """Return a linear RGBA tuple.

    Accepts "#rgb", "#rrggbb", "#rrggbbaa" (sRGB), "r,g,b[,a]" (0-1 or 0-255),
    or a list/tuple (taken as linear 0-1).
    """
    if isinstance(value, str):
        s = value.strip()
        m = _HEX_RE.match(s)
        if m:
            h = m.group(1)
            if len(h) == 3:
                h = "".join(ch * 2 for ch in h)
            r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
            a = int(h[6:8], 16) / 255.0 if len(h) == 8 else alpha
            return (_srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b), a)
        parts = [p.strip() for p in s.split(",")]
        if len(parts) in (3, 4):
            vals = [float(p) for p in parts]
            if any(v > 1.0 for v in vals[:3]):
                vals = [v / 255.0 for v in vals[:3]] + vals[3:]
            r, g, b = (_srgb_to_linear(v) for v in vals[:3])
            a = vals[3] if len(vals) == 4 else alpha
            return (r, g, b, a)
        raise ValueError(f"cannot parse color {value!r}")
    if isinstance(value, (list, tuple)):
        vals = list(value)
        if len(vals) == 3:
            vals.append(alpha)
        return tuple(float(v) for v in vals[:4])
    raise ValueError(f"cannot parse color {value!r}")


def _to_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    s = str(value).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off", ""):
        return False
    raise ValueError(f"not a boolean: {value!r}")


def coerce_value(name, spec, value):
    """Validate / normalise one parameter value according to its spec."""
    t = spec.get("type", "str")
    try:
        if t == "int":
            if isinstance(value, bool):
                raise ValueError("bool is not an int")
            v = int(float(value)) if isinstance(value, str) else int(value)
        elif t == "float":
            v = float(value)
        elif t == "bool":
            v = _to_bool(value)
        elif t == "enum":
            v = str(value)
            choices = spec.get("choices", [])
            if choices and v not in choices:
                raise ValueError(f"must be one of {choices}")
        elif t == "color":
            v = value
            if isinstance(v, str):
                parse_color(v)
            elif isinstance(v, (list, tuple)):
                if len(v) not in (3, 4):
                    raise ValueError("color list must have 3 or 4 numbers")
            else:
                raise ValueError("color must be a hex string or a list")
        elif t == "vector":
            if isinstance(value, str):
                v = [float(p) for p in value.replace(" ", "").split(",") if p != ""]
            else:
                v = [float(x) for x in value]
            n = spec.get("length")
            if n is not None and len(v) != n:
                raise ValueError(f"vector must have {n} numbers")
        elif t == "list":
            if isinstance(value, str):
                s = value.strip()
                if s.startswith("["):
                    v = json.loads(s)
                else:
                    v = [p.strip() for p in s.split(",") if p.strip() != ""]
            else:
                v = list(value)
        elif t == "dict":
            v = json.loads(value) if isinstance(value, str) else dict(value)
        elif t == "str":
            v = str(value)
        else:
            v = value
    except (ValueError, TypeError) as exc:
        raise ParamError(f"parameter {name!r}: {exc}") from None
    if t in ("int", "float"):
        if "min" in spec and v < spec["min"]:
            raise ParamError(f"parameter {name!r}: {v} < minimum {spec['min']}")
        if "max" in spec and v > spec["max"]:
            raise ParamError(f"parameter {name!r}: {v} > maximum {spec['max']}")
    if t == "list" and "choices" in spec:
        bad = [x for x in v if x not in spec["choices"]]
        if bad:
            raise ParamError(f"parameter {name!r}: {bad} not in {spec['choices']}")
    return v


class OpSpec:
    def __init__(self, name, fn, group, summary, params, example, notes):
        self.name = name
        self.fn = fn
        self.group = group
        self.summary = summary
        self.params = params
        self.example = example
        self.notes = notes

    def describe(self):
        return {
            "name": self.name,
            "group": self.group,
            "summary": self.summary,
            "params": self.params,
            "example": self.example,
            "notes": self.notes,
        }


def register(name, *, group="misc", summary="", params=None, example=None, notes=""):
    """Decorator: register an op. `params` maps name -> {type, default, desc, ...}."""
    params = params or {}
    for pname, pspec in params.items():
        if "default" in pspec:
            coerce_value(pname, pspec, pspec["default"])  # fail early on bad specs

    def deco(fn):
        if name in _REGISTRY:
            raise RuntimeError(f"duplicate op name: {name}")
        _REGISTRY[name] = OpSpec(name, fn, group, summary, params, example or {}, notes)
        return fn

    return deco


def get_op(name):
    if name not in _REGISTRY:
        raise ParamError(f"unknown op {name!r}; available: {sorted(_REGISTRY)}")
    return _REGISTRY[name]


def list_ops():
    return [spec.describe() for spec in _REGISTRY.values()]


def resolve_params(spec, raw):
    raw = dict(raw or {})
    unknown = [k for k in raw if k not in spec.params]
    if unknown:
        raise ParamError(
            f"op {spec.name!r}: unknown parameter(s) {unknown}; accepted: {sorted(spec.params)}"
        )
    resolved = {}
    for pname, pspec in spec.params.items():
        if pname in raw:
            value = raw[pname]
        elif "default" in pspec:
            value = pspec["default"]
        else:
            raise ParamError(f"op {spec.name!r}: missing required parameter {pname!r}")
        resolved[pname] = coerce_value(pname, pspec, value)
    return resolved


class Runtime:
    """Per-run context passed to every op. Holds scene, options and caches."""

    def __init__(self, options=None, scene=None):
        self.options = dict(options or {})
        self.scene = scene if scene is not None else bpy.context.scene
        self.seed = int(self.options.get("seed", 0))
        self._materials = {}
        self._collections = {}
        self._studio_added = False

    # -- determinism -----------------------------------------------------
    def rng(self, salt=""):
        return random.Random(f"{self.seed}:{salt}")

    # -- scene graph -----------------------------------------------------
    def collection(self, name=None):
        name = name or "MG_Objects"
        col = self._collections.get(name)
        if col is not None and col.name in bpy.data.collections:
            return col
        col = bpy.data.collections.get(name)
        if col is None:
            col = bpy.data.collections.new(name)
            self.scene.collection.children.link(col)
        self._collections[name] = col
        return col

    def link(self, obj, collection=None, name=None):
        """Link obj into a named collection (default: MG_Objects). Returns obj."""
        if name is not None:
            obj.name = name
        col = self.collection(collection)
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        col.objects.link(obj)
        return obj

    def collection_objects(self, name):
        col = bpy.data.collections.get(name)
        return list(col.objects) if col else []

    # -- color / material ------------------------------------------------
    def color(self, value, alpha=1.0):
        return parse_color(value, alpha)

    def material(
        self,
        name,
        color="#ffffff",
        *,
        emission=None,
        emission_strength=0.0,
        metallic=0.0,
        roughness=0.35,
        alpha=1.0,
        transmission=0.0,
        coat=0.0,
        ior=1.45,
    ):
        """Create (or fetch) a cached Principled material."""
        existing = self._materials.get(name)
        if existing is not None and existing.name in bpy.data.materials:
            return existing
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        bsdf = nodes.get("Principled BSDF")
        if bsdf is None:
            bsdf = nodes.new("ShaderNodeBsdfPrincipled")
            out = nodes.get("Material Output") or nodes.new("ShaderNodeOutputMaterial")
            mat.node_tree.links.new(bsdf.outputs[0], out.inputs["Surface"])
        base = parse_color(color, alpha)

        def set_input(key, value):
            sock = bsdf.inputs.get(key)
            if sock is not None:
                sock.default_value = value

        set_input("Base Color", base)
        set_input("Metallic", float(metallic))
        set_input("Roughness", float(roughness))
        set_input("Alpha", float(base[3]))
        set_input("IOR", float(ior))
        set_input("Transmission Weight", float(transmission))
        set_input("Coat Weight", float(coat))
        if emission is not None:
            set_input("Emission Color", parse_color(emission))
            set_input("Emission Strength", float(emission_strength or 1.0))
        mat.diffuse_color = (base[0], base[1], base[2], base[3])
        if base[3] < 1.0:
            if hasattr(mat, "surface_render_method"):
                try:
                    mat.surface_render_method = "BLENDED"
                except Exception:
                    pass
            try:
                mat.blend_method = "BLEND"
            except Exception:
                pass
        self._materials[name] = mat
        return mat

    def emissive(self, name, color="#66e0ff", strength=6.0, alpha=1.0):
        return self.material(name, color=color, emission=color, emission_strength=strength, alpha=alpha)

    # -- camera ----------------------------------------------------------
    def look_at(self, obj, target=(0.0, 0.0, 0.0)):
        direction = Vector(target) - obj.location
        if direction.length > 1e-8:
            obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return obj

    def get_camera(self):
        """Return the scene camera, creating a 3/4 preview camera if missing."""
        cam = self.scene.camera
        if cam is None:
            cam = bpy.data.objects.get("MG_Camera")
        if cam is None:
            data = bpy.data.cameras.new("MG_Camera")
            cam = bpy.data.objects.new("MG_Camera", data)
            self.collection("MG_Camera").objects.link(cam)
            cam.location = (7.0, -8.5, 4.2)
            self.look_at(cam, (0.0, 0.0, 0.6))
            cam.data.lens = 50.0
        self.scene.camera = cam
        return cam

    def set_camera(self, location=None, look_at=None, lens=None, ortho_scale=None):
        cam = self.get_camera()
        if location is not None:
            cam.location = Vector(location)
        if look_at is not None:
            self.look_at(cam, look_at)
        if lens is not None:
            cam.data.lens = float(lens)
        if ortho_scale is not None:
            cam.data.type = "ORTHO"
            cam.data.ortho_scale = float(ortho_scale)
        return cam

    # -- world / lights --------------------------------------------------
    def world(self, color="#05060a", strength=0.5):
        world = bpy.data.worlds.get("MG_World")
        if world is None:
            world = bpy.data.worlds.new("MG_World")
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        if bg is not None:
            bg.inputs[0].default_value = parse_color(color)
            bg.inputs[1].default_value = float(strength)
        self.scene.world = world
        return world

    def studio_lights(self, key=900.0, fill=350.0, rim=600.0, color="#ffffff"):
        """Add a simple 3-point area-light rig if the scene has no lights yet."""
        if self._studio_added:
            return []
        self._studio_added = True
        if any(o.type == "LIGHT" for o in self.scene.objects):
            return []
        rigs = [
            ("MG_Key", (-4.5, -5.5, 6.0), (0.0, 0.0, 0.5), key, 5.0, "#fff4e6"),
            ("MG_Fill", (5.5, -4.0, 2.5), (0.0, 0.0, 0.5), fill, 6.0, "#dbe8ff"),
            ("MG_Rim", (1.5, 6.0, 5.0), (0.0, 0.0, 0.8), rim, 4.0, "#ffffff"),
        ]
        lights = []
        col = self.collection("MG_Lights")
        for name, loc, target, power, size, tint in rigs:
            data = bpy.data.lights.new(name, type="AREA")
            data.energy = float(power)
            data.size = float(size)
            data.color = parse_color(tint)[:3]
            obj = bpy.data.objects.new(name, data)
            col.objects.link(obj)
            obj.location = loc
            self.look_at(obj, target)
            lights.append(obj)
        return lights

    # -- misc ------------------------------------------------------------
    def add_material(self, obj, mat):
        if mat.name not in [m.name for m in obj.data.materials if m]:
            obj.data.materials.append(mat)
        return obj

    def log(self, *parts):
        print("[mgkit]", *parts)
