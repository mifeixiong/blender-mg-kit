"""mgkit.ops.camera — camera motion & lens ops (AE: Twitch, EasyCam, Fast Bokeh).

Ops:
  camera_shake  additive F-Curve noise on the camera (handheld / twitch / impact)
  camera_move   EasyCam-style preset moves baked to keyframes with easing
  dof           depth of field / bokeh on the active camera

All three ops are headless-safe, idempotent, and compose: run camera_move first, then
camera_shake (move rebuilds the camera's location/rotation curves), and dof any time.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

from mgkit import core


# ---------------------------------------------------------------------------
# Action / F-Curve helpers (Blender 4.4+ slotted actions; 5.x removed Action.fcurves)
# ---------------------------------------------------------------------------

def _slot_channelbags(obj):
    """Return the F-Curve channelbags that belong to *obj*'s current action slot."""
    ad = getattr(obj, "animation_data", None)
    if ad is None or ad.action is None:
        return []
    act = ad.action
    slot = getattr(ad, "action_slot", None)
    bags = []
    if hasattr(act, "layers"):
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    if slot is None or bag.slot == slot:
                        bags.append(bag)
    elif hasattr(act, "fcurves"):  # legacy (< 4.4)
        bags.append(act)
    return bags


def _fcurves(obj):
    out = []
    for bag in _slot_channelbags(obj):
        out.extend(bag.fcurves)
    return out


def _find_fcurve(obj, data_path, index):
    for fc in _fcurves(obj):
        if fc.data_path == data_path and fc.array_index == index:
            return fc
    return None


def _remove_fcurves(obj, data_paths):
    removed = 0
    for bag in _slot_channelbags(obj):
        for fc in list(bag.fcurves):
            if fc.data_path in data_paths:
                bag.fcurves.remove(fc)
                removed += 1
    return removed


def _write_fcurve(fc, frames, values, interpolation="LINEAR"):
    """Replace the keyframes of *fc* with the given samples."""
    pts = fc.keyframe_points
    n = len(frames)
    if len(pts) < n:
        pts.add(n - len(pts))
    while len(pts) > n:
        pts.remove(pts[-1])
    for i in range(n):
        pt = pts[i]
        pt.co = (float(frames[i]), float(values[i]))
        pt.interpolation = interpolation
        pt.handle_left_type = "AUTO_CLAMPED"
        pt.handle_right_type = "AUTO_CLAMPED"
    fc.update()


def _rotation_path(cam):
    mode = cam.rotation_mode
    if mode == "QUATERNION":
        return "rotation_quaternion", 4
    if mode == "AXIS_ANGLE":
        return "rotation_axis_angle", 4
    return "rotation_euler", 3


# ---------------------------------------------------------------------------
# camera_shake — Twitch-style additive camera shake
# ---------------------------------------------------------------------------

_SHAKE_PRESETS = {
    "handheld": {"strength": 0.04, "rotation": 0.35, "scale": 22.0, "speed": 1.0, "depth": 1, "impact": False},
    "twitch": {"strength": 0.14, "rotation": 3.2, "scale": 1.4, "speed": 1.0, "depth": 1, "impact": False},
    "impact": {"strength": 0.5, "rotation": 4.5, "scale": 1.6, "speed": 1.0, "depth": 2, "impact": True},
}


@core.register(
    "camera_shake",
    group="camera",
    summary="Twitch-style camera shake: adds Noise F-Modifiers (location + rotation) on top of the camera's keyed motion.",
    params={
        "mode": {"type": "enum", "choices": ["handheld", "twitch", "impact"], "default": "handheld",
                 "desc": "preset character: handheld = subtle drift, twitch = strong fast jitter, impact = one-shot decaying jolt"},
        "strength": {"type": "float", "default": -1.0, "min": -1.0, "max": 10.0,
                     "desc": "location amplitude in metres; -1 = use mode preset"},
        "rotation": {"type": "float", "default": -1.0, "min": -1.0, "max": 60.0,
                     "desc": "rotation amplitude in degrees; -1 = use mode preset"},
        "scale": {"type": "float", "default": -1.0, "min": -1.0, "max": 500.0,
                  "desc": "noise scale in frames (smaller = faster, choppier shake; like Blender Noise modifier Scale); -1 = use mode preset"},
        "speed": {"type": "float", "default": -1.0, "min": -1.0, "max": 20.0,
                  "desc": "frequency multiplier (effective noise scale = scale / speed); -1 = use mode preset"},
        "seed": {"type": "int", "default": 0, "desc": "extra local seed for the per-axis noise offsets"},
        "channels": {"type": "enum", "choices": ["both", "location", "rotation"], "default": "both",
                     "desc": "which camera channels receive the noise"},
        "impact_time": {"type": "float", "default": 0.0, "min": 0.0, "max": 600.0,
                        "desc": "impact mode only: seconds after scene start when the jolt hits"},
        "impact_length": {"type": "float", "default": 0.8, "min": 0.1, "max": 30.0,
                          "desc": "impact mode only: seconds the jolt takes to decay back to the keyed motion"},
    },
    example={"mode": "twitch", "strength": 0.14, "rotation": 3.2, "scale": 1.4, "seed": 0},
    notes=(
        "AE origin: Twitch / Wiggle. Adds FModifier 'NOISE' (blend ADD) to the camera's location and "
        "rotation F-Curves so the shake layers on top of existing keyframes. If a channel has no keys yet, "
        "start/end keys are inserted first so the camera stays put without the noise. "
        "impact mode restricts the modifier to a decaying window [impact_time, impact_time + impact_length] "
        "seconds after scene.frame_start. Re-running replaces the previous MG_Shake modifiers (idempotent). "
        "Run camera_move BEFORE camera_shake in a recipe: camera_move rebuilds the location/rotation curves."
    ),
)
def op_camera_shake(rt, mode="handheld", strength=-1.0, rotation=-1.0, scale=-1.0, speed=-1.0,
                    seed=0, channels="both", impact_time=0.0, impact_length=0.8):
    scene = rt.scene
    cam = rt.get_camera()
    preset = _SHAKE_PRESETS[mode]
    eff_strength = preset["strength"] if strength < 0 else strength
    eff_rotation = preset["rotation"] if rotation < 0 else rotation
    eff_scale = preset["scale"] if scale < 0 else scale
    eff_speed = preset["speed"] if speed < 0 else speed
    eff_speed = max(eff_speed, 1e-3)
    eff_scale = max(eff_scale / eff_speed, 0.05)
    depth = preset["depth"]
    impact = bool(preset["impact"])

    fps = float(scene.render.fps or 30)
    start, end = int(scene.frame_start), int(scene.frame_end)
    if end <= start:
        end = start + 1
    impact_f0 = start + impact_time * fps
    impact_f1 = impact_f0 + impact_length * fps

    rot_path, rot_count = _rotation_path(cam)
    needed = []
    if channels in ("both", "location"):
        needed += [("location", i) for i in range(3)]
    if channels in ("both", "rotation"):
        needed += [(rot_path, i) for i in range(rot_count)]

    # 1) make sure every targeted channel has a base curve (so the noise is additive, not a jump)
    scene.frame_set(start)
    existing = {(fc.data_path, fc.array_index) for fc in _fcurves(cam)}
    added_keys = 0
    for path, idx in needed:
        if (path, idx) not in existing:
            cam.keyframe_insert(data_path=path, index=idx, frame=start)
            cam.keyframe_insert(data_path=path, index=idx, frame=end)
            added_keys += 1

    # 2) (re)build the noise modifiers; drop any previous MG_Shake on ALL camera curves first
    #    (so switching mode / channels never leaves a stale shake behind)
    for fc in _fcurves(cam):
        if fc.data_path in ("location", rot_path):
            for old in list(fc.modifiers):
                if old.name.startswith("MG_Shake"):
                    fc.modifiers.remove(old)
    rng = rt.rng("camera_shake:%d:%s" % (int(seed), mode))
    modifiers = 0
    for path, idx in needed:
        fc = _find_fcurve(cam, path, idx)
        if fc is None:
            continue
        mod = fc.modifiers.new("NOISE")
        mod.name = "MG_Shake_%s" % mode
        mod.blend_type = "ADD"
        is_rot = path != "location"
        amp = math.radians(eff_rotation) if is_rot else eff_strength
        if is_rot and idx == 2:
            amp *= 0.6  # less roll than pitch/yaw
        if not is_rot and idx == 2:
            amp *= 0.8  # slightly less vertical bounce
        mod.strength = float(amp)
        mod.scale = float(eff_scale * rng.uniform(0.88, 1.12))
        mod.phase = float(rng.uniform(-100.0, 100.0))
        mod.offset = float(rng.uniform(-100.0, 100.0))
        mod.depth = int(depth)
        mod.roughness = 0.5
        mod.lacunarity = 2.0
        if impact:
            mod.use_restricted_range = True
            mod.frame_start = float(impact_f0)
            mod.frame_end = float(impact_f1)
            mod.blend_in = float(max(0.0, min(2.0, 0.08 * impact_length * fps)))
            mod.blend_out = float(0.8 * impact_length * fps)
        else:
            mod.use_restricted_range = False
        modifiers += 1

    scene.frame_set(int(scene.frame_current))
    summary = {
        "camera": cam.name,
        "mode": mode,
        "strength": round(eff_strength, 4),
        "rotation": round(eff_rotation, 4),
        "scale": round(eff_scale, 4),
        "depth": depth,
        "seed": int(seed),
        "channels": channels,
        "modifiers": modifiers,
        "added_base_keys": added_keys,
    }
    if impact:
        summary["impact_range"] = [round(impact_f0, 2), round(impact_f1, 2)]
    return summary


# ---------------------------------------------------------------------------
# camera_move — EasyCam-style preset moves
# ---------------------------------------------------------------------------

_EASE_NAMES = ["in_out", "in", "out", "linear", "expo_in", "expo_out", "expo_in_out", "sine_in_out"]
_MOVE_NAMES = ["push_in", "pull_out", "orbit_left", "orbit_right", "dolly_left", "dolly_right",
               "crane_up", "crane_down", "whip_pan"]


def _ease(kind, t):
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    if kind == "linear":
        return t
    if kind == "in_out":
        return t * t * (3.0 - 2.0 * t)
    if kind == "in":
        return t * t * t
    if kind == "out":
        return 1.0 - (1.0 - t) ** 3
    if kind == "expo_in":
        return 2.0 ** (10.0 * t - 10.0)
    if kind == "expo_out":
        return 1.0 - 2.0 ** (-10.0 * t)
    if kind == "expo_in_out":
        if t < 0.5:
            return (2.0 ** (20.0 * t - 10.0)) * 0.5
        return (2.0 - 2.0 ** (-20.0 * t + 10.0)) * 0.5
    if kind == "sine_in_out":
        return 0.5 - 0.5 * math.cos(math.pi * t)
    return t * t * (3.0 - 2.0 * t)


def _rot_z(v, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return Vector((v.x * c - v.y * s, v.x * s + v.y * c, v.z))


def _default_pose(target, distance, height, azimuth):
    d = max(float(distance), 0.1)
    h = max(-0.98 * d, min(0.98 * d, float(height)))
    r = math.sqrt(max(d * d - h * h, 1e-6))
    az = math.radians(float(azimuth))
    return target + Vector((r * math.sin(az), -r * math.cos(az), h))


@core.register(
    "camera_move",
    group="camera",
    summary="EasyCam-style preset camera move (push/pull, orbit, dolly, crane, whip pan) baked to eased keyframes with per-key look-at.",
    params={
        "move": {"type": "enum", "choices": _MOVE_NAMES, "default": "push_in",
                 "desc": "preset move; push/pull use amount, orbit/whip_pan use angle (deg), dolly/crane use amount"},
        "target": {"type": "vector", "length": 3, "default": [0.0, 0.0, 0.0],
                   "desc": "point the camera aims at (and orbits around)"},
        "distance": {"type": "float", "default": 10.0, "min": 0.1, "max": 500.0,
                     "desc": "start distance from target when origin=default"},
        "height": {"type": "float", "default": 3.0, "min": -500.0, "max": 500.0,
                   "desc": "start camera height above target when origin=default"},
        "azimuth": {"type": "float", "default": 30.0, "min": -360.0, "max": 360.0,
                    "desc": "horizontal placement around target when origin=default (deg; 0 = on the -Y axis, positive = toward +X)"},
        "amount": {"type": "float", "default": 0.35, "min": 0.01, "max": 5.0,
                   "desc": "push_in/pull_out: fraction of the target distance to travel; dolly/crane: travel = distance * amount"},
        "angle": {"type": "float", "default": 30.0, "min": 0.0, "max": 360.0,
                  "desc": "orbit_left/right: arc swept around target (deg); whip_pan: yaw sweep (deg, positive = pan right)"},
        "lens": {"type": "float", "default": 0.0, "min": 0.0, "max": 300.0,
                 "desc": "focal length in mm; 0 = keep the camera's current lens"},
        "duration": {"type": "float", "default": 3.0, "min": 0.05, "max": 120.0, "desc": "move duration in seconds"},
        "ease": {"type": "enum", "choices": _EASE_NAMES, "default": "in_out",
                 "desc": "easing curve: in_out (smoothstep), in, out, linear, expo_in/out/in_out, sine_in_out"},
        "origin": {"type": "enum", "choices": ["current", "default"], "default": "current",
                   "desc": "current = start from the camera's current position (evaluated at start_frame); default = place at target/distance/height/azimuth"},
        "start_frame": {"type": "int", "default": 0, "min": 0, "max": 100000,
                        "desc": "first frame of the move; 0 = scene.frame_start"},
    },
    example={"move": "orbit_right", "target": [0, 0, 0.8], "angle": 35, "duration": 3.0, "ease": "in_out", "lens": 50},
    notes=(
        "AE origin: EasyCam / standard camera moves. The path is sampled every 1-4 frames and written as "
        "location + rotation_euler keyframes (LINEAR between samples) with the easing curve already applied "
        "to the progress, and the rotation is re-baked with look-at at every key so orbits keep the target "
        "centred. Replaces the camera's previous location/rotation curves (run camera_shake AFTER camera_move). "
        "Extends scene.frame_end if the move runs past it. origin=current re-aims the camera at target on frame 1."
    ),
)
def op_camera_move(rt, move="push_in", target=(0.0, 0.0, 0.0), distance=10.0, height=3.0, azimuth=30.0,
                   amount=0.35, angle=30.0, lens=0.0, duration=3.0, ease="in_out", origin="current",
                   start_frame=0):
    scene = rt.scene
    fps = float(scene.render.fps or 30)
    f0 = int(start_frame) if start_frame > 0 else int(scene.frame_start)
    total = max(1, int(round(float(duration) * fps)))
    f1 = f0 + total
    target = Vector(target)

    cam = rt.get_camera()
    scene.frame_set(f0)
    bpy.context.view_layer.update()
    mw = cam.matrix_world.copy()
    p_cur = mw.translation.copy()
    fwd_cur = (mw.to_3x3() @ Vector((0.0, 0.0, -1.0)))
    if fwd_cur.length < 1e-8:
        fwd_cur = Vector((0.0, 1.0, 0.0))
    fwd_cur.normalize()

    if origin == "default" or (p_cur - target).length < 1e-3:
        p0 = _default_pose(target, distance, height, azimuth)
    else:
        p0 = p_cur.copy()
    dist0 = (p0 - target).length
    if dist0 < 1e-3:
        p0 = _default_pose(target, distance, height, azimuth)
        dist0 = (p0 - target).length
    to_target = (target - p0).normalized()

    # start/end poses and the position path for the chosen preset
    p1 = p0.copy()
    fixed_look = True
    orbit_deg = 0.0
    if move == "push_in":
        p1 = target + (p0 - target) * max(0.05, 1.0 - amount)
    elif move == "pull_out":
        p1 = target + (p0 - target) * (1.0 + amount)
    elif move == "orbit_left":
        orbit_deg = -angle
        p1 = target + _rot_z(p0 - target, orbit_deg)
    elif move == "orbit_right":
        orbit_deg = angle
        p1 = target + _rot_z(p0 - target, orbit_deg)
    elif move in ("dolly_left", "dolly_right"):
        right = to_target.cross(Vector((0.0, 0.0, 1.0)))
        if right.length < 1e-4:
            right = Vector((1.0, 0.0, 0.0))
        right.normalize()
        shift = right * (dist0 * amount)
        p1 = p0 - shift if move == "dolly_left" else p0 + shift
    elif move == "crane_up":
        p1 = p0 + Vector((0.0, 0.0, dist0 * amount))
    elif move == "crane_down":
        p1 = p0 + Vector((0.0, 0.0, -dist0 * amount))
    elif move == "whip_pan":
        fixed_look = False
        dir0 = fwd_cur if origin == "current" else to_target
        look_dist = max(dist0, 1.0)
    else:  # pragma: no cover - enum validated by core
        raise core.ParamError("unknown camera move %r" % move)

    # rebuild the camera's location / rotation curves from scratch
    cam.rotation_mode = "XYZ"
    _remove_fcurves(cam, {"location", "rotation_euler", "rotation_quaternion", "rotation_axis_angle"})
    if lens > 0:
        cam.data.lens = float(lens)

    step = max(1, min(4, int(round(total / 60.0)) or 1))
    frames = list(range(f0, f1, step))
    if frames[-1] != f1:
        frames.append(f1)

    locs, rots = [], []
    prev_euler = None
    for f in frames:
        t = (f - f0) / float(total)
        e = _ease(ease, t)
        if orbit_deg:
            loc = target + _rot_z(p0 - target, orbit_deg * e)
        else:
            loc = p0.lerp(p1, e)
        if fixed_look:
            look = target
        else:
            look = p0 + _rot_z(dir0 * look_dist, -angle * e)
        d = look - loc
        if d.length < 1e-6:
            d = Vector((0.0, 1.0, 0.0))
        eul = d.to_track_quat("-Z", "Y").to_euler("XYZ")
        if prev_euler is not None:
            eul.make_compatible(prev_euler)
        prev_euler = eul
        locs.append(loc)
        rots.append(eul)

    # create the action/slot/curves with one insert, then bulk-fill the samples
    cam.location = locs[0]
    cam.rotation_euler = rots[0]
    cam.keyframe_insert(data_path="location", frame=f0)
    cam.keyframe_insert(data_path="rotation_euler", frame=f0)
    for i in range(3):
        fc = _find_fcurve(cam, "location", i)
        if fc is not None:
            _write_fcurve(fc, frames, [v[i] for v in locs])
        fc = _find_fcurve(cam, "rotation_euler", i)
        if fc is not None:
            _write_fcurve(fc, frames, [v[i] for v in rots])

    if f1 > scene.frame_end:
        scene.frame_end = f1
    scene.frame_set(f0)

    return {
        "camera": cam.name,
        "move": move,
        "origin": origin,
        "ease": ease,
        "start_frame": f0,
        "end_frame": f1,
        "keys": len(frames),
        "start_location": [round(v, 4) for v in p0],
        "end_location": [round(v, 4) for v in p1],
        "start_rotation": [round(v, 4) for v in rots[0]],
        "end_rotation": [round(v, 4) for v in rots[-1]],
        "lens": round(cam.data.lens, 2),
    }


# ---------------------------------------------------------------------------
# dof — depth of field / bokeh
# ---------------------------------------------------------------------------

@core.register(
    "dof",
    group="camera",
    summary="Enable depth of field / bokeh on the active camera (focus object or distance, f-stop, aperture blades).",
    params={
        "focus_object": {"type": "str", "default": "",
                         "desc": "object name to focus on (overrides focus_distance); empty = none"},
        "focus_distance": {"type": "float", "default": 0.0, "min": 0.0, "max": 10000.0,
                           "desc": "focus distance in metres; 0 = auto (distance to the world origin projected on the view axis)"},
        "fstop": {"type": "float", "default": 2.8, "min": 0.1, "max": 64.0,
                  "desc": "aperture f-stop; smaller = shallower focus / bigger bokeh"},
        "blades": {"type": "int", "default": 7, "min": 0, "max": 16,
                   "desc": "aperture blade count for polygonal bokeh; 0 = perfectly circular"},
        "rotation": {"type": "float", "default": 0.0, "min": -360.0, "max": 360.0,
                     "desc": "aperture blade rotation in degrees"},
        "ratio": {"type": "float", "default": 1.0, "min": 0.1, "max": 10.0,
                  "desc": "anamorphic aperture aspect ratio (1 = round bokeh)"},
    },
    example={"focus_object": "", "focus_distance": 9.0, "fstop": 1.4, "blades": 7},
    notes=(
        "AE origin: Fast Bokeh / Camera Lens Blur. Sets camera.data.dof (use_dof, focus_object / "
        "focus_distance, aperture_fstop, aperture_blades, rotation, ratio). focus_object wins when it names "
        "an existing object; focus_distance=0 with no object auto-focuses on the world origin along the view "
        "axis. Works in EEVEE and Cycles; visible bokeh needs bright small highlights behind the focus plane. "
        "Idempotent: re-running just updates the camera DOF settings."
    ),
)
def op_dof(rt, focus_object="", focus_distance=0.0, fstop=2.8, blades=7, rotation=0.0, ratio=1.0):
    scene = rt.scene
    cam = rt.get_camera()
    dof = cam.data.dof
    dof.use_dof = True
    dof.aperture_fstop = float(fstop)
    dof.aperture_blades = int(blades)
    dof.aperture_rotation = math.radians(float(rotation))
    dof.aperture_ratio = float(ratio)

    scene.frame_set(int(scene.frame_current))
    bpy.context.view_layer.update()
    cam_loc = cam.matrix_world.translation.copy()

    focus_mode = "distance"
    if focus_object:
        obj = bpy.data.objects.get(focus_object)
        if obj is None:
            names = sorted(o.name for o in scene.objects if o.type == "MESH")[:30]
            raise core.ParamError(
                "focus_object %r not found; mesh objects in scene: %s" % (focus_object, names or "none")
            )
        dof.focus_object = obj
        focus_mode = "object"
        focus_distance = (obj.matrix_world.translation - cam_loc).length
    elif focus_distance > 0:
        dof.focus_object = None
        dof.focus_distance = float(focus_distance)
        focus_mode = "distance"
    else:
        dof.focus_object = None
        fwd = cam.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))
        if fwd.length < 1e-8:
            fwd = Vector((0.0, 1.0, 0.0))
        fwd.normalize()
        d = (-cam_loc).dot(fwd)
        if d <= 0.05:
            d = dof.focus_distance if dof.focus_distance > 0.05 else 10.0
        dof.focus_distance = float(d)
        focus_distance = float(d)
        focus_mode = "auto_origin"
    if dof.focus_object is not None and focus_mode == "object":
        dof.focus_distance = float(focus_distance)

    return {
        "camera": cam.name,
        "focus_mode": focus_mode,
        "focus_object": dof.focus_object.name if dof.focus_object else None,
        "focus_distance": round(float(focus_distance), 3),
        "fstop": float(fstop),
        "blades": int(blades),
        "use_dof": bool(dof.use_dof),
    }
