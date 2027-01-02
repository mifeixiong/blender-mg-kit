---
name: blender-mg-kit
description: 以 Nemo Kit 为核心的 Blender 动态图形工具集（DSH × Blender 优先）。用声明式 JSON plan 在 Nemo Kit 里创建 comp/图层/效果/关键帧/缓动/文字动画/表达式/JSX，并用 mgkit 的 18 个确定性 3D 算子生成 Plexus、粒子、光轨、Carousel、运镜、景深等 3D Set，通过 decor 嵌入 Nemo comp 后渲染 PNG/MP4。Use when building motion-graphics comps, title cards, kinetic type, 3D motion-graphics shots, or automating Nemo Kit from DSH / CLI.
metadata:
  version: "2.0"
---

# blender-mg-kit · Nemo-first 动态图形（DSH × Blender）

仓库：`E:/code/blender-mg-kit`（GitHub `mifeixiong/blender-mg-kit`）。
依赖：Blender ≥ 5.2（实测 5.3.1）+ **Nemo Kit 0.8.9**（Blender 扩展，id `nemo_kit`）；
DSH 侧需 [dsh-blender-plugin](https://github.com/sixtysevenlf/dsh-blender-plugin)（实测 3.1.0-alpha.2.1）；
仅用 CLI 时需要 Python 3（标准库）。

> 分工：**Nemo Kit = 合成台**（comp、图层、效果、文字、表达式、JSX、导出）；
> **mgkit = 3D 摄影棚 + 场务**（18 个 3D 算子产 3D Set；`mgkit.nemo` 声明式编排；`mgkit.adapters` 接 DSH 通道）。

## 0. 通道选择（先读）

| 场景 | 用什么 | 入口 |
|---|---|---|
| 一次生成/批量/长活（推荐默认） | `blender_run(kind="headless")` | `script_file="E:/code/blender-mg-kit/mgkit/adapters/dsh_job.py"` + `args=...` |
| 已有 GUI 会话，想改一步看一眼 | `blender_py`（持久内核，**不重置场景**） | `from mgkit.adapters import dsh_live` |
| 已有 `.blend` 的最终 Nemo 渲染 | `blender_run(kind="headless")` 调 `nemo render`，或 `blender_run(kind="render")`（仅纯 3D 场景） | 见下 |
| 人在终端 / CI | CLI 包装器（每次新起 Blender 进程，较慢） | `python tools/run_mgkit.py ...` |
| 3D 建模/材质/审计（插件自带能力） | `blender_op` / `dsh_blender_runtime` | 与 `blender-modeling` 技能配合 |

**Windows 注意**：
- DSH `args` 里用**正斜杠**路径（`E:/code/...`）；反斜杠会被当作转义吃掉。
- CLI 包装器 `tools/run_mgkit.py` 与 `tools/install_nemo.py` 已用 `CREATE_NO_WINDOW` 隐藏控制台；
  自己在 PowerShell 里起 Blender 时用 `Start-Process -WindowStyle Hidden` 或 `pythonw`，避免弹窗。
- DSH headless 默认 `--factory-startup`，Nemo 扩展会被禁用；`dsh_job.py` 已自动重新启用，无需手动处理。

## 1. DSH headless：`blender_run` + `dsh_job.py`

```text
blender_run(action="submit", kind="headless",
  script_file="E:/code/blender-mg-kit/mgkit/adapters/dsh_job.py",
  args="plan E:/code/blender-mg-kit/examples/nemo/title_card.json",
  outdir="E:/code/out/title", out_json="E:/code/out/title/result.json",
  timeout_ms=300000)
# 然后 wait / collect
```

`args` 子命令（与 `mgkit/cli.py` 同义）：

| args | 作用 |
|---|---|
| `plan <plan.json> [--save x.blend] [--render out.png] [--frame N] [--percent 50] [--state]` | 执行 Nemo plan（最常用） |
| `nemo state [--project x.blend] [--comp NAME] [--no-keys]` | 读 comp/图层/效果/关键帧 JSON |
| `nemo catalog effects [word]` / `nemo catalog commands [word]` | 查 151 个效果 / 530 个命令及参数键 |
| `nemo presets [word]` | 列出 20 个示例/插件效果预设（`examples/nemo/presets.json`，含 plugins/effects/plan/render） |
| `nemo check` | 确认 Blender/Nemo 版本与可用性 |
| `nemo render <out.png|out.mp4> --project x.blend --comp NAME [--frame N] [--kind MP4 --size 50]` | 渲染静帧或成片 |
| `nemo jsx <file.jsx> [--save out.blend]` | 无头跑 AE 风格 JSX |
| `run <op> --set k=v ... [--render out.png --frame N]` / `recipe <file.json>` / `catalog` / `describe <op>` | 旧 3D Set 算子（仍可用） |

**结果协议**：stdout 同时打印 `MGKIT_RESULT {json}` 和最后一行 `HEADLESS {json}`；
插件把 `HEADLESS` 解析为 `result.parsed`，`out_json` 落盘，`outdir` 顶层文件进 artifacts。
`DSH_OUTDIR` 存在时默认把结果写到 `DSH_OUTDIR/result.json`。失败时 `HEADLESS {"ok":false,...}` + 非零退出。

## 2. DSH GUI：`blender_py` + `dsh_live.py`（持久内核，不重置场景）

```python
import sys; sys.path.insert(0, r"E:/code/blender-mg-kit")
from mgkit.adapters import dsh_live
dsh_live.status()                       # blender / nemo / 当前场景 / comps
dsh_live.plan(r"E:/code/blender-mg-kit/examples/nemo/title_card.json")  # 默认 keep scene
dsh_live.state("TitleCard")             # 图层/效果/关键帧
dsh_live.run("camera_move", {"move": "orbit_right", "duration": 3.0})   # 在当前场景跑 3D op
```

跑完用 `blender_py(see=True)` 或 `blender_see(viewpoint="camera")` 看画面；
改一步 → 看一步 → 再改。不要用 `read_factory_settings` 清掉用户场景；
需要空场景时显式 `dsh_live.plan(plan, reset=True)`。

## 3. 声明式 Nemo Plan（核心）

一个 JSON 文件 = 一个 comp + 若干图层 + 3D Set + 渲染/保存。相对路径按**仓库根**解析。

```json
{
  "comp": {"name": "TitleCard", "preset": "16_9", "rate": "25", "seconds": 3, "color": "#05070f"},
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
    "place": true, "colors": "COMP"
  },
  "layers": [
    {"kind": "SOLID", "name": "BG", "color": "#0a1024", "x": 960, "y": 540, "sx": 480, "sy": 270},
    {"kind": "TEXT", "name": "Title", "text": "HELLO", "color": "#ffffff",
     "x": 960, "y": 420, "size": 150,
     "keys": [{"frame": 0, "y": 520, "opacity": 0}, {"frame": 20, "y": 420, "opacity": 100}],
     "ease": "BOTH",
     "fx": [{"kind": "glow", "params": {"rayon": 30, "force": 80, "couleur": "#38bdf8"}}],
     "animate_text": {"style": "UP", "by": "1", "out": "IN"},
     "expressions": [{"path": "rotation_euler", "text": "wiggle(2, 6)"}]}
  ],
  "render": {"path": "examples/renders/out.png", "frames": [34]},
  "save": "examples/nemo/out/title_card.blend"
}
```

图层字段：`kind`（SOLID/TEXT/RECT/ELLIPSE/NULL/GRADIENT/ADJUST）、`name`、`color`（hex 或线性 RGB）、
`x/y`（像素，左上角原点）、`sx/sy`（%）、`r`（度）、`opacity`（0-100）、TEXT 的 `text/size(px)/align/tracking/line_height`、
`fx:[{kind,params}]`、`keys:[{frame, x,y,sx,sy,r,opacity, fx1_rayon,...}]`、`ease`（BOTH/IN/OUT）、
`animate_text:{style,by,out}`、`expressions:[{path,text}]`、`blend`、`flip`。

`scene3d`：先建独立 3D 场景并跑 mgkit ops（options 缺省继承 comp 的 fps/帧范围/分辨率），
`place:true` 时用 `bpy.ops.nemo_kit.decor(do="PLACE", scene=...)` 嵌入 comp；`colors:"COMP"` 保持 2D 图层颜色。

`render`：`frames:[..]` 出 PNG 静帧（多帧自动加 `_0001` 后缀，或路径里写 `{frame}`）；
`kind:"MP4"|"PRORES"|"WEBM"|"H265"|"SOUND"` 走 `bpy.ops.nemo_kit.export` 成片；`percent`/`size` 控尺寸。
`jsx`：可写一个/多个 `.jsx` 路径（AE 风格脚本，禁止弹窗/提问）。

## 4. 从零到交付的标准流程

1. **确认环境**：`nemo check`（或 `dsh_live.status()`）看 Nemo 0.8.9 是否可用。
2. **查目录，不要猜**：`nemo catalog effects <word>` 拿效果 kind 与参数键（如 glow 的 `rayon/force/seuil/couleur`）；
   旧 3D op 用 `catalog` / `describe <op>`。
3. **先写小 plan**：comp + 背景 + 1 个文字层，渲染 1 帧（`--percent 50` 更快）→ 读图确认版式。
4. **迭代**：加效果/关键帧/缓动/文字动画/表达式；每轮渲染 1-2 帧并用读图工具看；
   动画至少看两个帧（如 frame 10 与 40）确认在动且不穿帮。
5. **加 3D Set（可选）**：写 `scene3d.ops`，帧范围与 comp 对齐（Nemo 帧从 **0** 开始）；
   3D 元素可能遮挡 2D 图层：把文字放在 3D 元素稀疏区，或单独渲 3D plate 后再合成。
6. **保存 + 渲染**：`save` 留 `.blend`；静帧 PNG 验证；成片用 `kind:"MP4"`（0.8.9 走 Nemo 2D 引擎，快）。
7. **交付**：把渲染路径、comp 名、`.blend` 路径和结果 JSON 汇报给用户。

## 4.1 插件效果预设（优先复用，不要重复造）

- **2D 平面效果**（`examples/nemo/fx2d_*.json`）：halftone（trame/tramage/croise）、longshadow（shadow/extrude）、neon_light（stroke/glow/flare/bolt/rays）、glitch_vhs（crt/glitch/vhs/aberration）、kaleido_distort（kaleido/turb/wave/ripple）、color_looks（Magic Bullet 调色栈）、transitions（wipe/iris/blocks/stores/brule/radial）、ascii_crt（ascii/crt/mosaic）、keying（key/sansnoir/luma）、bg_motion（reseau/ondes/particles/stars）。
- **3D 效果**（`examples/nemo/mg3d_*.json`）：form_field / mir_surface / tao_ribbon / echospace / lux_beams / horizon_grid。
- 先 `nemo presets [word]` 找最接近的 plan，复制修改 `comp/layers/fx/keys`；对照表见 `docs/plugin-effects.md`。
- 新增 3D 算子参数：`describe form_field` 等（`python tools\run_mgkit.py describe <op>`）。

## 5. 旧 3D Set 算子速查（`run <op>` / `scene3d.ops`）

| 组 | op | 用途 |
|---|---|---|
| primitives | `primitive` `array` `domino` | 基础体+舞台 / 三维阵列 / 骨牌连锁 |
| spatial | `carousel` `image_wall` `multiplane` `projection` | 环形卡片 / 图片墙 / 多层视差 / 相机投射 |
| networks | `plexus` `connector` | 邻近连线网络 / 电路走线 |
| lines | `super_lines` `line_growth` `light_trails` | 流动霓虹线 / 路径生长 / 彗星光轨 |
| particles | `particle_field` `wind_sway` `liquid_flow` | 粒子星云 / 风摆卡片 / 液体流带 |
| camera | `camera_move` `camera_shake` `dof` | 9 种运镜 / 抖动 / 景深 |
| plugin3d | `form_field` `mir_surface` `tao_ribbon` `echospace` `lux_beams` `horizon_grid` | Trapcode Form / Mir / Tao+3DStroke / Echospace / Lux / Horizon 的 3D 复刻（新增） |

组合规则：先 `camera_move` 后 `camera_shake`，`dof` 最后；造景 op 不覆盖已有相机；
`multiplane`/`projection` 自己动相机，不要再叠 `camera_move`。完整参数表见 `docs/<module>.md`。

## 6. 坑（务必遵守）

- **Nemo comp 第一帧是 0**；25fps × 3s = 0..74。
- **颜色是线性 RGB**：plan 里写 hex 会自动转线性；手写 `[r,g,b]` 视为线性。
- **图层名全项目唯一**：重名会变 `.001`，后续引用前先读 `state` 里的真实名字。
- **改已有关键帧的图层前先 `frame_set(frame)`**（plan 的 keys 已自动处理）。
- **`fx_add` 只作用于当前选中图层**；plan 每层自动选中；连续加效果编号 `fx1_`, `fx2_`…。
- **`ak_opacite` 是底层 ID 属性，Python 属性是 `ak_opacity`**；关键帧路径写作 `["ak_opacite"]`。
- **Nemo 0.8.9 没有** `fx_dosage`、`feu`、`modele3d`、`neon` 等 0.9.0 特性；先 `nemo catalog` 确认。
- **`bpy.ops.nemo_kit.start()` 只能前台 GUI 用**，无头不需要。
- **google_font 需在线权限**；离线时用默认字体。
- **JSX 成功不能只看 `{"FINISHED"}`**：看 `nemo jsx` 返回的 `error/journal`；弹窗/提问在无头下直接失败。
- **3D Set 的相机/帧范围**要与 comp 对齐；`decor` 后 3D 物体可能在 Blender 静帧渲染里遮住 2D 图层（见上）。
- **DSH `args` 用正斜杠**；`script_file` 会被内联，入口文件不能写 `from __future__ import annotations`。
- 多个 Blender 进程并发跑 EEVEE 偶发 GPU 崩溃，串行重跑即可。

## 7. 仓库与参考

- `mgkit/nemo.py`：Nemo 桥 + plan 执行器（`run_plan/add_layer/state/catalog/render_still/render_movie/run_jsx`）。
- `mgkit/adapters/dsh_job.py` / `dsh_live.py`：DSH headless / GUI 入口。
- `examples/nemo/*.json`：title_card / kinetic_type / three_d_launch / jsx_annonce。
- `docs/nemo.md`：plan 字段与 API 全表；`docs/dsh.md`：DSH 集成细节；`docs/plugin-effects.md`：AE 插件效果复刻对照；`README.md`：总览。
- 测试：`python tests/run_nemo_plans.py`、`python tests/run_recipes.py`。
