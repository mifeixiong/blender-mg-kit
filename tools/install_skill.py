#!/usr/bin/env python3
"""Install the blender-mg-kit DSH skill into the user skill directory.

Copies skills/blender-mg-kit to ~/.dsh/skills/blender-mg-kit (or --dest).
Restart the DSH session afterwards so the skill appears in the catalog.
"""
import argparse
import os
import shutil
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "skills", "blender-mg-kit")


def main():
    p = argparse.ArgumentParser(description="Install blender-mg-kit skill for DSH")
    p.add_argument("--dest", default=os.path.join(os.path.expanduser("~"), ".dsh", "skills"))
    p.add_argument("--force", action="store_true", default=False)
    args = p.parse_args()
    target = os.path.join(args.dest, "blender-mg-kit")
    if os.path.exists(target):
        if not args.force:
            print("Already exists:", target, "(use --force to overwrite)")
            return 0
        shutil.rmtree(target)
    os.makedirs(args.dest, exist_ok=True)
    shutil.copytree(SRC, target)
    print("Installed skill:", target)
    print("Restart DSH or start a new session to pick it up.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
