#!/usr/bin/env python3
"""Regression tests for the Nemo-first pipeline (pure stdlib, outside Blender).

Runs every plan in examples/nemo/*.json through the CLI, checks MGKIT_RESULT,
rendered files and saved .blend, then exercises the DSH headless adapter
(mgkit/adapters/dsh_job.py) with DSH_ARGS / DSH_OUTDIR / HEADLESS protocol.

Usage:
    python tests/run_nemo_plans.py            # all plans + adapter smoke
    python tests/run_nemo_plans.py --only title
    set BLENDER_EXE=C:/path/to/blender.exe
"""
import glob
import json
import os
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "mgkit", "cli.py")
DSH_JOB = os.path.join(REPO, "mgkit", "adapters", "dsh_job.py")
DEFAULT_BLENDER = r"D:\program\steam\steamapps\common\Blender\blender.exe"
BLENDER = os.environ.get("BLENDER_EXE") or DEFAULT_BLENDER


def _run(cmd, env=None, timeout=420):
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    full_env = dict(os.environ)
    full_env.update(env or {})
    return subprocess.run(cmd, cwd=REPO, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=full_env,
                          timeout=timeout, **kwargs)


def _marker(stdout, prefix):
    for line in reversed(stdout.splitlines()):
        if line.startswith(prefix + " "):
            return json.loads(line[len(prefix) + 1:])
    return None


def run_plan(plan_path):
    started = time.time()
    proc = _run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1",
                 "-P", CLI, "--", "nemo", "apply", plan_path, "--json"])
    result = _marker(proc.stdout, "MGKIT_RESULT")
    ok = proc.returncode == 0 and bool(result and result.get("ok"))
    problems = []
    if not ok:
        problems.append("exit=%s error=%s" % (proc.returncode, (result or {}).get("error") or proc.stderr[-400:]))
    if result:
        for item in result.get("renders") or []:
            paths = item.get("files") if isinstance(item, dict) else None
            if paths:
                for p in paths:
                    if not os.path.exists(p):
                        problems.append("missing render " + str(p))
            elif isinstance(item, dict) and item.get("path") and not os.path.exists(item["path"]):
                problems.append("missing render " + str(item["path"]))
        if result.get("saved") and not os.path.exists(result["saved"]):
            problems.append("missing saved " + str(result["saved"]))
    ok = ok and not problems
    print("%-28s %s  %.1fs %s" % (os.path.basename(plan_path), "PASS" if ok else "FAIL",
                                  time.time() - started, "; ".join(problems)))
    return ok


def dsh_adapter_smoke(plan_path):
    """Simulate blender_run(kind=headless): inlined script_file + DSH_ARGS + DSH_OUTDIR."""
    started = time.time()
    outdir = tempfile.mkdtemp(prefix="mgkit_dsh_")
    env = {"DSH_ARGS": json.dumps(["plan", plan_path]), "DSH_OUTDIR": outdir,
           "DSH_RUN_ID": "test-run"}
    proc = _run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1",
                 "-P", DSH_JOB, "--", outdir], env=env)
    headless = _marker(proc.stdout, "HEADLESS")
    result_path = os.path.join(outdir, "result.json")
    problems = []
    if proc.returncode != 0:
        problems.append("exit=%s %s" % (proc.returncode, proc.stderr[-300:]))
    if not headless or not headless.get("ok"):
        problems.append("no HEADLESS ok payload")
    if not os.path.exists(result_path):
        problems.append("no outdir/result.json")
    ok = not problems
    print("%-28s %s  %.1fs %s" % ("dsh_job.py (HEADLESS)", "PASS" if ok else "FAIL",
                                  time.time() - started, "; ".join(problems)))
    return ok


def check_and_state():
    problems = []
    proc = _run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1",
                 "-P", CLI, "--", "nemo", "check"])
    try:
        info = json.loads(proc.stdout[proc.stdout.index("{"):proc.stdout.rindex("}") + 1])
        if not info.get("nemo_available"):
            problems.append("nemo_available=false")
        if not info.get("version"):
            problems.append("no nemo version")
    except Exception as exc:
        problems.append("bad check output: %s" % exc)
    print("%-28s %s  %s" % ("nemo check", "PASS" if not problems else "FAIL", "; ".join(problems)))
    return not problems


def main():
    args = sys.argv[1:]
    only = None
    if "--only" in args:
        only = args[args.index("--only") + 1]
    if not os.path.exists(BLENDER):
        print("Blender not found:", BLENDER)
        return 2
    print("Blender:", BLENDER)
    plans = sorted(glob.glob(os.path.join(REPO, "examples", "nemo", "*.json")))
    plans = [p for p in plans if os.path.basename(p) != "presets.json"]
    if only:
        plans = [p for p in plans if only.lower() in os.path.basename(p).lower()]
    ok = True
    ok = check_and_state() and ok
    for plan in plans:
        ok = run_plan(plan) and ok
    if plans and not only:
        ok = dsh_adapter_smoke(plans[0]) and ok
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
