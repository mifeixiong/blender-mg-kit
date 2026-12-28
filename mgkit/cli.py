"""mgkit.cli — the single agent-facing entry point.

Run inside Blender (headless or GUI):

    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- catalog
    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- describe plexus
    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- run plexus --params '{"count": 80}' --render out.png --frame 30 --json
    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- recipe examples/recipes/plexus_demo.json --render out.png

The machine-readable result is printed on one line prefixed with MGKIT_RESULT.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import bpy  # noqa: E402  (only importable inside Blender)

from mgkit import VERSION, core, render  # noqa: E402
from mgkit.ops import load_ops  # noqa: E402

load_ops()

HELP = """mgkit {version} — agent-friendly Blender motion-graphics ops

Usage (inside Blender):
  blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- <command> [options]

Commands:
  catalog                       Print every op with its parameter schema (JSON).
  describe <op>                 Print one op's schema (JSON).
  run <op> [--params JSON] [--set k=v ...]
  recipe <file.json>            Run a recipe: {{"steps": [{{"op": ..., "params": {{...}}}}]}}

Common options:
  --save PATH                   Save the resulting .blend
  --render PATH                 Render a PNG (use {{frame}} or --render-frames for sequences)
  --frame N                     Frame to render (default 1)
  --render-frames 1,30,60       Render several frames (multi-frame paths get _0001 suffix)
  --engine eevee|cycles|workbench   (default eevee)
  --samples N                   (default 32)
  --resolution WxH              (default 1280x720)
  --fps N                       (default 30)
  --frames A-B                  Scene frame range (default 1-150)
  --seed N                      Deterministic seed (default 0)
  --no-glare                    Disable compositor bloom
  --view-transform AgX|Standard|Filmic
  --transparent                 Transparent film (RGBA PNG, for AE compositing)
  --report PATH                 Also write the JSON result to a file
  --json                        Print only the result JSON (plus MGKIT_RESULT marker)
""".format(version=VERSION)


def _parse_set_value(text):
    try:
        return json.loads(text)
    except Exception:
        return text


def _parse_kv(items):
    out = {}
    for item in items or []:
        if "=" not in item:
            raise core.ParamError(f"--set expects key=value, got {item!r}")
        key, _, value = item.partition("=")
        out[key.strip()] = _parse_set_value(value)
    return out


def _parse_resolution(text):
    if isinstance(text, (list, tuple)):
        return [int(text[0]), int(text[1])]
    parts = str(text).lower().replace("×", "x").split("x")
    if len(parts) != 2:
        raise core.ParamError(f"--resolution expects WxH, got {text!r}")
    return [int(parts[0]), int(parts[1])]


def _parse_frame_range(text):
    if isinstance(text, (list, tuple)):
        return [int(text[0]), int(text[1])]
    parts = str(text).split("-")
    if len(parts) == 1:
        return [int(parts[0]), int(parts[0])]
    if len(parts) == 2:
        return [int(parts[0]), int(parts[1])]
    raise core.ParamError(f"--frames expects A-B, got {text!r}")


def _add_common(parser):
    parser.add_argument("--save", default=None)
    parser.add_argument("--render", default=None)
    parser.add_argument("--render-frames", default=None)
    parser.add_argument("--frame", type=int, default=None)
    parser.add_argument("--engine", default=None, choices=["eevee", "cycles", "workbench"])
    parser.add_argument("--samples", type=int, default=None)
    parser.add_argument("--resolution", default=None)
    parser.add_argument("--fps", type=int, default=None)
    parser.add_argument("--frames", default=None)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--glare", dest="glare", action="store_true", default=None)
    parser.add_argument("--no-glare", dest="glare", action="store_false")
    parser.add_argument("--view-transform", default=None)
    parser.add_argument("--transparent", action="store_true", default=None)
    parser.add_argument("--report", default=None)
    parser.add_argument("--json", action="store_true", default=False)
    parser.add_argument("--keep-scene", action="store_true", default=False,
                        help="Do not reset to an empty factory scene before running")


def build_parser():
    parser = argparse.ArgumentParser(prog="mgkit", add_help=True)
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("catalog")
    p_desc = sub.add_parser("describe")
    p_desc.add_argument("op")

    p_run = sub.add_parser("run")
    p_run.add_argument("op")
    p_run.add_argument("--params", default=None, help="JSON object of op parameters")
    p_run.add_argument("--params-file", default=None)
    p_run.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    _add_common(p_run)

    p_recipe = sub.add_parser("recipe")
    p_recipe.add_argument("recipe")
    _add_common(p_recipe)
    return parser


def _emit(result, ns=None, error=False):
    marker = "MGKIT_ERROR" if error else "MGKIT_RESULT"
    text = json.dumps(result, ensure_ascii=False, default=str)
    print(marker + " " + text)
    report = getattr(ns, "report", None) if ns is not None else None
    if report:
        path = os.path.abspath(report)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2, default=str)
    return 0 if not error else 1


def _options(meta, ns):
    opts = {
        "seed": 0,
        "fps": 30,
        "frames": [1, 150],
        "resolution": [1280, 720],
        "engine": "eevee",
        "samples": 32,
        "glare": True,
        "view_transform": "AgX",
        "transparent": False,
    }
    opts.update({k: v for k, v in meta.items() if v is not None})
    if ns is not None:
        if ns.seed is not None:
            opts["seed"] = ns.seed
        if ns.fps is not None:
            opts["fps"] = ns.fps
        if ns.frames is not None:
            opts["frames"] = _parse_frame_range(ns.frames)
        if ns.resolution is not None:
            opts["resolution"] = _parse_resolution(ns.resolution)
        if ns.engine is not None:
            opts["engine"] = ns.engine
        if ns.samples is not None:
            opts["samples"] = ns.samples
        if ns.glare is not None:
            opts["glare"] = ns.glare
        if ns.view_transform is not None:
            opts["view_transform"] = ns.view_transform
        if ns.transparent is not None:
            opts["transparent"] = ns.transparent
    return opts


def _execute(steps, ns, meta=None):
    meta = dict(meta or {})
    opts = _options(meta, ns)
    if not getattr(ns, "keep_scene", False):
        bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = int(opts["fps"])
    scene.frame_start, scene.frame_end = int(opts["frames"][0]), int(opts["frames"][1])
    scene.frame_set(int(opts["frames"][0]))
    rt = core.Runtime(opts)

    results = []
    for index, step in enumerate(steps):
        name = step.get("op")
        raw = dict(step.get("params") or {})
        spec = core.get_op(name)
        params = core.resolve_params(spec, raw)
        started = time.time()
        summary = spec.fn(rt, **params)
        if not isinstance(summary, dict):
            summary = {"value": summary}
        results.append({
            "index": index,
            "op": name,
            "params": params,
            "summary": summary,
            "seconds": round(time.time() - started, 2),
        })

    scene = bpy.context.scene
    saved = None
    save_path = getattr(ns, "save", None) or meta.get("save")
    if save_path:
        saved = os.path.abspath(save_path)
        os.makedirs(os.path.dirname(saved) or ".", exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=saved, check_existing=False)

    rendered = []
    render_path = getattr(ns, "render", None)
    render_frames = None
    recipe_render = meta.get("render") or {}
    if not render_path and recipe_render.get("path"):
        render_path = recipe_render["path"]
        render_frames = recipe_render.get("frames")
    if render_path:
        if getattr(ns, "render_frames", None):
            render_frames = [int(x) for x in str(ns.render_frames).split(",") if x.strip()]
        elif getattr(ns, "frame", None) is not None:
            render_frames = [int(ns.frame)]
        elif render_frames:
            render_frames = [int(x) for x in render_frames]
        else:
            render_frames = [int(ns.frame) if getattr(ns, "frame", None) is not None else scene.frame_current]
        rendered = render.render_frames(
            scene, render_path, render_frames,
            engine=opts["engine"], samples=opts["samples"], resolution=opts["resolution"],
            glare=opts["glare"], view_transform=opts["view_transform"],
            transparent=opts["transparent"],
        )

    result = {
        "ok": True,
        "mgkit": VERSION,
        "blender": bpy.app.version_string,
        "options": {k: opts[k] for k in ("seed", "fps", "frames", "resolution", "engine", "samples")},
        "ops": results,
        "objects": len(bpy.context.scene.objects),
        "collections": [c.name for c in bpy.data.collections],
        "saved": saved,
        "renders": rendered,
    }
    if not getattr(ns, "json", False):
        print("[mgkit] done: %d op(s), %d object(s), saved=%s, rendered=%s" % (
            len(results), result["objects"], saved, rendered))
    return result


def cmd_run(ns):
    raw = {}
    if ns.params:
        raw.update(json.loads(ns.params))
    if ns.params_file:
        with open(ns.params_file, "r", encoding="utf-8-sig") as fh:
            raw.update(json.load(fh))
    raw.update(_parse_kv(ns.set))
    result = _execute([{"op": ns.op, "params": raw}], ns)
    return _emit(result, ns)


def cmd_recipe(ns):
    path = os.path.abspath(ns.recipe)
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    meta = {k: data[k] for k in ("fps", "frames", "resolution", "seed", "render", "save") if k in data}
    steps = data.get("steps") or []
    if not steps:
        raise core.ParamError(f"recipe {path} has no steps")
    result = _execute(steps, ns, meta)
    result["recipe"] = path
    return _emit(result, ns)


def main(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(HELP)
        return 0
    parser = build_parser()
    ns = parser.parse_args(argv)
    try:
        if ns.command == "catalog":
            payload = {
                "mgkit": VERSION,
                "blender": bpy.app.version_string,
                "groups": sorted({spec["group"] for spec in core.list_ops()}),
                "ops": core.list_ops(),
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        if ns.command == "describe":
            print(json.dumps(core.get_op(ns.op).describe(), ensure_ascii=False, indent=2))
            return 0
        if ns.command == "run":
            return cmd_run(ns)
        if ns.command == "recipe":
            return cmd_recipe(ns)
        parser.print_help()
        return 2
    except Exception as exc:  # noqa: BLE001 - report cleanly to the calling agent
        payload = {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc() if os.environ.get("MGKIT_DEBUG") else None,
        }
        _emit(payload, ns, error=True)
        if os.environ.get("MGKIT_DEBUG"):
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())