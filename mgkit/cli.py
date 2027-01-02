"""mgkit.cli — the single agent-facing entry point (Nemo-first).

Run inside Blender (headless or GUI):

    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- nemo check
    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- nemo apply examples/nemo/title_card.json --json
    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- nemo state
    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- nemo catalog effects glow
    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- nemo render out.png --comp Title --frame 12
    blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- nemo jsx examples/nemo/annonce.jsx --save out/annonce.blend

Legacy 3D "Set" ops (still supported, also available under the ``kit`` prefix):

    ... -- catalog | describe <op> | run <op> ... | recipe <file.json>

Machine-readable result line: ``MGKIT_RESULT {json}`` on success,
``MGKIT_ERROR {json}`` + exit code 1 on failure.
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

from mgkit import VERSION, core, nemo, render  # noqa: E402
from mgkit.ops import load_ops  # noqa: E402

load_ops()

HELP = """mgkit {version} — Nemo-first, agent-friendly motion graphics for Blender

Usage (inside Blender):
  blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- <command> [options]

Nemo Kit commands (primary):
  nemo check                         Report Blender / Nemo Kit version and status.
  nemo state [--comp NAME]           JSON state of comps, layers, effects and keyframes.
  nemo catalog [effects|commands] [word]   Nemo effect/command catalogue.
  nemo apply <plan.json>             Build a comp from a declarative plan (see examples/nemo/).
  nemo render <out> --comp NAME      Render a still PNG (or video with --kind MP4).
  nemo jsx <file.jsx> [--save out.blend]   Run an After-Effects-style .jsx headlessly.

3D Set ops (legacy, also under the "kit" prefix):
  catalog | describe <op> | run <op> [--params JSON] [--set k=v ...] | recipe <file.json>

Common options:
  --save PATH                   Save the resulting .blend
  --render PATH                 Render a PNG (legacy ops) / override plan render path
  --frame N                     Frame to render (default 1 for ops, plan default for Nemo)
  --render-frames 1,30,60       Render several frames (multi-frame paths get _0001 suffix)
  --engine eevee|cycles|workbench   (legacy ops, default eevee)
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
  --keep-scene                  Do not reset the scene before running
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

    # ---- legacy 3D Set ops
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

    # ---- Nemo Kit commands
    p_nemo = sub.add_parser("nemo", help="Nemo Kit commands")
    nsub = p_nemo.add_subparsers(dest="nemo_command")

    p_check = nsub.add_parser("check", help="Report Blender / Nemo Kit status")
    p_check.add_argument("--json", action="store_true", default=False)
    p_check.add_argument("--report", default=None)

    p_state = nsub.add_parser("state", help="JSON state of comps, layers, effects and keys")
    p_state.add_argument("--comp", default=None)
    p_state.add_argument("--project", default=None, help="Open this .blend first")
    p_state.add_argument("--no-keys", action="store_true", default=False)
    p_state.add_argument("--report", default=None)
    p_state.add_argument("--json", action="store_true", default=False)

    p_cat = nsub.add_parser("catalog", help="Nemo effects / commands catalogue")
    p_cat.add_argument("what", nargs="?", default="effects", choices=["effects", "commands", "effets"])
    p_cat.add_argument("word", nargs="?", default="")
    p_cat.add_argument("--report", default=None)
    p_cat.add_argument("--json", action="store_true", default=False)

    p_presets = nsub.add_parser("presets", help="List example plans / plugin-effect presets")
    p_presets.add_argument("word", nargs="?", default="")
    p_presets.add_argument("--report", default=None)
    p_presets.add_argument("--json", action="store_true", default=False)

    p_apply = nsub.add_parser("apply", help="Build a Nemo comp from a declarative plan")
    p_apply.add_argument("plan")
    p_apply.add_argument("--save", default=None)
    p_apply.add_argument("--render", default=None)
    p_apply.add_argument("--frame", type=int, default=None)
    p_apply.add_argument("--percent", type=int, default=None)
    p_apply.add_argument("--state", action="store_true", default=False)
    p_apply.add_argument("--report", default=None)
    p_apply.add_argument("--json", action="store_true", default=False)
    p_apply.add_argument("--keep-scene", action="store_true", default=False)

    p_jsx = nsub.add_parser("jsx", help="Run a .jsx script headlessly")
    p_jsx.add_argument("file")
    p_jsx.add_argument("--save", default=None)
    p_jsx.add_argument("--project", default=None, help="Open this .blend first")
    p_jsx.add_argument("--report", default=None)
    p_jsx.add_argument("--json", action="store_true", default=False)

    p_render = nsub.add_parser("render", help="Render a Nemo comp (PNG still or movie)")
    p_render.add_argument("out")
    p_render.add_argument("--comp", default=None)
    p_render.add_argument("--frame", type=int, default=None)
    p_render.add_argument("--percent", type=int, default=None)
    p_render.add_argument("--kind", default="PNG")
    p_render.add_argument("--size", default=None)
    p_render.add_argument("--image", default="PNG8")
    p_render.add_argument("--span", default="COMP")
    p_render.add_argument("--finesse", default="AUTO")
    p_render.add_argument("--moteur", default="AUTO")
    p_render.add_argument("--project", default=None, help="Open this .blend first")
    p_render.add_argument("--report", default=None)
    p_render.add_argument("--json", action="store_true", default=False)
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


# --------------------------------------------------------------------------- Nemo commands
def cmd_nemo_check(ns):
    info = nemo.check()
    if getattr(ns, "report", None):
        with open(os.path.abspath(ns.report), "w", encoding="utf-8") as fh:
            json.dump(info, fh, ensure_ascii=False, indent=2)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0 if info.get("nemo_available") else 1


def cmd_nemo_state(ns):
    if getattr(ns, "project", None):
        nemo.open_blend(ns.project)
    else:
        nemo.ensure_nemo()
    data = nemo.state(ns.comp, include_keys=not ns.no_keys)
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    if getattr(ns, "report", None):
        with open(os.path.abspath(ns.report), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2, default=str)
    return 0


def cmd_nemo_catalog(ns):
    data = nemo.catalog(ns.what, ns.word)
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    if getattr(ns, "report", None):
        with open(os.path.abspath(ns.report), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2, default=str)
    return 0


def cmd_nemo_presets(ns):
    data = nemo.presets(ns.word)
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    if getattr(ns, "report", None):
        with open(os.path.abspath(ns.report), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2, default=str)
    return 0


def cmd_nemo_apply(ns):
    overrides = {"save": ns.save, "render": ns.render, "frame": ns.frame,
                 "percent": ns.percent, "state": ns.state,
                 "keep_scene": ns.keep_scene}
    plan_path = os.path.abspath(ns.plan)
    result = nemo.run_plan(plan_path, plan_path=plan_path, overrides=overrides)
    result["plan"] = plan_path
    if not ns.json:
        print("[mgkit] nemo plan done: comp=%s layers=%d renders=%d saved=%s" % (
            result.get("comp"), len(result.get("layers") or []),
            len(result.get("renders") or []), result.get("saved")))
    return _emit(result, ns)


def cmd_nemo_jsx(ns):
    if ns.project:
        nemo.open_blend(ns.project)
    else:
        nemo.ensure_nemo()
    result = nemo.run_jsx(ns.file, save=ns.save)
    result["ok"] = True
    result["mgkit"] = VERSION
    return _emit(result, ns)


def cmd_nemo_render(ns):
    if ns.project:
        nemo.open_blend(ns.project)
    else:
        nemo.ensure_nemo()
    kind = str(ns.kind).upper()
    if kind in nemo.MOVIE_KINDS or (kind == "PNG" and ns.size):
        result = nemo.render_movie(
            ns.comp, ns.out, kind=kind,
            size=str(ns.size or ns.percent or "100"),
            image=ns.image, span=ns.span, finesse=ns.finesse, moteur=ns.moteur,
        )
    else:
        result = nemo.render_still(ns.comp, ns.out, frame=ns.frame,
                                   percent=int(ns.percent or 100))
    result["ok"] = True
    result["mgkit"] = VERSION
    return _emit(result, ns)


def main(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    argv = list(argv)
    if argv and argv[0] == "kit":
        argv = argv[1:]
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
        if ns.command == "nemo":
            handlers = {
                "check": cmd_nemo_check,
                "state": cmd_nemo_state,
                "catalog": cmd_nemo_catalog,
                "presets": cmd_nemo_presets,
                "apply": cmd_nemo_apply,
                "jsx": cmd_nemo_jsx,
                "render": cmd_nemo_render,
            }
            handler = handlers.get(getattr(ns, "nemo_command", None))
            if handler is None:
                p_nemo = next(a for a in parser._actions if a.dest == "command")
                p_nemo.choices["nemo"].print_help()
                return 2
            return handler(ns)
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
