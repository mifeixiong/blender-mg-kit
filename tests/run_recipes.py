#!/usr/bin/env python3
"""Run every recipe (or a subset) through Blender headless and verify the result.

Usage (from the repo root):
    python tests/run_recipes.py                 # catalog + all recipes
    python tests/run_recipes.py --only plexus   # recipes whose filename contains "plexus"
    python tests/run_recipes.py --no-render     # build only, skip rendering
    python tests/run_recipes.py --engine cycles # override engine

Requires only the Python standard library. Blender path can be overridden with BLENDER_EXE.
"""
import argparse
import json
import os
import struct
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "mgkit", "cli.py")
DEFAULT_BLENDER = r"D:\program\steam\steamapps\common\Blender\blender.exe"


def blender_exe():
    return os.environ.get("BLENDER_EXE") or DEFAULT_BLENDER


def run_blender(args, timeout=600):
    cmd = [blender_exe(), "-b", "--factory-startup", "--python-exit-code", "1", "-P", CLI, "--"] + args
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, **kwargs)
    out = proc.stdout + "\n" + proc.stderr
    payload = None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("MGKIT_RESULT "):
            payload = json.loads(line[len("MGKIT_RESULT "):])
        elif line.startswith("MGKIT_ERROR "):
            payload = json.loads(line[len("MGKIT_ERROR "):])
    return proc.returncode, payload, out


def png_size(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="substring filter on recipe filename")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--engine", default=None, choices=["eevee", "cycles", "workbench"])
    ap.add_argument("--list", action="store_true")
    ns = ap.parse_args()

    failures = []
    started = time.time()

    # 1) catalog sanity (catalog prints plain JSON, not MGKIT_RESULT)
    code, payload, out = run_blender(["catalog"], timeout=180)
    ops = []
    if not payload:
        brace = out.find("{")
        if brace >= 0:
            try:
                payload = json.loads(out[brace:out.rfind("}") + 1])
            except Exception:
                payload = None
    if isinstance(payload, dict) and payload.get("ops"):
        ops = payload["ops"]
        names = ", ".join(sorted(o["name"] for o in ops))
        print(f"[catalog] OK - {len(ops)} ops: {names}")
    else:
        failures.append("catalog: could not parse op list")
        print("[catalog] FAILED\n" + out[-2000:])

    # 2) recipes
    recipes_dir = os.path.join(REPO, "examples", "recipes")
    recipes = sorted(f for f in os.listdir(recipes_dir) if f.endswith(".json") and not f.startswith("_"))
    if ns.only:
        recipes = [f for f in recipes if ns.only in f]
    if ns.list:
        print("\n".join(recipes))
        return 0
    if not recipes:
        print("no recipes found")
        return 1
    print(f"[recipes] {len(recipes)} recipe(s)")
    for name in recipes:
        rel = os.path.join("examples", "recipes", name)
        args = ["recipe", rel, "--json"]
        if ns.engine:
            args += ["--engine", ns.engine]
        t0 = time.time()
        try:
            code, payload, out = run_blender(args)
        except subprocess.TimeoutExpired:
            failures.append(f"{name}: timeout")
            print(f"[FAIL] {name}: timeout")
            continue
        dt = time.time() - t0
        if code != 0 or not payload or not payload.get("ok"):
            err = payload.get("error") if isinstance(payload, dict) else out[-1500:]
            failures.append(f"{name}: exit={code} error={err}")
            print(f"[FAIL] {name} ({dt:.1f}s) exit={code}: {err}")
            continue
        renders = payload.get("renders") or []
        if ns.no_render and not renders:
            renders = []
        bad = []
        for path in renders:
            if not os.path.exists(path):
                bad.append(f"missing {path}")
                continue
            size = os.path.getsize(path)
            dims = png_size(path)
            if size < 5000 or not dims or dims[0] < 320:
                bad.append(f"bad image {os.path.basename(path)} size={size} dims={dims}")
        if bad:
            failures.append(f"{name}: " + "; ".join(bad))
            print(f"[FAIL] {name}: " + "; ".join(bad))
        else:
            op_names = [r["op"] for r in payload["ops"]]
            print(f"[ OK ] {name} ({dt:.1f}s) ops={op_names} renders={len(renders)}")

    print(f"\n{'FAILED' if failures else 'ALL PASSED'} in {time.time() - started:.1f}s")
    for f in failures:
        print("  -", f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
