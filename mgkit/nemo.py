"""mgkit.nemo — Nemo Kit bridge and declarative comp plan runner.

Nemo Kit (https://github.com/mysteropodes/nemo-for-blender) is the primary
composition / layer / effect engine of blender-mg-kit.  This module only uses
public Nemo Kit entry points: ``bpy.ops.nemo_kit.*``, the ``ak_*`` object
properties and the extension sub-modules (``fx_table`` / ``fx_pile`` /
``export`` / ``scripts``) — no Nemo source is copied.

It is importable inside Blender only.  Both DSH channels use it:
  * ``blender_py`` (GUI persistent kernel)  -> call functions directly
  * ``blender_run(kind="headless")``        -> via ``mgkit.adapters.dsh_job``

Typical plan (see examples/nemo/*.json)::

    {"comp": {"name": "Title", "preset": "16_9", "rate": "25", "seconds": 3},
     "layers": [{"kind": "SOLID", "name": "BG", "color": "#0a0f1e"},
                {"kind": "TEXT", "name": "Title", "text": "Hello",
                 "x": 960, "y": 420, "size": 140, "color": "#ffffff",
                 "keys": [{"frame": 0, "y": 520, "opacity": 0},
                          {"frame": 20, "y": 420, "opacity": 100}],
                 "ease": "BOTH",
                 "fx": [{"kind": "glow", "params": {"rayon": 30, "force": 80}}]}],
     "render": {"path": "out/title.png", "frames": [12]},
     "save": "out/title.blend"}
"""
from __future__ import annotations

import glob
import importlib
import json
import os
import re
import time
import traceback

import bpy

from mgkit import core

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MODULE = "bl_ext.user_default.nemo_kit"
MOVIE_KINDS = ("MP4", "H265", "PRORES", "WEBM", "SOUND")
LAYER_KINDS = ("SOLID", "TEXT", "RECT", "ELLIPSE", "NULL", "GRADIENT", "ADJUST", "JOY", "SLIDER")
PRESETS = {"16_9": (1920, 1080), "9_16": (1080, 1920), "1_1": (1080, 1080),
           "4_5": (1080, 1350), "4K": (3840, 2160)}
RATES = {"8", "12", "15", "23.976", "24", "25", "29.97", "30", "50", "59.94", "60"}

_MODULE = None


class NemoError(RuntimeError):
    """Nemo Kit is missing, or a Nemo command refused to run."""


# --------------------------------------------------------------------------- module discovery
def _find_module():
    """Return the installed Nemo Kit module id (works for any extension repo)."""
    try:
        for key in bpy.context.preferences.addons.keys():
            if key.split(".")[-1] == "nemo_kit":
                return key
    except Exception:
        pass
    try:
        import addon_utils
        for m in addon_utils.modules():
            if m.__name__.split(".")[-1] == "nemo_kit":
                return m.__name__
    except Exception:
        pass
    return DEFAULT_MODULE


def ensure_nemo():
    """Enable Nemo Kit (idempotent) and return its module id.

    Must be called again after any ``bpy.ops.wm.read_factory_settings`` /
    ``open_mainfile`` because Blender disables user extensions on reset.
    """
    global _MODULE
    import addon_utils
    name = _find_module()
    try:
        addon_utils.enable(name, default_set=True, persistent=True)
    except Exception as exc:  # pragma: no cover - reported to caller
        raise NemoError(f"cannot enable Nemo Kit ({name}): {exc}") from None
    # verify the operator really registered (hasattr alone is always True)
    try:
        bpy.ops.nemo_kit.comp_new.get_rna_type()
    except Exception:
        name = DEFAULT_MODULE
        try:
            addon_utils.enable(name, default_set=True, persistent=True)
            bpy.ops.nemo_kit.comp_new.get_rna_type()
        except Exception as exc:
            raise NemoError(
                "Nemo Kit is not installed/enabled in this Blender. Install it from "
                "https://github.com/mysteropodes/nemo-for-blender/releases (see README) "
                f"or run tools/install_nemo.py. Details: {exc}"
            ) from None
    _MODULE = name
    return name


def module_id():
    return _MODULE or ensure_nemo()


def kit(sub):
    """Import a sub-module of the installed Nemo Kit extension."""
    return importlib.import_module(f"{module_id()}.{sub}")


def version():
    """Version string from the installed extension manifest."""
    try:
        mod = importlib.import_module(module_id())
        path = os.path.join(os.path.dirname(mod.__file__), "blender_manifest.toml")
        with open(path, "r", encoding="utf-8") as fh:
            m = re.search(r'^version\s*=\s*"([^"]+)"', fh.read(), re.M)
        return m.group(1) if m else "unknown"
    except Exception:
        return "unknown"


# --------------------------------------------------------------------------- basic helpers
def reset_blender(empty=True):
    """Factory-reset Blender and re-enable Nemo Kit (it is disabled by the reset)."""
    bpy.ops.wm.read_factory_settings(use_empty=bool(empty))
    return ensure_nemo()


def open_blend(path):
    path = os.path.abspath(path)
    bpy.ops.wm.open_mainfile(filepath=path)
    ensure_nemo()
    return path


def save_blend(path):
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=path, check_existing=False)
    return path


def _rgba(value):
    """Hex / CSV / list -> linear RGBA tuple."""
    if isinstance(value, (list, tuple)):
        vals = [float(v) for v in value]
        if len(vals) == 3:
            vals.append(1.0)
        return tuple(vals[:4])
    return core.parse_color(value)


def is_comp(scene):
    try:
        r = kit("reperes")
        return bool(r.in_comp(scene)) and not r.backstage(scene)
    except Exception:
        return bool(scene.get("ak_compo"))


def comp_scenes():
    return [s for s in bpy.data.scenes if is_comp(s)]


def get_comp(name=None):
    """Return the requested (or active / first) Nemo comp and make it active."""
    comps = comp_scenes()
    if name is not None and not isinstance(name, str):
        comp = name
        if not is_comp(comp):
            raise NemoError(f"scene {comp.name!r} is not a Nemo comp")
    elif name:
        comp = bpy.data.scenes.get(name)
        if comp is None or not is_comp(comp):
            raise NemoError(f"no Nemo comp named {name!r}; available: {[c.name for c in comps]}")
    elif bpy.context.scene in comps:
        comp = bpy.context.scene
    elif comps:
        comp = comps[0]
    else:
        raise NemoError("this .blend has no Nemo comp; create one first (comp_new)")
    win = bpy.context.window
    if win is not None and win.scene != comp:
        win.scene = comp
    return comp


def _select_only(obj, comp=None):
    comp = comp or get_comp()
    win = bpy.context.window
    if win is not None and win.scene != comp:
        win.scene = comp
    vl = bpy.context.view_layer
    for q in vl.objects:
        try:
            q.select_set(False)
        except Exception:
            pass
    try:
        obj.select_set(True)
    except Exception:
        obj.select_set(True, view_layer=vl)
    vl.objects.active = obj
    return obj


def _iter_fcurves(action):
    if action is None:
        return []
    out = []
    try:
        out.extend(list(action.fcurves))
    except Exception:
        pass
    try:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    out.extend(list(bag.fcurves))
    except Exception:
        pass
    return out


def _fx_stack(obj):
    try:
        return [list(x) for x in kit("fx_pile").stack(obj)]
    except Exception:
        raw = obj.get("ak_fx")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                raw = []
        return [list(x) for x in (raw or [])]


def _fx_count(obj):
    nums = [int(x[0]) for x in _fx_stack(obj) if x]
    return max(nums) if nums else 0


# --------------------------------------------------------------------------- comp / layer
def new_comp(spec):
    """Create a Nemo comp from a plan ``comp`` dict and make it active."""
    ensure_nemo()
    spec = dict(spec or {})
    name = str(spec.get("name") or spec.get("comp_name") or "Comp 1")
    old = bpy.data.scenes.get(name)
    if old is not None:
        if spec.get("reuse"):
            return get_comp(name)
        win = bpy.context.window
        if win is not None and win.scene == old:
            other = next((s for s in bpy.data.scenes if s != old), None)
            if other is not None:
                win.scene = other
        bpy.data.scenes.remove(old)
    preset = str(spec.get("preset", "16_9")).upper().replace(":", "_").replace("/", "_")
    if preset not in PRESETS and preset != "CUSTOM":
        preset = "16_9"
    fps = spec.get("rate", spec.get("fps", "25"))
    rate = str(fps)
    kwargs = {"comp_name": name, "preset": preset, "seconds": float(spec.get("seconds", 3))}
    if rate in RATES:
        kwargs["rate"] = rate
    else:
        kwargs["rate"] = "CUSTOM"
        kwargs["fps"] = float(fps)
    if preset == "CUSTOM":
        kwargs["width"] = int(spec.get("width", 1920))
        kwargs["height"] = int(spec.get("height", 1080))
    color = spec.get("color", spec.get("background"))
    if color is not None:
        kwargs["color"] = _rgba(color)[:3]
    if spec.get("mode"):
        kwargs["mode"] = str(spec["mode"]).upper()
    r = bpy.ops.nemo_kit.comp_new(**kwargs)
    if r != {"FINISHED"}:
        raise NemoError(f"comp_new failed: {r}")
    comp = bpy.data.scenes[name]
    win = bpy.context.window
    if win is not None:
        win.scene = comp
    if spec.get("frames"):
        comp.frame_start, comp.frame_end = int(spec["frames"][0]), int(spec["frames"][1])
    return comp


ATTR_MAP = {
    "x": "ak_x", "y": "ak_y", "z": "ak_z",
    "sx": "ak_sx", "sy": "ak_sy", "sz": "ak_sz",
    "r": "ak_r", "rotation": "ak_r",
    "opacity": "ak_opacity",
    "ax": "ak_ax", "ay": "ak_ay", "az": "ak_az",
}
PATH_MAP = {
    "ak_x": "location", "ak_y": "location", "ak_z": "location",
    "ak_sx": "scale", "ak_sy": "scale", "ak_sz": "scale",
    "ak_r": "rotation_euler",
    "ak_opacity": '["ak_opacite"]',
}


def _attr_and_path(key):
    if key.startswith("fx"):
        return key, f'["{key}"]'
    if key.startswith("ak_"):
        return key, PATH_MAP.get(key, f'["{key}"]')
    attr = ATTR_MAP.get(key)
    if attr is None:
        raise NemoError(f"unknown layer property {key!r} (use x/y/sx/sy/r/opacity or an fx<i>_<key> name)")
    return attr, PATH_MAP.get(attr, f'["{attr}"]')


def _fx_value(kind, key, value):
    genre = None
    try:
        for q in kit("fx_table").FX.get(kind, ("", "", "", []))[3]:
            if q[0] == key:
                genre = q[2]
                break
    except Exception:
        pass
    if genre == "couleur" or "couleur" in key:
        return _rgba(value)
    if isinstance(value, bool):
        return value
    if genre == "nombre" or isinstance(value, (int, float)):
        return float(value)
    return value


def _key_value(attr, value):
    if attr.startswith("fx"):
        if isinstance(value, str) or (isinstance(value, (list, tuple)) and len(value) in (3, 4) and "couleur" in attr):
            return _rgba(value)
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return float(value)
        return value
    if attr in ("ak_x", "ak_y", "ak_z", "ak_sx", "ak_sy", "ak_sz", "ak_r", "ak_opacity", "ak_ax", "ak_ay", "ak_az"):
        return float(value)
    return value


def _apply_fx(obj, comp, spec):
    ensure_nemo()
    kind = str(spec.get("kind") or spec.get("fx") or "").strip()
    if not kind:
        raise NemoError("fx entry needs a kind")
    _select_only(obj, comp)
    before = _fx_count(obj)
    r = bpy.ops.nemo_kit.fx_add(kind=kind)
    if r != {"FINISHED"}:
        raise NemoError(f"fx_add({kind!r}) failed: {r}")
    idx = before + 1
    params = dict(spec.get("params") or {})
    for key, value in params.items():
        short = key
        if key.startswith("fx") and "_" in key:
            short = key.split("_", 1)[1]
        attr = f"fx{idx}_{short}"
        if short == "qualite":
            try:
                bpy.ops.nemo_kit.fx_choice(i=idx, key="qualite", v=int(value))
            except Exception:
                pass
            continue
        obj[attr] = _fx_value(kind, short, value)
    obj.update_tag()
    return idx


def add_layer(comp, spec):
    """Add one layer to ``comp`` from a plan layer dict."""
    ensure_nemo()
    spec = dict(spec or {})
    comp = comp or get_comp(spec.get("comp"))
    kind = str(spec.get("kind", "RECT")).upper()
    if kind not in LAYER_KINDS:
        raise NemoError(f"unknown layer kind {kind!r}; expected one of {LAYER_KINDS}")
    win = bpy.context.window
    if win is not None and win.scene != comp:
        win.scene = comp
    kwargs = {"kind": kind}
    if spec.get("color") is not None:
        kwargs["color"] = _rgba(spec["color"])[:3]
    r = bpy.ops.nemo_kit.add_layer(**kwargs)
    if r != {"FINISHED"}:
        raise NemoError(f"add_layer({kind}) failed: {r}")
    obj = bpy.context.object
    if obj is None:
        raise NemoError("add_layer did not produce an active object")
    if spec.get("name"):
        obj.name = str(spec["name"])
    # --- text properties
    if obj.type == "FONT":
        if spec.get("text") is not None:
            obj.data.body = str(spec["text"])
        if spec.get("size") is not None:
            obj.data.size = float(spec["size"]) / 100.0
        if spec.get("align") is not None:
            obj.data.align_x = str(spec["align"]).upper()
        if spec.get("tracking") is not None:
            obj.data.space_character = float(spec["tracking"])
        if spec.get("line_height") is not None:
            obj.data.space_line = float(spec["line_height"])
    # --- static transform / opacity
    if "sx" in spec or "sy" in spec:
        if "sy" in spec:
            obj.ak_scale_free = True
        if "sx" in spec:
            obj.ak_sx = float(spec["sx"])
        if "sy" in spec:
            obj.ak_sy = float(spec["sy"])
    for key in ("x", "y", "z", "r", "opacity", "ax", "ay", "az"):
        if key in spec:
            setattr(obj, ATTR_MAP[key], float(spec[key]))
    # --- effects
    fx_specs = spec.get("fx") or []
    if isinstance(fx_specs, dict):
        fx_specs = [fx_specs]
    fx_added = []
    for fx in fx_specs:
        fx_added.append(_apply_fx(obj, comp, fx))
    # --- keyframes
    keys = spec.get("keys") or []
    key_frames = {}
    for k in keys:
        frame = int(k.get("frame", k.get("at", 0)))
        comp.frame_set(frame)
        paths = set()
        for pk, pv in k.items():
            if pk in ("frame", "at", "ease"):
                continue
            attr, path = _attr_and_path(str(pk))
            val = _key_value(attr, pv)
            if attr.startswith("fx"):
                obj[attr] = val
                obj.update_tag()
            else:
                setattr(obj, attr, val)
            paths.add(path)
        for path in sorted(paths):
            obj.keyframe_insert(path, frame=frame)
        key_frames[frame] = sorted(paths)
    # --- ease (layer level, or per-key value)
    ease_mode = spec.get("ease")
    if not ease_mode:
        for k in keys:
            if k.get("ease"):
                ease_mode = k["ease"]
                break
    if ease_mode and str(ease_mode).upper() not in ("NONE", "FALSE", "OFF"):
        _select_only(obj, comp)
        bpy.ops.nemo_kit.ease(mode=str(ease_mode).upper())
    # --- text animation
    at = spec.get("animate_text")
    if at:
        _select_only(obj, comp)
        by_what = at.get("by", "AUTO")
        r = bpy.ops.nemo_kit.animate_text(
            style=str(at.get("style", "UP")).upper(),
            by=str(by_what),
            out=str(at.get("out", "AUTO")).upper(),
        )
        if r != {"FINISHED"}:
            raise NemoError(f"animate_text failed: {r}")
    # --- expressions
    exprs = spec.get("expressions") or spec.get("expression")
    if exprs:
        if isinstance(exprs, dict):
            exprs = [exprs]
        for e in exprs:
            _select_only(obj, comp)
            r = bpy.ops.nemo_kit.expr_text(path=str(e.get("path", "rotation_euler")), text=str(e["text"]))
            if r != {"FINISHED"}:
                raise NemoError(f"expr_text failed: {r}")
    # --- blend / flip
    if spec.get("blend") or spec.get("mode"):
        _select_only(obj, comp)
        r = bpy.ops.nemo_kit.set_mode(mode=str(spec.get("blend") or spec.get("mode")).upper())
        if r != {"FINISHED"}:
            raise NemoError(f"set_mode failed: {r}")
    if spec.get("flip"):
        _select_only(obj, comp)
        bpy.ops.nemo_kit.layer_flip(axe=str(spec["flip"]).upper())
    return obj


def place_scene(comp, scene_name, colors=None, depth=None):
    """Embed a 3D scene in ``comp`` as a Nemo 3D layer (decor PLACE).

    ``depth`` is Nemo's ``ak_profondeur``: distance from the 3D camera to the
    comp layer plane.  Default = just behind the subject (Nemo's own default);
    a small value (e.g. 0.05) brings the 2D layers in FRONT of the 3D set.
    """
    ensure_nemo()
    comp = get_comp(comp)
    win = bpy.context.window
    if win is not None and win.scene != comp:
        win.scene = comp
    r = bpy.ops.nemo_kit.decor(do="PLACE", scene=scene_name)
    if r != {"FINISHED"}:
        raise NemoError(f"decor(PLACE, {scene_name!r}) failed: {r}")
    if colors:
        c = str(colors).upper()
        if c in ("COMP", "SCENE"):
            bpy.ops.nemo_kit.decor(do=c)
    if depth is not None:
        try:
            layer = next((o for o in comp.objects if o.get("ak_decor")), None)
            if layer is not None:
                layer["ak_profondeur"] = float(depth)
                layer.update_tag()
        except Exception:
            pass
    return {"scene": scene_name, "result": list(r), "depth": depth}


# --------------------------------------------------------------------------- state / catalog
def _layer_state(obj, comp):
    d = {"name": obj.name, "type": obj.type}
    try:
        t = kit("reperes").T()
        a, b = t.span_of(obj, comp)
        d["frames"] = [a, b]
        d["keys"] = {fc.data_path: sorted(round(k.co.x, 2) for k in fc.keyframe_points)
                     for fc in _iter_fcurves(t.curves_of(obj))}
    except Exception:
        pass
    if not d.get("keys"):
        keys = {}
        ad = obj.animation_data
        for fc in _iter_fcurves(ad.action if ad else None):
            keys.setdefault(fc.data_path, [])
            keys[fc.data_path] = sorted(round(k.co.x, 2) for k in fc.keyframe_points)
        d["keys"] = keys
    try:
        d["position"] = [round(obj.ak_x, 2), round(obj.ak_y, 2)]
        d["scale"] = [round(obj.ak_sx, 2), round(obj.ak_sy, 2)]
        d["rotation"] = round(obj.ak_r, 2)
        d["opacity"] = round(float(obj.get("ak_opacite", obj.ak_opacity)), 2)
    except Exception:
        pass
    if obj.type == "FONT":
        d["text"] = obj.data.body
        try:
            d["size_px"] = round(obj.data.size * 100.0, 1)
        except Exception:
            pass
    fx_table = None
    try:
        fx_table = kit("fx_table").FX
    except Exception:
        pass
    effects = []
    for item in _fx_stack(obj):
        if not item:
            continue
        idx, kind = item[0], item[1]
        on = item[2] if len(item) > 2 else True
        eff = {"index": idx, "kind": kind, "enabled": bool(on)}
        if fx_table and kind in fx_table:
            eff["name"] = fx_table[kind][0]
            eff["family"] = fx_table[kind][1]
        effects.append(eff)
    d["effects"] = effects
    try:
        d["parent"] = obj.parent.name if obj.parent else None
    except Exception:
        d["parent"] = None
    try:
        d["blend"] = getattr(obj.active_material, "ak_mode", "NORMAL") if obj.active_material else "NORMAL"
    except Exception:
        d["blend"] = "NORMAL"
    try:
        if kit("dossier").is_ctl(obj):
            src = kit("comp_lu").comp_of(obj)
            if src:
                d["placed_comp"] = src.name
    except Exception:
        pass
    try:
        d["expressions"] = obj.get("ak_exprs") or None
    except Exception:
        pass
    return d


def state(comp_name=None, include_keys=True):
    """JSON state of the comps / layers / effects / keyframes (Nemo ``etat`` equivalent)."""
    ensure_nemo()
    win = bpy.context.window
    prev = win.scene if win is not None else None
    out = []
    try:
        for comp in comp_scenes():
            if comp_name and comp.name != comp_name:
                continue
            if win is not None:
                win.scene = comp
            try:
                order = list(kit("script_reperes").order(comp))
            except Exception:
                order = [o for o in comp.objects if o.type != "CAMERA"]
            layers = []
            for obj in order:
                try:
                    d = _layer_state(obj, comp)
                    if not include_keys:
                        d.pop("keys", None)
                    layers.append(d)
                except Exception as exc:
                    layers.append({"name": getattr(obj, "name", "?"), "error": str(exc)})
            out.append({
                "comp": comp.name,
                "size": [int(comp.render.resolution_x), int(comp.render.resolution_y)],
                "fps": round(comp.render.fps / comp.render.fps_base, 3),
                "frames": [int(comp.frame_start), int(comp.frame_end)],
                "current_frame": int(comp.frame_current),
                "layers": layers,
            })
    finally:
        if win is not None and prev is not None and prev.name in bpy.data.scenes:
            win.scene = prev
    return {"comps": out, "nemo": version(), "blender": bpy.app.version_string}


def catalog(what="effects", word=""):
    """List Nemo effects or commands (optionally filtered by a word)."""
    ensure_nemo()
    what = str(what or "effects").lower()
    word = str(word or "").lower()
    if what in ("effects", "effets", "effect", "fx"):
        fx_table = kit("fx_table")
        items = []
        for kind, v in fx_table.FX.items():
            items.append({
                "kind": kind, "name": v[0], "family": v[1], "on": v[2],
                "params": [{"key": q[0], "name": q[1], "type": q[2],
                            "default": q[3] if len(q) > 3 else None,
                            "range": list(q[4:6]) if len(q) > 4 else None} for q in v[3]],
            })
        return [d for d in items if word in json.dumps(d, ensure_ascii=False).lower()]
    items = []
    for name in dir(bpy.ops.nemo_kit):
        if name.startswith("_"):
            continue
        try:
            rna = getattr(bpy.ops.nemo_kit, name).get_rna_type()
        except Exception:
            continue
        opts = {}
        for p in rna.properties:
            if p.identifier == "rna_type":
                continue
            opts[p.identifier] = [e.identifier for e in p.enum_items] if p.type == "ENUM" else p.type
        items.append({"command": "nemo_kit." + name, "name": rna.name, "help": rna.description, "options": opts})
    return [d for d in items if word in json.dumps(d, ensure_ascii=False).lower()]


# --------------------------------------------------------------------------- render / export / jsx
def render_still(comp, path, frame=None, percent=100):
    """Render one PNG frame of a comp through Nemo's own configure path."""
    ensure_nemo()
    comp = get_comp(comp)
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if frame is not None:
        comp.frame_set(int(frame))
    try:
        kit("export").configure(comp, "MP4", "")
    except Exception:
        pass
    r = comp.render
    r.image_settings.media_type = "IMAGE"
    r.image_settings.file_format = "PNG"
    r.filepath = path
    r.resolution_percentage = int(percent)
    try:
        kit("viewer").before_render(comp)
    except Exception:
        pass
    t0 = time.time()
    result = bpy.ops.render.render(write_still=True, scene=comp.name)
    if result != {"FINISHED"} or not os.path.exists(path):
        raise NemoError(f"render of comp {comp.name!r} did not produce {path}")
    return {"path": path, "comp": comp.name, "frame": int(comp.frame_current),
            "percent": int(percent), "seconds": round(time.time() - t0, 2),
            "bytes": os.path.getsize(path)}


def render_movie(comp, path, kind="MP4", size="100", image="PNG8", span="COMP",
                 finesse="AUTO", moteur="AUTO", launch=True):
    """Export a comp to video / image sequence / sound via bpy.ops.nemo_kit.export."""
    ensure_nemo()
    comp = get_comp(comp)
    kind = str(kind).upper()
    if kind not in MOVIE_KINDS + ("PNG",):
        raise NemoError(f"unsupported export kind {kind!r}; use one of {MOVIE_KINDS + ("PNG",)}")
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    out = path
    if kind != "PNG":
        try:
            out = kit("renders").free(path, kind)
        except Exception:
            out = path
    t0 = time.time()
    r = bpy.ops.nemo_kit.export(
        filepath=out, kind=kind, image=str(image), size=str(size),
        span=str(span).upper(), finesse=str(finesse).upper(), moteur=str(moteur).upper(),
        launch=bool(launch),
    )
    if r != {"FINISHED"}:
        raise NemoError(f"export({kind}) failed: {r}")
    files = []
    if kind == "PNG":
        stem = os.path.splitext(out)[0]
        files = sorted(glob.glob(stem + "_*.png"))
    elif os.path.exists(out):
        files = [out]
    return {"path": out, "files": files, "kind": kind, "comp": comp.name,
            "seconds": round(time.time() - t0, 2)}


def run_jsx(path, save=None):
    """Run an After-Effects-style .jsx script headlessly (no dialogs allowed)."""
    ensure_nemo()
    path = os.path.abspath(path)
    if not os.path.exists(path):
        raise NemoError(f"jsx file not found: {path}")
    try:
        js = kit("js")
        if not js.available():
            raise NemoError("Nemo Kit JavaScript engine is not available on this machine")
    except NemoError:
        raise
    except Exception:
        pass
    scripts = kit("scripts")
    r = scripts.launch(path)
    try:
        notes = list(kit("script_reperes").notes)
    except Exception:
        notes = []
    err = getattr(r, "err", None) or None
    log = list(getattr(r, "log", None) or [])
    wait = bool(getattr(r, "wait", None))
    try:
        waiting = wait or (r in scripts.open_)
    except Exception:
        waiting = wait
    if waiting:
        try:
            r.close()
        except Exception:
            pass
        raise NemoError("the .jsx script opened a dialog or asked a question; nobody can answer in headless mode")
    if err:
        raise NemoError(f"jsx error: {err}")
    saved = save_blend(save) if save else None
    return {"error": None, "journal": log, "unsupported": notes,
            "comps": [s.name for s in comp_scenes()], "saved": saved}


# --------------------------------------------------------------------------- plan runner
def _abs(path, base=None):
    if not path:
        return path
    path = os.path.expanduser(str(path))
    if os.path.isabs(path):
        return path
    return os.path.abspath(os.path.join(base or REPO_ROOT, path))


def load_plan(source):
    if isinstance(source, dict):
        return dict(source)
    with open(source, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def _run_scene3d(spec, comp, plan, base):
    from mgkit import core as mgcore
    from mgkit.ops import load_ops
    load_ops()
    spec = dict(spec or {})
    name = str(spec.get("name") or "MGSet")
    old = bpy.data.scenes.get(name)
    if old is not None:
        win = bpy.context.window
        if win is not None and win.scene == old:
            win.scene = comp
        bpy.data.scenes.remove(old)
    set_scene = bpy.data.scenes.new(name)
    win = bpy.context.window
    if win is not None:
        win.scene = set_scene
    fps = int(round(comp.render.fps / comp.render.fps_base)) if comp else 30
    frames = [int(comp.frame_start), int(comp.frame_end)] if comp else [0, 89]
    resolution = [int(comp.render.resolution_x), int(comp.render.resolution_y)] if comp else [1920, 1080]
    opts = {
        "seed": int(plan.get("seed", spec.get("seed", 0))),
        "fps": fps, "frames": frames, "resolution": resolution,
        "engine": "eevee", "samples": 32, "glare": True,
        "view_transform": "AgX", "transparent": False,
    }
    opts.update(spec.get("options") or {})
    set_scene.render.fps = int(opts["fps"])
    set_scene.frame_start, set_scene.frame_end = int(opts["frames"][0]), int(opts["frames"][1])
    set_scene.frame_set(int(opts["frames"][0]))
    rt = mgcore.Runtime(opts, scene=set_scene)
    results = []
    for index, step in enumerate(spec.get("ops") or []):
        op_name = step.get("op")
        op_spec = mgcore.get_op(op_name)
        params = mgcore.resolve_params(op_spec, dict(step.get("params") or {}))
        started = time.time()
        summary = op_spec.fn(rt, **params)
        if not isinstance(summary, dict):
            summary = {"value": summary}
        results.append({"index": index, "op": op_name, "params": params,
                        "summary": summary, "seconds": round(time.time() - started, 2)})
    return set_scene, results, opts


def run_plan(source, plan_path=None, overrides=None):
    """Execute a declarative Nemo plan and return a JSON-serialisable result.

    Relative paths inside the plan resolve against the repository root.
    """
    plan = load_plan(source)
    overrides = dict(overrides or {})
    base = REPO_ROOT
    if plan_path:
        base = REPO_ROOT
    ensure_nemo()
    if plan.get("open"):
        open_blend(_abs(plan["open"], base))
    elif plan.get("reset", True) and not overrides.get("keep_scene"):
        reset_blender(empty=True)
    result = {"ok": True, "mgkit": core.VERSION, "blender": bpy.app.version_string,
              "nemo": version(), "comp": None, "scene3d": None, "layers": [],
              "renders": [], "saved": None, "warnings": []}
    comp = None
    comp_spec = plan.get("comp")
    if isinstance(comp_spec, str):
        comp = get_comp(comp_spec)
    elif isinstance(comp_spec, dict):
        comp = new_comp(comp_spec)
    elif plan.get("layers") or plan.get("scene3d"):
        comp = new_comp({"name": plan.get("comp_name") or "Comp 1",
                         "preset": plan.get("preset", "16_9"),
                         "rate": plan.get("rate", "25"),
                         "seconds": plan.get("seconds", 3)})
    if comp is not None:
        result["comp"] = comp.name
    # --- 3D set (mgkit ops) -> placed into the comp via decor PLACE
    set_scene = None
    scene3d_spec = plan.get("scene3d")
    if scene3d_spec:
        set_scene, scene_results, opts3d = _run_scene3d(scene3d_spec, comp, plan, base)
        result["scene3d"] = {"name": set_scene.name, "ops": scene_results,
                             "frames": opts3d["frames"], "fps": opts3d["fps"],
                             "resolution": opts3d["resolution"]}
        if comp is not None and scene3d_spec.get("place", True):
            place_scene(comp, set_scene.name, colors=scene3d_spec.get("colors"),
                        depth=scene3d_spec.get("depth"))
            result["scene3d"]["placed"] = True
    # --- explicit decor block
    decor_spec = plan.get("decor")
    if decor_spec and comp is not None:
        place_scene(comp, decor_spec.get("scene") or (set_scene.name if set_scene else None),
                    colors=decor_spec.get("colors"), depth=decor_spec.get("depth"))
    # --- layers
    if plan.get("layers"):
        if comp is None:
            raise NemoError("plan has layers but no comp; add a \"comp\" block")
        for lspec in plan["layers"]:
            obj = add_layer(comp, lspec)
            result["layers"].append({"name": obj.name, "type": obj.type,
                                     "effects": _fx_stack(obj)})
    # --- jsx
    jsx = plan.get("jsx")
    if jsx:
        if isinstance(jsx, str):
            jsx = [jsx]
        result["jsx"] = []
        for item in jsx:
            jpath = item.get("path") if isinstance(item, dict) else item
            result["jsx"].append(run_jsx(_abs(jpath, base)))
    # --- save (before render so the project is safe even if a render fails)
    save_path = overrides.get("save") or plan.get("save")
    if save_path:
        result["saved"] = save_blend(_abs(save_path, base))
    # --- render
    render_spec = dict(plan.get("render") or {})
    if overrides.get("render"):
        render_spec["path"] = overrides["render"]
    if overrides.get("frame") is not None:
        render_spec["frames"] = [int(overrides["frame"])]
    if overrides.get("percent") is not None:
        render_spec["percent"] = int(overrides["percent"])
    if render_spec and render_spec.get("path"):
        rcomp = render_spec.get("comp") or (comp.name if comp else None)
        kind = str(render_spec.get("kind", "PNG")).upper()
        rpath = _abs(render_spec["path"], base)
        if kind in MOVIE_KINDS or (kind == "PNG" and render_spec.get("sequence")):
            info = render_movie(
                rcomp, rpath, kind=kind,
                size=str(render_spec.get("percent", render_spec.get("size", "100"))),
                image=str(render_spec.get("image", "PNG8")),
                span=str(render_spec.get("span", "COMP")),
                finesse=str(render_spec.get("finesse", "AUTO")),
                moteur=str(render_spec.get("moteur", "AUTO")),
            )
            result["renders"].append(info)
        else:
            frames = render_spec.get("frames")
            if frames is None:
                frames = [render_spec.get("frame", 0)]
            if not isinstance(frames, (list, tuple)):
                frames = [frames]
            frames = [int(f) for f in frames]
            percent = int(render_spec.get("percent", render_spec.get("size", 100)))
            for f in frames:
                if "{frame}" in rpath:
                    out = rpath.replace("{frame}", f"{f:04d}")
                elif len(frames) > 1:
                    stem, ext = os.path.splitext(rpath)
                    out = f"{stem}_{f:04d}{ext}"
                else:
                    out = rpath
                result["renders"].append(render_still(rcomp, out, frame=f, percent=percent))
    if plan.get("state") or overrides.get("state"):
        result["state"] = state(comp.name if comp else None)
    return result


def presets(word=""):
    """List example plans from examples/nemo/presets.json (optionally filtered)."""
    path = os.path.join(REPO_ROOT, "examples", "nemo", "presets.json")
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    items = data.get("presets", data) if isinstance(data, dict) else data
    word = str(word or "").lower()
    out = []
    for item in items:
        if word and word not in json.dumps(item, ensure_ascii=False).lower():
            continue
        entry = dict(item)
        if entry.get("plan"):
            entry["plan"] = _abs(entry["plan"])
        if entry.get("render"):
            entry["render"] = _abs(entry["render"])
        out.append(entry)
    return out


def check():
    """Status probe: is Nemo Kit available and which version?"""
    info = {"blender": bpy.app.version_string, "nemo_available": False,
            "module": None, "version": None, "effects": 0, "commands": 0}
    try:
        mod = ensure_nemo()
        info["nemo_available"] = True
        info["module"] = mod
        info["version"] = version()
        try:
            info["effects"] = len(kit("fx_table").FX)
        except Exception:
            pass
        try:
            info["commands"] = len([n for n in dir(bpy.ops.nemo_kit) if not n.startswith("_")])
        except Exception:
            pass
        info["js"] = bool(kit("js").available())
    except Exception as exc:
        info["error"] = str(exc)
    return info
