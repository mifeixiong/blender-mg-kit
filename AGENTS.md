# AGENTS.md — working on blender-mg-kit

This repo is an **agent-first** toolkit: every capability is a headless Blender op with a flat JSON
parameter schema, deterministic seed, and a machine-readable result.  Agents call the CLI; humans
use the same CLI or open the saved `.blend`.

## Environment

- Blender **5.3.1** (Steam install): `D:\program\steam\steamapps\common\Blender\blender.exe`
- Repo root: `E:\code\blender-mg-kit` (run commands from here)
- No external Python packages. Only Blender-bundled modules (`bpy`, `bmesh`, `mathutils`, ...).
- `examples/cases/` additionally needs DSH + [dsh-blender-plugin](https://github.com/sixtysevenlf/dsh-blender-plugin) (provides `blender_run` and `dsh_blender_runtime`; tested v3.1.0-alpha.2.1); `make_contact_sheet.py` needs Pillow.
- Everything must work **headless** (`blender -b --factory-startup`). No UI-only operators.

## CLI (the only public entry point)

On Windows, prefer the hidden-window wrapper (no console flash, output echoed):

```powershell
python tools\run_mgkit.py catalog
python tools\run_mgkit.py run plexus --set count=80 --render out.png --frame 30 --json
```

Raw Blender invocation (equivalent):

```powershell
$B = "D:\program\steam\steamapps\common\Blender\blender.exe"
$CLI = "E:\code\blender-mg-kit\mgkit\cli.py"

# list every op with parameter schemas (JSON)
& $B -b --factory-startup -P $CLI -- catalog

# one op -> render + save
& $B -b --factory-startup --python-exit-code 1 -P $CLI -- run plexus `
    --params '{"count": 90, "max_distance": 1.1}' `
    --render "E:\code\blender-mg-kit\examples\renders\plexus_demo.png" `
    --frame 30 --json

# recipe (several ops, optional render/save blocks)
& $B -b --factory-startup --python-exit-code 1 -P $CLI -- recipe examples/recipes/plexus_demo.json `
    --render "E:\code\blender-mg-kit\examples\renders\plexus_recipe.png" --json
```

- Result line: `MGKIT_RESULT {json}` on success, `MGKIT_ERROR {json}` + exit code 1 on failure.
- Global options: `--save`, `--render`, `--frame`, `--render-frames 1,30,60`, `--engine eevee|cycles|workbench`,
  `--samples`, `--resolution WxH`, `--fps`, `--frames A-B`, `--seed`, `--no-glare`, `--view-transform`,
  `--transparent`, `--report`, `--json`.
- In `run`, parameters come from `--params JSON`, `--params-file`, or repeated `--set key=value`
  (value is JSON-parsed when possible, otherwise kept as a string, e.g. `--set color=#ff3366`).

## Repo layout & ownership

```
mgkit/
  core.py        registry, param coercion, Runtime (DO NOT EDIT outside lead)
  cli.py         argument parsing, execution, save/render (DO NOT EDIT outside lead)
  render.py      EEVEE/Cycles still rendering + compositor bloom (DO NOT EDIT outside lead)
  ops/
    __init__.py  imports all op modules (DO NOT EDIT outside lead)
    primitives.py  -> primitives workstream
    spatial.py     -> spatial workstream
    networks.py    -> networks workstream
    lines.py       -> lines workstream
    particles.py   -> particles workstream
    camera.py      -> camera workstream
docs/<module>.md   per-module docs (yours)
examples/recipes/  recipe JSONs (yours, prefix with module name)
examples/renders/  verification PNGs (yours, prefix with module name)
examples/cases/    full showcase cases: blender-modeling geo/sweep/material + mgkit ops + audit + renders
                   (shared helper _case_lib.py; one folder per case: build_case.py / case.blend / case.json / render_*.png)
```

Only edit the files owned by your workstream. If core/CLI lacks something, message the lead
instead of editing shared files. No git commits / pushes / GitHub operations (lead does those).

## Writing an op

```python
from mgkit import core

@core.register(
    "plexus",                      # unique, snake_case, what agents type after `run`
    group="networks",
    summary="One sentence: what it builds and when to use it.",
    params={
        "count": {"type": "int", "default": 80, "min": 2, "max": 500, "desc": "number of nodes"},
        "color": {"type": "color", "default": "#4fd8ff", "desc": "hex #rrggbb"},
        "shape": {"type": "enum", "choices": ["sphere", "box", "plane"], "default": "sphere", "desc": "..."},
        "seed": {"type": "int", "default": 0, "desc": "extra local seed (optional)"},
    },
    example={"count": 80, "shape": "sphere", "color": "#4fd8ff"},
    notes="How it works / limits / AE origin.",
)
def op_plexus(rt, count=80, color="#4fd8ff", shape="sphere", seed=0):
    ...  # build objects via bpy.data / bmesh / modifiers
    return {"objects": n, "collection": "Plexus"}  # JSON-serialisable summary
```

Parameter types: `int`, `float`, `bool`, `str`, `enum` (+`choices`), `color` (hex string),
`vector` (+`length`), `list`, `dict`. Numeric specs may add `min`/`max`. Every param MUST have a
default (the runner passes all resolved params as keyword args). Keep the schema flat — no nested
config blobs unless a `dict`/`list` is genuinely the right tool.

### Runtime helpers (`rt`, a `mgkit.core.Runtime`)

- `rt.scene`, `rt.seed`, `rt.options`, `rt.rng("salt")` → deterministic `random.Random`
- `rt.collection(name)` / `rt.link(obj, collection, name=None)` — put objects in your own named collection
- `rt.color(value)` → linear RGBA tuple; `rt.material(name, color=..., emission=..., emission_strength=...,
  metallic=..., roughness=..., alpha=..., transmission=..., coat=...)`; `rt.emissive(name, color, strength)`
- `rt.get_camera()` — existing scene camera or a default 3/4 camera
- `rt.set_camera(location=..., look_at=..., lens=..., ortho_scale=...)`
- `rt.world(color=..., strength=...)`, `rt.studio_lights(key=..., fill=..., rim=...)` (no-op if lights exist)
- `rt.look_at(obj, target)`, `rt.add_material(obj, mat)`, `rt.log(...)`

### Conventions (important for composition)

1. **Never move an existing camera.** Geometry/effect ops: `if rt.scene.camera is None: rt.set_camera(...)`
   with a framing tailored to the op. Camera ops own camera motion and may reposition any camera.
2. **Collections & names are namespaced** (`Plexus`, `Carousel`, ...; objects `Plexus_*`). Other ops
   must not rely on your internals except where a param explicitly references an object name.
3. **Lighting**: emission-driven scenes set `rt.world("#05060a", 0.3)` and skip studio lights;
   solid-geometry scenes call `rt.studio_lights()` (it is a no-op if lights already exist).
4. **Materials**: prefix names with your module (e.g. `Plexus_Glow_0`) to avoid cache collisions.
5. **Deterministic**: all randomness through `rt.rng(salt)` seeded from `rt.seed` + your own `seed` param.
6. **Time**: use `rt.scene.render.fps` and seconds-based params; default scene range is 1–150 @ 30 fps.
   Make loops/holds explicit in docs; preview at a frame where the motion is already visible.
7. **Headless-safe**: use `bpy.data` APIs / `bmesh` / `bpy.ops.mesh.primitive_*` in background; never
   rely on selection, active object, or viewport context. Set `obj.data.materials` directly.
8. **Scale**: a typical scene spans 2–12 m, camera ~50 mm at 8–12 m. Keep the default framing sane at
   `--resolution 1280x720`.
9. **Idempotent runs**: rerunning an op in the same scene should not crash (reuse/rename collections is fine).
10. **Blender 5.3 API**: `scene.node_tree` is gone — use `scene.compositing_node_group` (already handled in
    `mgkit/render.py`). Geometry nodes: `bpy.data.node_groups.new(name, "GeometryNodeTree")`,
    `ng.interface.new_socket(...)`, modifier `NodesModifier` with `modifier.node_group = ng`.
    EEVEE bloom is handled by the render helper; use emission materials with strength ~2–12.

## Verification (required before you report)

1. `catalog` lists your ops; `describe <op>` shows the schema.
2. Standalone: `run <op> ... --render examples/renders/<module>_<name>.png --frame 30 --json` exits 0.
3. Composition: a recipe in `examples/recipes/<module>_*.json` runs via `recipe` and renders 1280×720.
4. **Look at every preview PNG** with the image-reading tool; iterate on framing, contrast, readability.
   A blank / blown-out / cluttered frame is a failure. Aim for something you would show a client.
5. Check at least two frames for animated ops (e.g. `--render-frames 1,30,60`) to confirm motion.
6. Keep renders ≤ ~1.5 MB each; delete throwaway files (`_tmp*`) before reporting.

## Docs & examples (each module)

- `docs/<module>.md`: what each op does, parameter table, 1–2 copy-paste CLI examples, how it maps to
  the original AE script/plugin, limits & tips. Chinese is fine (repo docs are bilingual-friendly).
- 1–2 recipes in `examples/recipes/` with relative `"render": {"path": "examples/renders/...png", "frames": [30]}`.
- Final report to the lead: ops + params summary, files added, render paths, test commands, known issues.