# blender-mg-kit

**Agent-first motion-graphics ops for Blender.** 把 AE 插件里真正值得迁移到 Blender 的能力，做成「一句话调用」的无头算子：真三维基础体与阵列、图片空间、Plexus 点线网络、流线/生长/光轨、粒子/风摆/液体流、Twitch 抖动 / EasyCam 运镜 / 景深。

![Hero — particle nebula + plexus cage + orbit + handheld shake + DOF](examples/renders/showcase_plexus_nebula.png)

> 不是移植 AE 插件（它们闭源且绑定 AE 图层体系），而是用 Blender 的原生能力重建同等能力：Geometry Nodes、F-Curve 噪波、UV 投影、关键帧缓动。
> 文字动画、二维形状/角色绑定、Halftone/LongShadow 这类 2D 屏幕效果仍建议留在 AE —— 见文末「边界」。

## 为什么是「算子」

- **18 个 op / 6 个组**，全部是纯 JSON 参数 + 确定性种子，适合 agent 直接调用，也适合人用 CLI 或打开 `.blend` 继续改。
- **一条 CLI**：`catalog`（看全部算子与 schema）→ `describe <op>` → `run <op>` → `recipe <file.json>`。
- **机器可读结果**：成功输出 `MGKIT_RESULT {json}`，失败输出 `MGKIT_ERROR {json}` 且退出码 1。
- **可组合**：每个 op 用独立 collection 与命名空间；相机 op 可叠加在任意造景之后。
- **真三维**：真实透视/视差、Geometry Nodes 驱动、Scene Time 动画（不逐帧烘焙），EEVEE 单帧约 1–3 秒（1280×720）。
- **可进 AE 合成**：`--transparent` 输出 RGBA PNG 序列，`--render-frames` 批量出帧。

环境：核心库（`mgkit/` + recipes）只需要 **Blender 5.3.x**（实测 5.3.1），零第三方 Python 依赖，只用 Blender 自带 Python。重跑 `examples/cases/` 的建模案例需要 DSH + [dsh-blender-plugin](https://github.com/sixtysevenlf/dsh-blender-plugin)，生成总览拼图需要 Pillow —— 详见下方[依赖](#依赖--requirements)。

## 快速开始

Windows 下推荐用隐藏窗口包装器（不弹控制台、自动回显输出）：

```powershell
cd E:\code\blender-mg-kit

python tools\run_mgkit.py catalog                 # 18 个 op 的参数 schema
python tools\run_mgkit.py describe plexus         # 单个 op 的完整说明

# 单算子：生成 + 渲染
python tools\run_mgkit.py run plexus --set count=90 --set max_distance=0.95 `
    --render out\plexus.png --frame 30 --json

# 多算子 recipe（含镜头/动画/渲染设置）
python tools\run_mgkit.py recipe examples\recipes\showcase_plexus_nebula.json --json
python tools\run_mgkit.py recipe examples\recipes\networks_plexus_demo.json --save out\plexus.blend --json
```

等价的原始调用（跨平台 / 在 DSH Blender 插件里）：

```powershell
& "D:\program\steam\steamapps\common\Blender\blender.exe" -b --factory-startup --python-exit-code 1 `
    -P mgkit\cli.py -- run plexus --params '{"count": 90}' --render out.png --frame 30 --json
```

常用全局参数：`--save x.blend`、`--render x.png`、`--frame N`、`--render-frames 1,30,60`、`--engine eevee|cycles|workbench`、`--samples N`、`--resolution 1280x720`、`--fps 30`、`--frames 1-150`、`--seed N`、`--transparent`、`--no-glare`、`--view-transform AgX|Standard`、`--report result.json`、`--json`。

## 依赖 / Requirements

| 用途 | 依赖 | 版本 / 说明 |
|---|---|---|
| 运行 `mgkit` 算子、CLI、`examples/recipes/` | **Blender** | 5.3.x（实测 **5.3.1**，Steam 版）；只使用 Blender 自带 Python 与 `bpy`/`bmesh`/`mathutils`，**无第三方 Python 包**。5.3 的 `scene.compositing_node_group`、Geometry Nodes 接口与 4.x 有差异，暂只验证 5.3.1。 |
| 运行 `tools/run_mgkit.py`、`tests/run_recipes.py`、`tests/check_cases.py` | Python 3 | 仅标准库（实测 3.14）；通过 `BLENDER_EXE` 环境变量可覆盖 Blender 路径（默认 `D:\program\steam\steamapps\common\Blender\blender.exe`）。 |
| **重跑 `examples/cases/` 建模案例** | [dsh-blender-plugin](https://github.com/sixtysevenlf/dsh-blender-plugin)（DSH 插件） | 实测 **v3.1.0-alpha.2.1**（addon v2.1.1 / protocol 13）。案例脚本通过 `blender_run(kind="headless")` 启动作业，并 `import dsh_blender_runtime`（`geo` / `sweep` / `material` / `audit_mesh` 等，来自插件随包的 `blender-modeling` 技能）。不装插件也能运行全部 18 个 mgkit 算子与 15 个 recipe。 |
| 生成 `examples/cases/contact_sheet.png` | Python + Pillow（可选） | `python examples/cases/make_contact_sheet.py`；仅拼图脚本需要，核心库不需要。 |
| 把 PNG 序列编码成 MP4（可选） | ffmpeg | 本库只出单帧/序列；编码用 Blender 自带动画渲染或 ffmpeg。 |

**dsh-blender-plugin 的安装**：在 DeepSeek Harness 中按其仓库 [README](https://github.com/sixtysevenlf/dsh-blender-plugin) 安装（npm 安装 + addon zip），启用后即获得 `blender_run` / `blender_op` 等工具和随包的 `blender-modeling` 技能。插件在 Windows / macOS / Linux 均可用；无 GUI 时用 `blender_run(kind="headless")` 跑全新 Blender 进程即可，不需要打开 Blender 界面。

```powershell
# 可选：指定自己的 Blender 可执行文件
$env:BLENDER_EXE = "D:\program\steam\steamapps\common\Blender\blender.exe"
```

## 算子目录

| 组 | op | 对应 AE 脚本 / 插件 | 做什么 |
|---|---|---|---|
| primitives | `primitive` | 创建 3D 盒子/球/圆柱/墙/骨牌/金字塔 | 倒角金属/半光泽基础体 + 三点布光舞台（6 种 kind） |
| primitives | `array` | 3D 对象高级阵列绑定、3D 空间摆放、Layers2Grid | line / grid / circle / helix / sphere / shell 六种三维阵列 + 尺寸/旋转/颜色变化 |
| primitives | `domino` | 创建 3D 骨牌 | 骨牌链错峰倒下（关键帧，无穿插） |
| spatial | `carousel` | Carousel Creator | 环形图片卡片旋转展示（真实图片或渐变占位卡片） |
| spatial | `image_wall` | ImagesWall / 图片墙 | rows×cols 图片/卡片墙 + 无缝正弦波浪 |
| spatial | `multiplane` | pt_Multiplane | 多层图片在不同深度 + 推近/环绕/平移，真视差 |
| spatial | `projection` | Projection 3D | 把图片/程序纹理从固定投影机位投到 3D 几何（UV 逐顶点烘焙），相机运动有真实透视 |
| networks | `plexus` | Plexus、Connect Layers PRO | 邻近连线网络：KDTree 连边、霓虹圆管、实例节点、沿边脉冲 |
| networks | `connector` | Dojo Array Connector、circuitFX | 节点阵列 + 电路折线/直线连接 + 沿路径生长的脉冲 |
| lines | `super_lines` | Super Lines、Trails | 4D 噪波驱动的流动霓虹线条，渐变 + 粗细变化 |
| lines | `line_growth` | foxReveal 路径生长 | spiral / arc / wave / circle / zigzag 路径错峰生长（Trim Curve） |
| lines | `light_trails` | Speed Lines、拖尾 | 白热头 + 渐细尾的彗星光轨，可循环 |
| particles | `particle_field` | Trapcode Particular | GN 粒子云：发射体形状 + 风 + 湍流 + 重力，发光或受光实例 |
| particles | `wind_sway` | Wind、AutoSway | 挂杆下成片卡片随风摆动（位置相位 + 噪波） |
| particles | `liquid_flow` | Super Liquids | 光泽/自发光液体流带（4D 噪波起伏 + 变半径） |
| camera | `camera_shake` | Twitch / Wiggle | 在相机 location/rotation F-Curve 上叠加 Noise 修改器；handheld / twitch / impact |
| camera | `camera_move` | EasyCam 运镜助手 | 9 种预设运镜（推/拉/环绕/横移/升降/甩镜）+ 8 种缓动，逐关键帧 look-at |
| camera | `dof` | Fast Bokeh / Camera Lens Blur | 对焦物体/距离、f-stop、光圈叶片 |

每个 op 的完整参数表、CLI 示例与限制见 [docs/](docs/)：
[primitives](docs/primitives.md) · [spatial](docs/spatial.md) · [networks](docs/networks.md) · [lines](docs/lines.md) · [particles](docs/particles.md) · [camera](docs/camera.md)。

## 效果预览

| | |
|---|---|
| ![primitives](examples/renders/primitives_showcase.png) `primitives_showcase` | ![carousel](examples/renders/spatial_carousel_images.png) `spatial_carousel` |
| ![projection](examples/renders/spatial_projection_f0001.png) `spatial_projection`（帧 1） | ![projection f60](examples/renders/spatial_projection_f0060.png) 同场景帧 60：贴图钉在物体上，视差变化 |
| ![plexus](examples/renders/networks_plexus_sphere.png) `networks_plexus` | ![connector](examples/renders/networks_connector_circuit.png) `networks_connector` |
| ![lines](examples/renders/lines_super_lines.png) `lines_super_lines` | ![particles](examples/renders/particles_galaxy.png) `particles_galaxy` |
| ![wind](examples/renders/particles_wind_sway.png) `particles_wind_sway` | ![dof](examples/renders/camera_dof_bokeh.png) `camera_dof_bokeh` |

更多预览（含多帧动画对照）在 [examples/renders/](examples/renders/)，全部由 `examples/recipes/` 里的 recipe 直接产出。

## 案例展示（blender-modeling 建模 + mgkit 动效）

[examples/cases/](examples/cases/) 里有 5 个完整案例：用 **blender-modeling** 运行时（`geo` / `sweep` / `material` / `audit_mesh`）建模英雄场景，再叠加 mgkit 动效算子，每个案例产出 3 张 1280×720 成图 + 可编辑 `case.blend` + `case.json` 清单（建模对象、op 参数、audit 回执、md5），**全部 audit_mesh verdict = pass**。

![Showcase cases](examples/cases/contact_sheet.png)

| 案例 | 建模对象 | mgkit 算子 | 成图 |
|---|---|---|---|
| [发布会舞台 / Launch Stage](examples/cases/launch_stage/) | 18 | particle_field · camera_move · camera_shake · dof | [0018](examples/cases/launch_stage/render_0018.png) · [0050](examples/cases/launch_stage/render_0050.png) · [0088](examples/cases/launch_stage/render_0088.png) |
| [数据核心 / Data Core](examples/cases/data_core/) | 112 | plexus · camera_move · camera_shake · dof | [0012](examples/cases/data_core/render_0012.png) · [0054](examples/cases/data_core/render_0054.png) · [0096](examples/cases/data_core/render_0096.png) |
| [旋转画廊 / Gallery Carousel](examples/cases/gallery_carousel/) | 43 | carousel · particle_field · camera_shake · dof | [0001](examples/cases/gallery_carousel/render_0001.png) · [0055](examples/cases/gallery_carousel/render_0055.png) · [0110](examples/cases/gallery_carousel/render_0110.png) |
| [荣耀之夜 / Award Night](examples/cases/award_night/) | 18 | line_growth · light_trails · particle_field · camera_move · camera_shake · dof | [0025](examples/cases/award_night/render_0025.png) · [0055](examples/cases/award_night/render_0055.png) · [0085](examples/cases/award_night/render_0085.png) |
| [液态光廊 / Liquid Lounge](examples/cases/liquid_lounge/) | 42 | liquid_flow · particle_field · camera_move · camera_shake · dof | [0016](examples/cases/liquid_lounge/render_0016.png) · [0055](examples/cases/liquid_lounge/render_0055.png) · [0096](examples/cases/liquid_lounge/render_0096.png) |

案例由 `build_case.py` 一键重跑（`blender_run(kind="headless")`，需 DSH blender 插件的 `dsh_blender_runtime`）；场景构成、复现命令和踩坑记录见 [examples/cases/README.md](examples/cases/README.md)。
## 给 agent 的用法

完整开发/调用契约见 [AGENTS.md](AGENTS.md)，可复用技能见 [skills/blender-mg-kit/SKILL.md](skills/blender-mg-kit/SKILL.md)。要点：

1. **先看 schema**：`catalog` 返回每个 op 的 `params`（类型、默认值、范围、枚举、描述）、`example`、`notes`。不要猜参数名。
2. **一次只调一个 op 或写 recipe**：`run <op> --set key=value` 适合微调；`recipe` 把多个 op 串起来，顶层可写 `fps`、`frames`、`resolution`、`seed`、`render`、`save`。
3. **读结果**：`MGKIT_RESULT` 里有 `ops[].summary`（对象数、节点数、集合名…）、`saved`、`renders`；失败时看 `MGKIT_ERROR.error`，加 `MGKIT_DEBUG=1` 拿 traceback。
4. **组合约定**：造景 op 只在场景没有相机时才设置相机；`camera_move` 会重建相机曲线，所以顺序是 **先 `camera_move`，后 `camera_shake`**；`dof` 随时可加。
5. **确定性**：全局 `--seed` + 每个 op 的 `seed` 参数；同样的输入得到同样的几何。
6. **进 AE**：`--transparent` + `--render-frames 1,30,60` 出 RGBA PNG 序列；或在 Blender 里直接按帧区间渲染动画。

Recipe 示例（[examples/recipes/showcase_plexus_nebula.json](examples/recipes/showcase_plexus_nebula.json)）：

```json
{
  "fps": 30, "frames": [1, 150], "resolution": [1280, 720], "seed": 7,
  "steps": [
    {"op": "particle_field", "params": {"count": 900, "emitter": "sphere", "spread": 3.3, "size": 0.032, "colors": ["#27e0ff", "#ff58d8", "#ffb86b", "#8a7dff"], "emission": 2.2, "turbulence": 0.65, "seed": 5}},
    {"op": "plexus", "params": {"count": 78, "shape": "sphere", "size": 1.85, "max_distance": 0.8, "max_links": 3, "node_size": 0.034, "line_width": 0.009, "color_a": "#27e0ff", "color_b": "#ff3bd4", "glow": 2.8, "pulse_speed": 0.4, "seed": 7}},
    {"op": "camera_move", "params": {"move": "orbit_right", "origin": "default", "target": [0, 0, 0], "distance": 9.6, "height": 1.6, "azimuth": 28, "angle": 32, "duration": 3.2, "ease": "in_out", "lens": 52}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.035, "rotation": 0.28, "seed": 3}},
    {"op": "dof", "params": {"focus_distance": 9.6, "fstop": 2.2, "blades": 7}}
  ],
  "render": {"path": "examples/renders/showcase_plexus_nebula.png", "frames": [46]}
}
```

## 仓库结构

```
mgkit/
  core.py           算子注册表、参数校验、Runtime（材质/相机/灯光/集合）
  cli.py            catalog / describe / run / recipe
  render.py         EEVEE / Cycles 静帧渲染 + Blender 5.3 合成器 Bloom
  ops/              primitives / spatial / networks / lines / particles / camera
tools/run_mgkit.py  Windows 隐藏窗口包装器（可选）
tests/run_recipes.py  catalog + 全部 recipe 回归测试（纯标准库）
tests/check_cases.py  案例清单校验（audit=pass + md5 + 1280×720）
docs/               每个模块的中文参数手册
examples/recipes/   15 个 recipe（含 1 个跨模块 showcase）
examples/renders/   65 张 1280×720 预览与多帧对照
examples/assets/    6 张程序生成的样例图片
examples/cases/     5 个 blender-modeling 建模 + mgkit 动效案例（build_case.py / case.blend / case.json / 3 张成图）
skills/blender-mg-kit/SKILL.md  DSH 技能说明
```

## 测试

```powershell
python tests\run_recipes.py                 # catalog + 全部 recipe
python tests\run_recipes.py --only plexus   # 只跑文件名含 plexus 的 recipe
python tests\run_recipes.py --engine cycles # 换渲染器
python tests\check_cases.py                 # 5 个建模案例：audit=pass + 文件/md5/1280×720
```

当前状态：**18 个 op、15 个 recipe 全部通过**（约 30 秒，EEVEE，1280×720）；**5 个建模案例全部通过** `check_cases`（audit_mesh verdict = pass）。

## 边界与已知限制

- **不迁的**：文字动画（Monkey 系列、Typemonkey、Curva…）、二维形状变形/切片、2D 角色绑定（Duik、Limber…）、Halftone / LongShadow / Shade_It 等屏幕空间 2D 效果、Sapphire / Magic Bullet 这类 2D 合成与调色——留在 AE（或 Resolve）效率更高，硬迁到 Blender 只会更慢更难改。
- **不是 AE 导出器**：没有 `.aep` 导入导出；与 AE 的协作方式是 PNG/EXR 序列（`--transparent`）或把 `.blend` 交给 Blender 继续做。
- **无视频编码**：本工具只出单帧/序列；编码用 Blender 自带动画渲染或 ffmpeg。
- **EEVEE 并发**：多个 Blender 进程同时用 GPU 跑 EEVEE 偶尔会 `EXCEPTION_ACCESS_VIOLATION`（实测在 6 个并发子智能体时出现过），串行重跑即可；需要稳定批量渲染时建议串行或改用 `--engine cycles`。
- **版本**：只在 Blender 5.3.1 实测（5.3 的 `scene.compositing_node_group`、GN 接口等与 4.x 有差异）。

## License

MIT © 2026 mifeixiong