#!/usr/bin/env python3
"""Install Nemo Kit into Blender (headless, no GUI clicks).

Downloads the official release zip from mysteropodes/nemo-for-blender and
installs it with Blender's own extension CLI:

    blender --command extension install-file -r user_default -e <zip>

Usage:
    python tools/install_nemo.py
    python tools/install_nemo.py --blender "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe"
    python tools/install_nemo.py --version 0.8.9 --zip path/to/nemo_kit-....zip

On Windows every subprocess is started with CREATE_NO_WINDOW so no console
flashes.  Verify afterwards with:  python tools/run_mgkit.py nemo check
"""
import argparse
import os
import subprocess
import sys
import tempfile
import urllib.request

DEFAULT_BLENDER = r"D:\program\steam\steamapps\common\Blender\blender.exe"
DEFAULT_VERSION = "0.8.9"
ASSET = "nemo_kit-{version}-windows-x64-mac-linux.zip"
URL = "https://github.com/mysteropodes/nemo-for-blender/releases/download/v{version}/{asset}"


def run(cmd):
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    print(">", " ".join(cmd))
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", **kwargs)


def main():
    p = argparse.ArgumentParser(description="Install Nemo Kit into Blender headlessly")
    p.add_argument("--blender", default=os.environ.get("BLENDER_EXE") or DEFAULT_BLENDER)
    p.add_argument("--version", default=DEFAULT_VERSION)
    p.add_argument("--zip", default=None, help="Use an already downloaded zip")
    p.add_argument("--repo", default="user_default")
    args = p.parse_args()
    if not os.path.exists(args.blender):
        print("Blender not found:", args.blender)
        return 2
    if args.zip:
        zip_path = os.path.abspath(args.zip)
    else:
        asset = ASSET.format(version=args.version)
        url = URL.format(version=args.version, asset=asset)
        zip_path = os.path.join(tempfile.gettempdir(), asset)
        if not os.path.exists(zip_path):
            print("Downloading", url)
            urllib.request.urlretrieve(url, zip_path)
        else:
            print("Using cached", zip_path)
    proc = run([args.blender, "--command", "extension", "install-file",
                "-r", args.repo, "-e", zip_path])
    out = (proc.stdout or "") + (proc.stderr or "")
    print(out.strip()[-1200:])
    if proc.returncode != 0 or "STATUS" not in out:
        print("Install failed (exit %s)" % proc.returncode)
        return 1
    print("Nemo Kit installed. Verify: python tools/run_mgkit.py nemo check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
