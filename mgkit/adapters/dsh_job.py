"""DSH headless job entry for blender-mg-kit (NO ``from __future__`` here).

dsh-blender-plugin inlines ``script_file`` content into its own wrapper script,
so a ``from __future__`` import would no longer be at the top of the file and
would raise SyntaxError.  Keep this file free of future imports.

Usage (from a DSH agent):

    blender_run(action="submit", kind="headless",
                script_file="E:/code/blender-mg-kit/mgkit/adapters/dsh_job.py",
                args="plan examples/nemo/title_card.json",
                outdir="E:/code/out", out_json="E:/code/out/result.json")

    blender_run(..., args="nemo state")
    blender_run(..., args="nemo catalog effects glow")
    blender_run(..., args="run plexus --set count=80 --render out.png --frame 30")

Arguments are read from ``DSH_ARGS`` (JSON array injected by the plugin),
falling back to argv after ``--`` with the leading ``DSH_OUTDIR`` token
skipped.  Output: ``MGKIT_RESULT {json}`` followed by ``HEADLESS {json}`` so
the plugin parses ``result.parsed`` and honours ``out_json``.  When
``DSH_OUTDIR`` is set and ``--report`` is not given, the result JSON is also
written to ``DSH_OUTDIR/result.json``.
"""
import argparse
import json
import os
import sys
import traceback

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from mgkit.adapters import protocol  # noqa: E402


def _argv():
    raw = os.environ.get("DSH_ARGS")
    if raw:
        try:
            arr = json.loads(raw)
            if isinstance(arr, list):
                return [str(x) for x in arr]
        except Exception:
            pass
    if "--" in sys.argv:
        argv = list(sys.argv[sys.argv.index("--") + 1:])
    else:
        argv = list(sys.argv[1:])
    outdir = os.environ.get("DSH_OUTDIR")
    if outdir and argv:
        try:
            if os.path.normcase(os.path.abspath(argv[0])) == os.path.normcase(os.path.abspath(outdir)):
                argv = argv[1:]
        except Exception:
            pass
    return argv


def _ns_for_ops(args):
    """Parse legacy op arguments with the cli parser."""
    from mgkit import cli
    parser = cli.build_parser()
    return parser.parse_args(args)


def _run_ops(ns):
    """Execute legacy catalog/describe/run/recipe and return the payload."""
    import bpy
    from mgkit import VERSION, cli, core
    if ns.command == "catalog":
        return {"mgkit": VERSION, "blender": bpy.app.version_string,
                "groups": sorted({spec["group"] for spec in core.list_ops()}),
                "ops": core.list_ops()}
    if ns.command == "describe":
        return core.get_op(ns.op).describe()
    if ns.command == "run":
        raw = {}
        if ns.params:
            raw.update(json.loads(ns.params))
        if ns.params_file:
            with open(ns.params_file, "r", encoding="utf-8-sig") as fh:
                raw.update(json.load(fh))
        raw.update(cli._parse_kv(ns.set))
        return cli._execute([{"op": ns.op, "params": raw}], ns)
    if ns.command == "recipe":
        path = os.path.abspath(ns.recipe)
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        meta = {k: data[k] for k in ("fps", "frames", "resolution", "seed", "render", "save") if k in data}
        steps = data.get("steps") or []
        if not steps:
            raise ValueError("recipe has no steps: " + path)
        result = cli._execute(steps, ns, meta)
        result["recipe"] = path
        return result
    raise ValueError("unsupported command: " + str(ns.command))


def _run_nemo(ns):
    """Execute a nemo * command and return the payload."""
    import bpy
    from mgkit import VERSION, nemo
    cmd = getattr(ns, "nemo_command", None)
    if cmd == "check":
        return nemo.check()
    if cmd == "state":
        if getattr(ns, "project", None):
            nemo.open_blend(ns.project)
        else:
            nemo.ensure_nemo()
        return nemo.state(ns.comp, include_keys=not ns.no_keys)
    if cmd == "catalog":
        return nemo.catalog(ns.what, ns.word)
    if cmd == "presets":
        return nemo.presets(ns.word)
    if cmd == "apply":
        overrides = {"save": ns.save, "render": ns.render, "frame": ns.frame,
                     "percent": ns.percent, "state": ns.state,
                     "keep_scene": ns.keep_scene}
        plan_path = os.path.abspath(ns.plan)
        result = nemo.run_plan(plan_path, plan_path=plan_path, overrides=overrides)
        result["plan"] = plan_path
        return result
    if cmd == "jsx":
        if ns.project:
            nemo.open_blend(ns.project)
        else:
            nemo.ensure_nemo()
        result = nemo.run_jsx(ns.file, save=ns.save)
        result["ok"] = True
        result["mgkit"] = VERSION
        return result
    if cmd == "render":
        if ns.project:
            nemo.open_blend(ns.project)
        else:
            nemo.ensure_nemo()
        kind = str(ns.kind).upper()
        if kind in nemo.MOVIE_KINDS or (kind == "PNG" and ns.size):
            result = nemo.render_movie(ns.comp, ns.out, kind=kind,
                                       size=str(ns.size or ns.percent or "100"),
                                       image=ns.image, span=ns.span,
                                       finesse=ns.finesse, moteur=ns.moteur)
        else:
            result = nemo.render_still(ns.comp, ns.out, frame=ns.frame,
                                       percent=int(ns.percent or 100))
        result["ok"] = True
        result["mgkit"] = VERSION
        return result
    raise ValueError("unsupported nemo command: " + str(cmd))


def main(argv=None):
    args = list(argv) if argv is not None else _argv()
    report = None
    outdir = os.environ.get("DSH_OUTDIR")
    if "--report" in args:
        i = args.index("--report")
        if i + 1 < len(args):
            report = args[i + 1]
    if not report and outdir:
        report = os.path.join(outdir, "result.json")
    try:
        if not args or args[0] in ("-h", "--help", "help"):
            from mgkit import cli
            print(cli.HELP)
            return 0
        if args[0] == "plan":
            rest = args[1:]
            p = argparse.ArgumentParser(prog="dsh_job plan")
            p.add_argument("plan")
            p.add_argument("--save", default=None)
            p.add_argument("--render", default=None)
            p.add_argument("--frame", type=int, default=None)
            p.add_argument("--percent", type=int, default=None)
            p.add_argument("--state", action="store_true", default=False)
            p.add_argument("--keep-scene", action="store_true", default=False)
            p.add_argument("--report", default=None)
            p.add_argument("--json", action="store_true", default=False)
            ns = p.parse_args(rest)
            from mgkit import VERSION, nemo
            overrides = {"save": ns.save, "render": ns.render, "frame": ns.frame,
                         "percent": ns.percent, "state": ns.state,
                         "keep_scene": ns.keep_scene}
            plan_path = os.path.abspath(ns.plan)
            result = nemo.run_plan(plan_path, plan_path=plan_path, overrides=overrides)
            result["plan"] = plan_path
            result["mgkit"] = VERSION
            protocol.emit(result, headless=True, report=report)
            return 0
        if args[0] == "nemo":
            from mgkit import cli
            ns = cli.build_parser().parse_args(args)
            result = _run_nemo(ns)
            protocol.emit(result, headless=True, report=report)
            return 0
        if args[0] == "ops":
            args = args[1:]
        ns = _ns_for_ops(args)
        result = _run_ops(ns)
        protocol.emit(result, headless=True, report=report)
        return 0
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        payload = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
        if os.environ.get("MGKIT_DEBUG"):
            payload["traceback"] = traceback.format_exc()
            traceback.print_exc()
        protocol.emit(payload, error=True, headless=True, report=report)
        return 1


if __name__ == "__main__":
    sys.exit(main())
