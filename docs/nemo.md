# Nemo Kit 集成指南（`mgkit.nemo`）

本文档说明 blender-mg-kit 如何以 **Nemo Kit** 为核心工作：声明式 plan 的每个字段、
`mgkit.nemo` 的 Python API、状态读取、效果目录、渲染与 JSX，以及实测过的坑。

实测环境：Blender **5.3.1**（Windows）+ Nemo Kit **0.8.9**（扩展 id `nemo_kit`，
`bl_ext.user_default.nemo_kit`）。Nemo Kit 要求 Blender ≥ 5.2。

## 1. 安装与启用

```powershell
# 一键下载官方 release 并用 Blender 扩展 CLI 安装（隐藏控制台）
python tools\install_nemo.py

# 等价的手动命令
blender --command extension install-file -r user_default -e nemo_kit-0.8.9-windows-x64-mac-linux.zip

# 验证
python tools\run_mgkit.py nemo check
```

- `nemo check` 返回 `nemo_available: true`、`version: "0.8.9"`、`effects: 151`、`commands: 530`、`js: true`。
- **无头不需要** `bpy.ops.nemo_kit.start()`（它只在前台 GUI 可用，用于安装 Motion 工作区）。
- 任何 `bpy.ops.wm.read_factory_settings` / `open_mainfile` 都会禁用用户扩展；
  `mgkit.nemo.ensure_nemo()` 会在需要时自动重新启用（`dsh_job.py` 已内置）。
- GUI 首次使用：在 Blender 偏好设置里打开 Nemo Kit，点击 **Create the Motion workspace**。

## 2. 声明式 Plan

`nemo apply <plan.json>`（CLI）或 `plan <plan.json>`（DSH `dsh_job.py`）执行一个 JSON plan。
plan 内相对路径按**仓库根**解析（`E:/code/blender-mg-kit`）。

### 2.1 顶层字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `comp` | object / string | object：新建 comp（见 2.2）；string：打开已有 comp 名。省略且有 `layers`/`scene3d` 时自动建 `Comp 1`。 |
| `scene3d` | object | 3D Set：跑 mgkit 3D 算子并嵌入 comp（见 2.6）。 |
| `layers` | array | 图层列表，按顺序添加（见 2.3）。 |
| `jsx` | string / array | 运行一个或多个 `.jsx`（AE 风格脚本），在图层之后执行。 |
| `decor` | object | 显式把已有 3D 场景嵌入 comp：`{"scene": "MGSet", "colors": "COMP"}`。 |
| `render` | object | 渲染设置（见 2.7）。 |
| `save` | string | 保存 `.blend` 的路径（在渲染之前保存）。 |
| `open` | string | 先打开已有 `.blend` 再继续（此时不 reset）。 |
| `reset` | bool | 默认 `true`：先 `read_factory_settings(use_empty=True)` 并启用 Nemo。`false` 或 CLI `--keep-scene` 保留当前场景。 |
| `seed` | int | 传给 `scene3d` 3D 算子的全局种子。 |
| `state` | bool | 结束时把 `state` 结果附在返回值里。 |

### 2.2 `comp`

```json
{"name": "TitleCard", "preset": "16_9", "rate": "25", "seconds": 3, "color": "#05070f", "mode": "2D"}
```

| 字段 | 说明 |
|---|---|
| `name` | comp / 场景名（重名默认替换旧 comp；`reuse:true` 复用）。 |
| `preset` | `16_9`(1920×1080)、`9_16`、`1_1`、`4_5`、`4K`、`CUSTOM`（配 `width`/`height`）。 |
| `rate` / `fps` | `8,12,15,23.976,24,25,29.97,30,50,59.94,60`；其他值自动走 `CUSTOM`。 |
| `seconds` | 时长（默认 3）。**帧从 0 开始**：25fps×3s → 0..74。 |
| `frames` | 可选 `[start, end]` 覆盖帧范围。 |
| `color` | 背景色，hex（sRGB，自动转线性）或线性 `[r,g,b]`。 |
| `mode` | `2D`（默认）/ `3D`。 |

### 2.3 图层（`layers[]`）

| 字段 | 说明 |
|---|---|
| `kind` | `SOLID` / `TEXT` / `RECT` / `ELLIPSE` / `NULL` / `GRADIENT` / `ADJUST`（Nemo 0.8.9 另有 `JOY`/`SLIDER`，plan 也接受）。 |
| `name` | 图层名。**全项目唯一**，重名会自动变 `.001`（返回值里是真实名字）。 |
| `color` | 图层颜色，hex 或线性 RGB；TEXT 即文字颜色。 |
| `x`, `y` | 位置，像素，原点在画面左上角。 |
| `sx`, `sy` | 缩放百分比（100=1.0）。只给 `sx` 时 Y 跟随；给 `sy` 会自动开启 `ak_scale_free`。RECT 默认 400×400：铺满 1920×1080 用 `sx:480, sy:270`。 |
| `r` | 旋转角度（度）。 |
| `opacity` | 0–100。 |
| `ax`, `ay`, `az` | 锚点（Nemo `ak_ax/ay/az`）。 |
| `text` | TEXT：`data.body`。 |
| `size` | TEXT：字号，单位像素（`data.size = px/100`；默认 2.0 = 200px）。 |
| `align` | TEXT：`LEFT` / `CENTER` / `RIGHT`。 |
| `tracking`, `line_height` | TEXT：字距/行距倍率（`space_character` / `space_line`）。 |
| `fx` | 效果数组：`[{"kind":"glow","params":{"rayon":30,"force":80,"seuil":25,"couleur":"#38bdf8"}}]`。 |
| `keys` | 关键帧数组：`[{"frame":0,"y":520,"opacity":0},{"frame":20,"y":420,"opacity":100}]`；也支持效果参数键 `"fx1_rayon": 90`。 |
| `ease` | 对该图层所有关键帧应用 Easy Ease：`BOTH` / `IN` / `OUT` / `NONE`。 |
| `animate_text` | TEXT：`{"style":"UP","by":"1","out":"IN"}`；40+ 种 style（UP/FADE/POP/TURN/SLIDE/DROP/TRACK/TYPE/WAVE/…），`by` 为 `AUTO/0/1/2`（字/词/行），`out` 为 `AUTO/IN/OUT`。 |
| `expressions` | 表达式数组：`[{"path":"rotation_euler","text":"wiggle(2, 10)"}]`（也接受单个对象或 `expression` 键）。 |
| `blend` | 混合模式：`NORMAL/MULTIPLY/SCREEN/ADD/OVERLAY/...`（32 种）。 |
| `flip` | `X` / `Y` 翻转。 |

关键帧属性名：`x/y/z` → `location`，`sx/sy/sz` → `scale`，`r` → `rotation_euler`，
`opacity` → `["ak_opacite"]`，`fx1_rayon` 等 → `["fx1_rayon"]`。

### 2.4 效果（`fx`）

先查目录再写参数：`nemo catalog effects <word>`（或 DSH `args="nemo catalog effects glow"`）。
每个效果返回 `kind`、`name`、`family`、`on`、`params:[{key,name,type,default,range}]`。

常用示例：

```json
{"kind": "glow",  "params": {"rayon": 30, "force": 80, "seuil": 25, "couleur": "#38bdf8"}}
{"kind": "blur",  "params": {"rayon": 12}}
{"kind": "shadow","params": {"distance": 18, "opacite": 55, "direction": 135, "couleur": "#000000"}}
{"kind": "fill",  "params": {"couleur": "#ff3d81"}}
{"kind": "vignette", "params": {"quantite": 60}}
```

- 效果编号按图层上已有效果递增：`fx1_*`、`fx2_*`…（最多 12 个）。
- `qualite` 参数通过 `fx_choice` 设置；颜色参数接受 hex / 线性 RGBA 数组。
- 效果参数改完会 `update_tag()`；关键帧写 `{"frame": 10, "fx1_rayon": 90}`。
- 0.8.9 共 151 个效果；`fx_dosage`、`neon`、`verre`、`secousse`、`feu` 等属于 0.9.0，不可用。

### 2.5 表达式与 JSX

表达式（每帧求值）：

```json
"expressions": [
  {"path": "rotation_euler", "text": "wiggle(2, 10)"},
  {"path": "rotation_euler", "text": "value + 50"},
  {"path": "rotation_euler", "text": "loopOut(\"cycle\")"}
]
```

JSX（AE 风格，无头下不能弹窗/提问/写文件）：

```json
{"jsx": "examples/nemo/annonce.jsx", "render": {"path": "out/jsx.png", "frames": [20], "comp": "Annonce"}}
```

返回 `jsx[].error`、`journal`（`$.writeln` 输出）、`unsupported`（无对应的 AE 调用）、`comps`。
详见 `examples/nemo/annonce.jsx` 与 `jsx_annonce.json`。

### 2.6 `scene3d`（mgkit 3D Set → Nemo 3D 图层）

```json
"scene3d": {
  "name": "MGSet",
  "options": {"seed": 7, "fps": 25, "frames": [0, 74], "resolution": [1920, 1080]},
  "ops": [
    {"op": "particle_field", "params": {"count": 480, "emitter": "sphere", "spread": 1.9}},
    {"op": "plexus", "params": {"count": 56, "size": 1.5}},
    {"op": "camera_move", "params": {"move": "orbit_right", "distance": 10.2, "duration": 3.0}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.035}},
    {"op": "dof", "params": {"focus_distance": 10.2, "fstop": 2.2}}
  ],
  "place": true,
  "colors": "COMP"
}
```

- `ops` 在独立场景里执行（`options` 缺省继承 comp 的 fps/帧范围/分辨率，可用 `options` 覆盖）。
- `place:true`（默认）调用 `bpy.ops.nemo_kit.decor(do="PLACE", scene="MGSet")`，把 3D 场景作为 Nemo 图层嵌入 comp。
- `colors:"COMP"` 保持 2D 图层颜色（`decor(do="COMP")`）；`"SCENE"` 采用 3D 场景的视图变换。
- `depth`（可选）：写入 3D 图层 `ak_profondeur`，控制 2D 图层平面距 3D 相机的距离；
  默认是 Nemo 自动值（"刚好在主体后面"）。实测在 Blender 静帧渲染里该值对 2D/3D 遮挡影响不稳定，
  **建议**：把文字排在 3D 元素稀疏区域，或把 3D Set 单独渲成 plate 再合成。
- 3D 场景的 `frame_start/frame_end` 必须与 comp 对齐（Nemo 帧从 0 开始）。
- 3D 相机/灯光/材质由 mgkit 算子生成；`decor` 后仍可在 Blender 里编辑 3D 场景物体。

### 2.7 `render`

静帧（PNG，走 Blender EEVEE，经 Nemo 的 `export.configure` 套用 comp 背景）：

```json
"render": {"path": "examples/renders/nemo_title_card.png", "frames": [34], "percent": 100}
```

- `frames` 多个 → 路径自动加 `_0001` 后缀（或路径里写 `{frame}`）；`frame` 单帧；`percent` 50/75/100/200。
- 成片/序列：`{"path": "out/film.mp4", "kind": "MP4", "size": "50", "image": "PNG8", "span": "COMP"}`。
  `kind`：`MP4` / `H265` / `PRORES` / `WEBM` / `PNG` / `SOUND`（`PNG` + `sequence:true` 或给 `size` 走序列导出）。
  0.8.9 的 `MP4` 默认走内置 2D 引擎（快）；`moteur:"BLENDER"` 可强制 Blender。
- 文件名冲突：成片自动改名（`film 2.mp4`）；PNG 静帧直接覆盖。
- 实测耗时（1920×1080，本机）：静帧 0.8–1.9s；3s/25fps MP4（2D 引擎）约 4–10s。

## 3. Python API（`from mgkit import nemo`）

| 函数 | 作用 |
|---|---|
| `ensure_nemo()` | 启用扩展并返回模块 id；任何 factory reset 后都要再调。 |
| `version()` / `check()` | 版本 / 状态探测（blender、nemo、effects、commands、js）。 |
| `reset_blender(empty=True)` / `open_blend(path)` / `save_blend(path)` | 场景生命周期。 |
| `comp_scenes()` / `get_comp(name=None)` | 列出/取得 Nemo comp 并设为活动场景。 |
| `new_comp(spec)` | 按 plan 的 `comp` 字典新建 comp。 |
| `add_layer(comp, spec)` | 按 plan 的图层字典添加图层（含效果/关键帧/缓动/文字动画/表达式）。 |
| `place_scene(comp, scene_name, colors=None, depth=None)` | `decor PLACE` 嵌入 3D 场景。 |
| `state(comp_name=None, include_keys=True)` | 返回 comps/layers/effects/keys 的 JSON 结构。 |
| `catalog(what="effects", word="")` | 效果或命令目录。 |
| `render_still(comp, path, frame=None, percent=100)` | 单帧 PNG。 |
| `render_movie(comp, path, kind="MP4", size="100", image="PNG8", span="COMP", finesse="AUTO", moteur="AUTO")` | 视频/序列/声音导出。 |
| `run_jsx(path, save=None)` | 运行 `.jsx`；返回 `{error, journal, unsupported, comps, saved}`。 |
| `run_plan(source, plan_path=None, overrides=None)` | 执行完整 plan；`overrides` 支持 `save/render/frame/percent/state/keep_scene`。 |
| `load_plan(source)` | 读 plan 文件或 dict。 |

`state()` 返回示例：

```json
{"comps": [{"comp": "TitleCard", "size": [1920, 1080], "fps": 25.0, "frames": [0, 74],
  "current_frame": 34, "layers": [{"name": "Title", "type": "FONT", "frames": [0, 74],
  "position": [960.0, 400.0], "scale": [100.0, 100.0], "rotation": 0.0, "opacity": 100.0,
  "keys": {"location": [0.0, 20.0], "[\"ak_opacite\"]": [0.0, 20.0]},
  "text": "NEMO × MGKIT", "size_px": 150.0,
  "effects": [{"index": 1, "kind": "glow", "enabled": true, "name": "Glow", "family": "Style"}],
  "parent": null, "blend": "NORMAL"}]}], "nemo": "0.8.9", "blender": "5.3.1"}
```

## 4. 实测注意事项

1. **帧 0 起算**：Nemo comp 与 3D decor 共享帧号；mgkit 旧 3D recipe 默认 1..150，写 `scene3d` 时把 `options.frames` 对齐 comp。
2. **颜色线性**：plan 里的 hex 会按 sRGB→线性转换；`[r,g,b]` 数组视为线性。
3. **重名**：Nemo 全项目图层名唯一；`add_layer` 后请读取返回的 `obj.name`。
4. **动画图层**：对已有关键帧的图层，先 `comp.frame_set(frame)` 再改属性；`keys` 已按此实现。
5. **效果选择**：`fx_add` 作用于当前选中图层；`add_layer` 后自动选中；连续加多个效果时索引递增。
6. **`ak_opacite` vs `ak_opacity`**：Python 属性是 `ak_opacity`，ID 属性/关键帧路径是 `ak_opacite`。
7. **`google_font`** 需要 Blender 的在线访问权限；离线时失败并保留原字体。
8. **JSX**：`{"FINISHED"}` 不代表成功；看 `error`。弹窗/提问/写文件在无头下会被判失败并关闭窗口。
9. **`start()`** 只在前台 GUI 可用；无头创建 comp 不需要 Motion 工作区。
10. **3D 遮挡**：Blender 静帧渲染里 3D 场景物体可能覆盖 2D 图层（`decor` 的深度切片在 Nemo 2D 引擎中生效，
    本机 0.8.9 对 3D 粒子场景的 2D 引擎导出在 50% 尺寸下出现花屏）；标题类画面建议让文字避开 3D 密集区，
    或把 3D 渲染成 plate 再作为 footage 图层导入。
11. **版本差异**：0.8.9 与 0.9.0 的核心 API 文件一致；0.9.0 新增 54 个算子/34 个效果（`fx_dosage`、`feu`、
    `modele3d`、`montage`、`film` 等）。用到新特性前先升级 Nemo Kit 并用 `nemo catalog` 确认。
12. **并发**：多个 Blender 进程同时跑 EEVEE 偶发 GPU 崩溃；串行重跑即可。
