# AGENTS.md — working on blender-mg-kit

This repo is an **agent-first, Nemo-first** motion-graphics toolkit for Blender.
Nemo Kit is the composition engine (comps, layers, effects, text animation,
expressions, JSX, export); mgkit adds a declarative plan runner, 24 deterministic
3D "Set" generators (18 legacy + 6 Trapcode-style plugin3d ops), and adapters for
the DSH Blender plugin channels.

## Environment

- Blender **5.3.1** (Steam install): `D:\program\steam\steamapps\common\Blender\blender.exe`
- Nemo Kit **0.8.9** extension (id `nemo_kit`, module `bl_ext.user_default.nemo_kit`) installed in Blender.
- Repo root: `E:\code\blender-mg-kit` (run commands from here).
- dsh-blender-plugin **3.1.0-alpha.2.1** (6 tools: blender_run / blender_py / blender_see / blender_op / blender_session / blender_inspect).
- No external Python packages. Only Blender-bundled modules (`bpy`, `bmesh`, `mathutils`, ...).
- Everything must work **headless** (`blender -b --factory-startup`). No UI-only operators.
- `examples/cases/` additionally needs DSH + `dsh_blender_runtime`; `make_contact_sheet.py` needs Pillow.

## Architecture (read this first)

```
mgkit/nemo.py      Nemo bridge + declarative plan runner (primary)
mgkit/cli.py       nemo check/state/catalog/apply/render/jsx + legacy catalog/describe/run/recipe
mgkit/core.py      3D op registry, param validation, Runtime
mgkit/render.py    3D Set still rendering + compositor bloom
mgkit/ops/*.py     24 deterministic 3D Set generators: 18 legacy + 6 in plugin3d.py (Trapcode 3D replicas)
mgkit/adapters/    protocol.py, dsh_job.py (blender_run headless), dsh_live.py (blender_py GUI)
```

### Nemo-first rules

- New 2D/text/effect/animation capability belongs in **Nemo plan fields or `mgkit.nemo`**; do not re-implement it in ops.
- 3D ops stay pure 3D generators (`rt.scene`, flat JSON params, deterministic seed, no UI context).
- `scene3d` runs ops in a separate 3D scene and embeds it via `bpy.ops.nemo_kit.decor(do="PLACE", scene=...)`.
- Nemo comp frame 0 is the first frame; 3D scene frame range must match the comp.
- Nemo layer names are unique across the project; always read back `obj.name`.
- `ak_opacity` is the Python attribute; `["ak_opacite"]` is the keyframe data path.
- Effect params are `fx<i>_<key>`; discover keys with `nemo catalog effects <word>`; 0.8.9 has 151 effects.
- Never call `bpy.ops.nemo_kit.start()` headless (GUI only).

## Entry points

### DSH headless (preferred)

```text
blender_run(action="submit", kind="headless",
  script_file="E:/code/blender-mg-kit/mgkit/adapters/dsh_job.py",
  args="plan E:/code/blender-mg-kit/examples/nemo/title_card.json",
  outdir="E:/code/out/x", out_json="E:/code/out/x/result.json")
```

- `dsh_job.py` must NOT contain `from __future__ import annotations` (the plugin inlines `script_file`).
- It reads `DSH_ARGS` first, else argv after `--` skipping `DSH_OUTDIR`.
- It prints `MGKIT_RESULT {json}` and last line `HEADLESS {json}` (parsed as `result.parsed`).
- Use forward slashes in `args` paths (backslashes are eaten by the plugin arg parser).
- Default result file: `DSH_OUTDIR/result.json`.

### DSH GUI (`blender_py`)

```python
import sys; sys.path.insert(0, r"E:/code/blender-mg-kit")
from mgkit.adapters import dsh_live
dsh_live.status(); dsh_live.plan(path); dsh_live.state("Comp"); dsh_live.run("camera_move", {...})
```

- `dsh_live.plan` defaults to `keep_scene=True`; never reset the user scene implicitly.

### Local CLI (fallback / CI)

```powershell
python tools\run_mgkit.py nemo check
python tools\run_mgkit.py nemo apply examples\nemo\title_card.json --json
python tools\run_mgkit.py nemo state --project examples\nemo\out\title_card.blend --no-keys
python tools\run_mgkit.py catalog | describe <op> | run <op> --set k=v | recipe <file.json>
```

Raw: `blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- <same args>`.
`nemo *` commands re-enable Nemo after the factory reset automatically.

## Declarative Nemo plan (summary)

Top-level: `comp`, `layers`, `scene3d`, `jsx`, `decor`, `render`, `save`, `open`, `reset`, `seed`, `state`.
Relative paths resolve against the repo root. Full reference: `docs/nemo.md`.

- `comp`: `{name, preset (16_9/9_16/1_1/4_5/4K/CUSTOM), rate|fps, seconds, color, mode, frames, reuse}`
- layer: `{kind, name, color, x, y, sx, sy, r, opacity, text, size(px), align, tracking, line_height,
  fx:[{kind, params}], keys:[{frame, x?, y?, sx?, sy?, r?, opacity?, fx1_rayon?}], ease,
  animate_text:{style,by,out}, expressions:[{path,text}], blend, flip}`
- `scene3d`: `{name, options:{seed,fps,frames,resolution}, ops:[{op,params}], place, colors, depth}`
- `render`: `{path, frames|frame, percent}` or `{path, kind:"MP4|H265|PRORES|WEBM|PNG|SOUND", size, image, span, moteur}`

## Repo layout & ownership

```
mgkit/nemo.py        Nemo bridge + plan runner (lead)
mgkit/cli.py         CLI dispatch (lead)
mgkit/core.py        registry / Runtime / param coercion (lead)
mgkit/render.py      3D Set still rendering (lead)
mgkit/adapters/      DSH adapters (lead)
mgkit/ops/           primitives / spatial / networks / lines / particles / camera (3D workstreams)
docs/nemo.md, docs/dsh.md, README.md, AGENTS.md, skills/ (lead)
examples/nemo/       Nemo plans (20: base 4 + fx2d_* 10 + mg3d_* 6) + jsx + presets.json + out/*.blend
examples/recipes/    legacy 3D recipes (3D workstreams)
examples/renders/    verification PNGs (prefix nemo_* for Nemo examples)
examples/cases/      blender-modeling + mgkit cases (shared helper _case_lib.py)
tools/               run_mgkit.py, install_nemo.py, install_skill.py
tests/               run_nemo_plans.py, run_recipes.py, check_cases.py
```

No git commits / pushes / GitHub operations from subagents (lead does those).

## Writing a 3D op (unchanged contract)

```python
from mgkit import core

@core.register(
    "plexus", group="networks", summary="One sentence.",
    params={"count": {"type": "int", "default": 80, "min": 2, "max": 500, "desc": "..."}},
    example={"count": 80}, notes="How it works / limits / AE origin.",
)
def op_plexus(rt, count=80):
    ...
    return {"objects": n, "collection": "Plexus"}
```

- Runtime helpers: `rt.scene`, `rt.seed`, `rt.rng(salt)`, `rt.collection(name)`, `rt.link(...)`,
  `rt.color()`, `rt.material(...)`, `rt.emissive(...)`, `rt.get_camera()`, `rt.set_camera(...)`,
  `rt.world(...)`, `rt.studio_lights()`, `rt.look_at(...)`, `rt.add_material(...)`, `rt.log(...)`.
- Conventions: never move an existing camera (unless camera op); namespace collections/objects/materials;
  deterministic seeds; seconds-based timing with `rt.scene.render.fps`; headless-safe (`bpy.data`/`bmesh`);
  idempotent reruns; Blender 5.3 API (`scene.compositing_node_group`, not `scene.node_tree`).

## Verification (required before reporting)

1. `python tests\run_nemo_plans.py` — nemo check + all `examples/nemo/*.json` + DSH adapter smoke.
2. `python tests\run_recipes.py` — legacy catalog + all 15 recipes.
3. `python tests\check_cases.py` — 5 cases (audit=pass + md5 + 1280x720).
4. For every new/edited render: look at the PNG with the image-reading tool (no blank/blown-out/cluttered frames).
5. Check at least two frames for animated plans (e.g. `--frame 10` and `--frame 40`) to confirm motion.
6. Delete throwaway files (`_tmp*`, probe outputs) before reporting; keep renders <= ~2 MB.
7. For DSH changes: run at least one real `blender_run(kind="headless", script_file=.../dsh_job.py, args=...)`
   and confirm `result.parsed.ok == true` + artifacts/out_json.

## Docs & examples

- `docs/nemo.md`: plan fields, Python API, effect/command catalog, rendering, pitfalls.
- `docs/plugin-effects.md`: AE plugin → Nemo/mgkit replication matrix (2D presets + 3D ops).
- `docs/dsh.md`: channel matrix, DSH protocol (DSH_ARGS/DSH_OUTDIR/HEADLESS), GUI live usage, Windows hidden console.
- `README.md`: overview, installation, quick start, plan reference, CLI, examples, limits.
- `skills/blender-mg-kit/SKILL.md`: DSH agent instructions (install via `python tools/install_skill.py`).
- `docs/<module>.md`: 3D op parameter tables (legacy, still valid).
