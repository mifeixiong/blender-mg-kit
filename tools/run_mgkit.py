#!/usr/bin/env python3
"""Run mgkit inside Blender without flashing console windows (Windows-friendly).

Usage (same arguments as the mgkit CLI, without the Blender/-P part):
    python tools/run_mgkit.py nemo check
    python tools/run_mgkit.py nemo apply examples/nemo/title_card.json --json
    python tools/run_mgkit.py nemo state --project examples/nemo/out/title_card.blend --no-keys
    python tools/run_mgkit.py catalog
    python tools/run_mgkit.py describe plexus
    python tools/run_mgkit.py run plexus --set count=80 --render out.png --frame 30 --json
    python tools/run_mgkit.py recipe examples/recipes/plexus_demo.json --json

In DSH prefer the persistent channels instead of this wrapper:
    blender_run(kind="headless", script_file=".../mgkit/adapters/dsh_job.py", args=...)
    blender_py(code="... from mgkit.adapters import dsh_live ...")

Blender path: env BLENDER_EXE, else the Steam install on this machine.
Output is captured and echoed so it works even when the parent console is hidden.
"""
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "mgkit", "cli.py")
DEFAULT_BLENDER = r"D:\program\steam\steamapps\common\Blender\blender.exe"


def _write(stream, text):
    if not text:
        return
    try:
        stream.write(text)
    except UnicodeEncodeError:
        enc = getattr(stream, "encoding", None) or "utf-8"
        stream.write(text.encode(enc, errors="replace").decode(enc, errors="replace"))


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    blender = os.environ.get("BLENDER_EXE") or DEFAULT_BLENDER
    cmd = [blender, "-b", "--factory-startup", "--python-exit-code", "1", "-P", CLI, "--"] + args
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(cmd, cwd=os.getcwd(), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kwargs)
    _write(sys.stdout, proc.stdout)
    _write(sys.stderr, proc.stderr)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
