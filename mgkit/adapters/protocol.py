"""Unified result protocol for CLI and DSH adapters.

* ``MGKIT_RESULT {json}`` / ``MGKIT_ERROR {json}`` — human / external CLI marker.
* ``HEADLESS {json}`` — read by dsh-blender-plugin ``blender_run`` as ``result.parsed``.
  It must be the LAST tagged line on stdout.
"""
import json
import os


def dumps(result):
    return json.dumps(result, ensure_ascii=False, default=str)


def write_report(result, path):
    if not path:
        return None
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2, default=str)
    return path


def emit(result, error=False, headless=False, report=None):
    """Print result markers; returns the JSON string."""
    line = dumps(result)
    print(("MGKIT_ERROR " if error else "MGKIT_RESULT ") + line, flush=True)
    if report:
        write_report(result, report)
    if headless:
        print("HEADLESS " + line, flush=True)
    return line
