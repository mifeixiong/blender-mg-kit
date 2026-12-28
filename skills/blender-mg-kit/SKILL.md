---
name: blender-mg-kit
description: 用 Blender 无头生成 AE 风格的动态图形与三维包装镜头：3D 基础体/阵列/骨牌、Carousel/图片墙/Multiplane/相机投射、Plexus 点线网络与电路走线、Super Lines/线条生长/光轨、Particular 粒子/风摆/液体流、Twitch 相机抖动/EasyCam 运镜/景深。Use when building 3D motion-graphics shots, titles backgrounds, particle/line effects, camera moves or image walls in Blender from an agent or CLI.
metadata:
  version: "1.0"
---

# blender-mg-kit · Blender 动态图形算子库

仓库：`E:\code\blender-mg-kit`（GitHub `mifeixiong/blender-mg-kit`）。依赖：Blender 5.3.x（实测 5.3.1）即可运行全部 18 个算子与 15 个 recipe；重跑 `examples/cases/` 建模案例另需 [dsh-blender-plugin](https://github.com/sixtysevenlf/dsh-blender-plugin)（提供 `blender_run` 与 `dsh_blender_runtime`，实测 v3.1.0-alpha.2.1）；拼总览图需 Pillow（可选）。

18 个无头 Blender 算子，把 AE 插件里值得迁移的能力（Plexus、Trapcode、Carousel、Projection 3D、Twitch、EasyCam…）用 Blender 原生 Geometry Nodes / F-Curve / UV 投影重建，统一成 JSON 参数 + 确定性种子 + 机器可读结果。

## 何时使用

- 需要真三维包装镜头：基础体产品感展示、三维阵列、骨牌连锁、图片环/图片墙、多层视差、相机投射（投影映射）。
- 需要程序化动效背景：Plexus 点线网络、电路走线、流动霓虹线、路径生长、彗星光轨、粒子星云、风摆卡片、液体流带。
- 需要给已有 Blender 场景加运镜/抖动/景深：`camera_move` / `camera_shake` / `dof`。
- 不适合：二维文字动画、形状变形、2D 角色绑定、Halftone/LongShadow 这类屏幕空间效果、调色磨皮 —— 留在 AE / Resolve。

## 调用方式

工作目录切到仓库根；Windows 下用隐藏窗口包装器（不弹控制台、回显输出）：

```powershell
python tools\run_mgkit.py catalog                 # 全部 op 的 JSON schema
python tools\run_mgkit.py describe plexus         # 单个 op 的完整参数说明
python tools\run_mgkit.py run plexus --set count=90 --set max_distance=0.95 --render out.png --frame 30 --json
python tools\run_mgkit.py recipe examples\recipes\showcase_plexus_nebula.json --json
```

在 DSH Blender 插件 / 其他环境：`blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- <同样的参数>`。Blender 路径默认 `D:\program\steam\steamapps\common\Blender\blender.exe`，可用环境变量 `BLENDER_EXE` 覆盖。

结果：成功行 `MGKIT_RESULT {json}`（含 `ops[].summary`、`saved`、`renders`），失败行 `MGKIT_ERROR {json}` + 退出码 1；`MGKIT_DEBUG=1` 给 traceback。

## 标准工作流

1. `catalog` / `describe <op>` 看参数名、默认值、范围、枚举；**不要猜参数**。
2. 单镜头：`run <op> --set key=value ... --render out.png --frame 30`（`--set` 值按 JSON 解析，`#ff3366` 这类颜色直接写）。
3. 组合镜头：写 recipe JSON 放 `examples/recipes/` 或临时目录，`steps` 里按顺序列 `{"op": ..., "params": {...}}`；顶层可写 `fps`、`frames`、`resolution`、`seed`、`render`、`save`。
4. 用 `--render-frames 1,30,60` 或 `--render "..._{frame}.png"` 看多帧确认运动；**必须用读图工具看渲染结果**，不满意就改参数重跑。
5. 交付：`--save out.blend` 留可编辑工程；`--transparent` 出 RGBA PNG 序列给 AE 合成；批量帧用 `--render-frames`。

## 算子速查

| 组 | op | 用途 | 关键参数（先 describe 再调） |
|---|---|---|---|
| primitives | `primitive` | 倒角金属基础体 + 舞台 | kind(box/sphere/cylinder/wall/pyramid/domino), size, color, metallic, roughness, emission, count, palette |
| primitives | `array` | 三维阵列 | kind, pattern(line/grid/circle/helix/sphere/shell), count, rows, cols, spacing, radius, variation |
| primitives | `domino` | 骨牌连锁倒下 | count, spacing, size, delay, fall_angle, duration |
| spatial | `carousel` | 环形图片卡片 | count, radius, images/image_dir, colors, rotation_speed, tilt, camera_distance |
| spatial | `image_wall` | 图片墙 + 波浪 | rows, cols, images/image_dir, colors, wave, wave_cycles, wave_mode, gap_x/gap_y |
| spatial | `multiplane` | 多层视差 | count, images, spread, front_scale, camera_move(push_in/orbit/pan/static), speed, colors |
| spatial | `projection` | 相机投影映射 | image/pattern/colors, geometry(boxes/plane/grid/spheres), subdiv, camera_move, orbit_angle, projector_lens |
| networks | `plexus` | 邻近连线网络 + 脉冲 | count, shape, size, max_distance, max_links, node_size, line_width, color_a/color_b, glow, pulse_speed |
| networks | `connector` | 节点阵列 + 电路走线 | cols, rows, spacing, tilt, style(circuit/direct), links, reach, line_width, color, pulse_color, pulse_speed |
| lines | `super_lines` | 流动霓虹线条 | count, length, thickness, color1/color2, speed, turbulence, glow |
| lines | `line_growth` | 路径生长 | shape(spiral/arc/wave/circle/zigzag), count, duration, stagger, loop, thickness, color1/color2 |
| lines | `light_trails` | 彗星光轨 | count, length, thickness, color, head_color, speed, taper, turbulence, glow |
| particles | `particle_field` | 粒子星云 | count, emitter, spread, size, wind, turbulence, gravity, shape, colors, emission, swirl |
| particles | `wind_sway` | 风摆卡片墙 | cols, rows, card_width, card_height, amplitude, frequency, colors, gap, emission |
| particles | `liquid_flow` | 液体流带 | count, length, thickness, color, speed, turbulence, material(glossy/emissive), spread |
| camera | `camera_shake` | 手持/强抖/冲击 | mode(handheld/twitch/impact), strength, rotation, scale, speed, seed, channels |
| camera | `camera_move` | 9 种运镜 + 缓动 | move(push_in/pull_out/orbit_left/orbit_right/dolly_left/dolly_right/crane_up/crane_down/whip_pan), target, distance, height, azimuth, angle, amount, duration, ease, origin, lens |
| camera | `dof` | 景深/散景 | focus_object / focus_distance, fstop, blades |

## 组合规则（避免踩坑）

- 造景 op 只在场景**没有相机**时才设置相机；已有相机时不会动它。
- `camera_move` 会重建相机的 location/rotation 曲线（覆盖旧运镜/旧抖动）→ recipe 顺序必须是 **先 move，后 shake**，`dof` 放最后或任意。
- `multiplane` / `projection` 自己会移动并关键帧化相机；不要再和 `camera_move` 同时用（可后接 `camera_shake` / `dof`）。
- 每个 op 有自己的 collection（`Primitives_Hero`、`Plexus`、`Carousel`…）；叠放多个效果时注意它们都以原点为中心，必要时用 `location`/相机 target 调整。
- 默认 30 fps、帧范围 1–150、1280×720、EEVEE + 合成器 Bloom；`--no-glare` 关辉光；AgX 下自发光建议强度 1.5–3（过曝发白），想要更鲜艳霓虹可加 `--view-transform Standard`。
- 发光/纯特效场景自带深色 World，不加灯；实体几何 op 自带三点布光与地面。
- 同输入 + 同 seed = 同几何；需要不同随机效果改 op 的 `seed` 或全局 `--seed`。
- 6 个以上 Blender 进程并发跑 EEVEE 偶发 GPU 崩溃（`EXCEPTION_ACCESS_VIOLATION`），串行重跑即可。

## 最小示例

单算子：

```powershell
python tools\run_mgkit.py run plexus --set count=90 --set shape=sphere --set max_distance=0.95 `
    --render examples\renders\my_plexus.png --frame 30 --json
```

组合（粒子星云 + Plexus + 环绕 + 手持抖动 + 景深）：

```json
{
  "fps": 30, "frames": [1, 150], "resolution": [1280, 720], "seed": 7,
  "steps": [
    {"op": "particle_field", "params": {"count": 900, "emitter": "sphere", "spread": 3.3, "size": 0.032, "colors": ["#27e0ff", "#ff58d8", "#ffb86b", "#8a7dff"], "emission": 2.2, "turbulence": 0.65, "seed": 5}},
    {"op": "plexus", "params": {"count": 78, "shape": "sphere", "size": 1.85, "max_distance": 0.8, "node_size": 0.034, "line_width": 0.009, "glow": 2.8, "seed": 7}},
    {"op": "camera_move", "params": {"move": "orbit_right", "origin": "default", "target": [0, 0, 0], "distance": 9.6, "height": 1.6, "azimuth": 28, "angle": 32, "duration": 3.2, "ease": "in_out", "lens": 52}},
    {"op": "camera_shake", "params": {"mode": "handheld", "strength": 0.035, "rotation": 0.28, "seed": 3}},
    {"op": "dof", "params": {"focus_distance": 9.6, "fstop": 2.2, "blades": 7}}
  ],
  "render": {"path": "examples/renders/my_showcase.png", "frames": [46]}
}
```

## 交付前自检

1. `python tests\run_recipes.py` 全绿（18 op / 15 recipe，约 30 秒）。
2. 看渲染图：不空白、不过曝、主体居中/构图清楚；动画至少看两帧。
3. 记住边界：文字/二维形状/角色绑定/2D 调色不在本库范围，交回 AE/Resolve。

需要「blender-modeling 建模 + mgkit 动效」的完整成品示例时，看 `examples/cases/`（5 个案例：发布会舞台、数据核心、旋转画廊、荣耀之夜、液态光廊；各含 `build_case.py` / `case.blend` / `case.json` / 3 张成图），说明与复现命令见 `examples/cases/README.md`。

详细参数表：`docs/primitives.md`、`docs/spatial.md`、`docs/networks.md`、`docs/lines.md`、`docs/particles.md`、`docs/camera.md`；开发契约：`AGENTS.md`；总览：`README.md`。