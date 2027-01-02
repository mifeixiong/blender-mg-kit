"""Helpers for the DSH ``blender_py`` (persistent GUI kernel) channel.

Unlike the headless entry, these functions NEVER reset the scene.  The agent
imports the repo path once in the persistent kernel, then calls functions
step by step and looks at the result with ``blender_see`` / ``blender_py(see=True)``.

Example (in blender_py):

    import sys; sys.path.insert(0, r"E:/code/blender-mg-kit")
    from mgkit.adapters import dsh_live
    dsh_live.status()
    dsh_live.plan(r"E:/code/blender-mg-kit/examples/nemo/title_card.json")
    dsh_live.run("camera_move", {"move": "orbit_right", "distance": 9.6})
    dsh_live.state()
"""
import os
import time

import bpy

from mgkit import core, nemo


def _scene_options(scene, options=None):
    opts = {
        "seed": 0,
        "fps": int(round(scene.render.fps / scene.render.fps_base)),
        "frames": [int(scene.frame_start), int(scene.frame_end)],
        "resolution": [int(scene.render.resolution_x), int(scene.render.resolution_y)],
        "engine": "eevee", "samples": 32, "glare": True,
        "view_transform": "AgX", "transparent": False,
    }
    opts.update(options or {})
    return opts


def status():
    """Report Blender, Nemo Kit and the current scene without changing anything."""
    info = nemo.check()
    try:
        info["scene"] = bpy.context.scene.name
        info["objects"] = len(bpy.context.scene.objects)
        info["comps"] = [s.name for s in nemo.comp_scenes()]
    except Exception as exc:
        info["scene_error"] = str(exc)
    return info


def state(comp=None, include_keys=True):
    """Read Nemo comp state (same payload as ``nemo state``)."""
    return nemo.state(comp, include_keys=include_keys)


def catalog(what="effects", word=""):
    return nemo.catalog(what, word)


def plan(source, overrides=None, reset=None):
    """Apply a Nemo plan in the CURRENT Blender session (no factory reset).

    By default the scene is kept; pass ``reset=True`` or a plan with
    ``"reset": true`` to start from an empty factory scene.
    """
    plan_data = nemo.load_plan(source)
    if reset is not None:
        plan_data["reset"] = bool(reset)
    elif "reset" not in plan_data:
        plan_data["reset"] = False
    ov = dict(overrides or {})
    if not plan_data.get("reset"):
        ov["keep_scene"] = True
    return nemo.run_plan(plan_data, overrides=ov)


def run(op, params=None, options=None):
    """Run one mgkit 3D op in the CURRENT scene (no reset, no render)."""
    from mgkit.ops import load_ops
    load_ops()
    scene = bpy.context.scene
    spec = core.get_op(op)
    resolved = core.resolve_params(spec, dict(params or {}))
    rt = core.Runtime(_scene_options(scene, options), scene=scene)
    started = time.time()
    summary = spec.fn(rt, **resolved)
    if not isinstance(summary, dict):
        summary = {"value": summary}
    return {"ok": True, "op": op, "params": resolved, "summary": summary,
            "seconds": round(time.time() - started, 2),
            "scene": scene.name, "objects": len(scene.objects)}


def recipe(steps, options=None):
    """Run several mgkit ops in the CURRENT scene; returns per-step results."""
    results = []
    for i, step in enumerate(steps or []):
        item = run(step.get("op"), step.get("params"), options)
        item["index"] = i
        results.append(item)
    return {"ok": True, "steps": results, "scene": bpy.context.scene.name}


def render_set(path, frame=None, engine="eevee", samples=32, resolution=None,
               glare=True, transparent=False):
    """Render the CURRENT 3D scene with mgkit.render (Set preview, not a Nemo comp)."""
    from mgkit import render
    scene = bpy.context.scene
    frames = [int(frame) if frame is not None else int(scene.frame_current)]
    res = resolution or [int(scene.render.resolution_x), int(scene.render.resolution_y)]
    written = render.render_frames(scene, os.path.abspath(path), frames, engine=engine,
                                   samples=samples, resolution=res, glare=glare,
                                   transparent=transparent)
    return {"ok": True, "renders": written}
