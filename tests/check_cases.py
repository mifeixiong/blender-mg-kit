#!/usr/bin/env python3
"""Validate the showcase cases under examples/cases/.

For every case.json: audit verdict must be pass, all renders + case.blend must exist
with matching md5 and 1280x720 PNG dimensions, and the manifest must list mgkit ops.

Usage (from the repo root):
    python tests/check_cases.py
    python tests/check_cases.py --no-md5
"""
import argparse
import hashlib
import json
import os
import struct
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES_DIR = os.path.join(REPO, "examples", "cases")


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def png_size(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return list(struct.unpack(">II", head[16:24]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-md5", action="store_true")
    ns = ap.parse_args()
    cases = sorted(d for d in os.listdir(CASES_DIR) if os.path.isfile(os.path.join(CASES_DIR, d, "case.json")))
    if not cases:
        print("no cases found")
        return 1
    failures = []
    for slug in cases:
        cdir = os.path.join(CASES_DIR, slug)
        with open(os.path.join(cdir, "case.json"), "r", encoding="utf-8") as fh:
            m = json.load(fh)
        problems = []
        audit = m.get("audit_mesh") or {}
        if audit.get("verdict") != "pass":
            problems.append(f"audit verdict={audit.get('verdict')}")
        if not m.get("mgkit_ops"):
            problems.append("no mgkit_ops")
        blend = m.get("blend") or {}
        bpath = os.path.join(REPO, blend.get("path", ""))
        if not blend.get("path") or not os.path.exists(bpath):
            problems.append("missing case.blend")
        elif not ns.no_md5 and md5(bpath) != blend.get("md5"):
            problems.append("blend md5 mismatch")
        renders = m.get("renders") or []
        if len(renders) < 2:
            problems.append(f"only {len(renders)} renders")
        for r in renders:
            p = os.path.join(REPO, r.get("path", ""))
            if not os.path.exists(p):
                problems.append(f"missing {r.get('path')}")
                continue
            dims = png_size(p)
            if dims != [1280, 720]:
                problems.append(f"{os.path.basename(p)} size={dims}")
            if not ns.no_md5 and md5(p) != r.get("md5"):
                problems.append(f"{os.path.basename(p)} md5 mismatch")
        modeled = len(m.get("modeled_objects") or [])
        ops = [o["op"] for o in m.get("mgkit_ops") or []]
        if problems:
            failures.append((slug, problems))
            print(f"[FAIL] {slug}: " + "; ".join(problems))
        else:
            print(f"[ OK ] {slug} | modeled={modeled} | ops={ops} | renders={len(renders)} | audit=pass")
    print(f"\n{'FAILED' if failures else 'ALL CASES PASSED'} ({len(cases)} cases)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
