# blender-mg-kit

**Nemo-first、agent-first 的 Blender 动态图形工具集（DSH × Blender）。**

以 [Nemo for Blender](https://github.com/mysteropodes/nemo-for-blender)（Nemo Kit，Blender 的 AE 风格动效扩展）为**合成台**：
comp、图层、效果、文字动画、表达式、JSX、成片导出都交给 Nemo Kit；
blender-mg-kit 负责三件事：

1. **声明式编排**：一个 JSON plan 描述 comp + 图层 + 关键帧 + 效果 + 3D Set + 渲染/保存，一条命令执行。
2. **3D 摄影棚**：18 个确定性 3D 算子（Plexus、粒子、光轨、Carousel、运镜、景深…）生成 3D Set，
   通过 `decor PLACE` 直接嵌进 Nemo comp。
3. **DSH 深度适配**：原生走 [dsh-blender-plugin](https://github.com/sixtysevenlf/dsh-blender-plugin) 的
   `blender_run(kind="headless")` 作业队列与 `blender_py` 持久 GUI 内核，而不是每次调用都新起一个 Blender CLI 进程。

![Nemo Kit title card](examples/renders/nemo_title_card.png)

| Nemo 文字动画 + 效果 | 3D Set 嵌入 Nemo comp | AE 风格 JSX |
|---|---|---|
| ![kinetic](examples/renders/nemo_kinetic_type.png) | ![3d](examples/renders/nemo_three_d_launch.png) | ![jsx](examples/renders/nemo_jsx_annonce.png) |

> 实测环境：**Blender 5.3.1**（Windows）+ **Nemo Kit 0.8.9**（扩展 id `nemo_kit`）+
> **dsh-blender-plugin 3.1.0-alpha.2.1**。Nemo Kit 需要 Blender ≥ 5.2。

## 为什么这样分工

| 能力 | 以前（纯 mgkit） | 现在（Nemo-first） |
|---|---|---|
| 文字/字幕/逐字动画 | 不支持 | Nemo `TEXT` + `animate_text`（40+ 种） |
| 2D 形状、描边、填充、圆角、转场 | 不支持 | Nemo `RECT/ELLIPSE/SOLID/GRADIENT` + 151 个效果 |
| 关键帧缓动、表达式、JSX | 不支持 | Nemo `ease` / `expr_text` / `.jsx` |
| 视频/序列/音频导出 | 只有 PNG 单帧 | Nemo `export`（MP4/H265/PRORES/WEBM/PNG/EXR/SOUND） |
| 程序化 3D 场景、真三维排版、3D 相机 | 18 个 op | **保留**，作为 Nemo 的 3D Set 供给层 |
| 确定性编排、机器可读结果 | CLI + recipe | **保留并升级**：Nemo plan + `nemo state/catalog` + DSH 入口 |

```
┌──────────────────────────────────────────────────────────────────────┐
│ 入口层   DSH: blender_run(kind=headless) / blender_py   │   CLI   │
│          mgkit/adapters/dsh_job.py · dsh_live.py        │ cli.py  │
├──────────────────────────────────────────────────────────────────────┤
│ 编排层   mgkit.nemo — plan 执行器 · 状态读取 · 效果目录 · 渲染/JSX     │
├──────────────────────────────────────────────────────────────────────┤
│ 引擎层   Nemo Kit（comp/layer/fx/text/expr/jsx/export）  ← 合成台     │
│          3D Set 算子（18 ops: plexus/particles/lines/camera…）        │
├──────────────────────────────────────────────────────────────────────┤
│ 资产层   examples/nemo/*.json · examples/recipes/*.json · renders/   │
└──────────────────────────────────────────────────────────────────────┘
```

## 安装

### 1) 安装 Nemo Kit 到 Blender（必需）

要求 Blender **≥ 5.2**（实测 5.3.1）。用仓库脚本一键安装（隐藏控制台、无需点界面）：

```powershell
cd E:\code\blender-mg-kit
python tools\install_nemo.py                 # 下载官方 v0.8.9 release + Blender 扩展 CLI 安装启用
python tools\run_mgkit.py nemo check          # 应返回 nemo_available: true, version: "0.8.9"
```

等价手动步骤（也可用于升级）：

```powershell
blender --command extension install-file -r user_default -e nemo_kit-0.8.9-windows-x64-mac-linux.zip
```

- 扩展安装到 Blender 用户扩展仓库（`user_default`），模块 id `bl_ext.user_default.nemo_kit`。
- **无头模式不需要** `bpy.ops.nemo_kit.start()`（只在前台 GUI 可用，用于创建 Motion 工作区）。
- GUI 首次使用：偏好设置 → 插件 → Nemo Kit → **Create the Motion workspace**。
- 无头/DSH 作业默认 `--factory-startup` 会禁用用户扩展，`mgkit.nemo.ensure_nemo()` 与 `dsh_job.py` 会自动重新启用。

### 2) 本仓库与 Python

- 核心库只用 Blender 自带 Python（`bpy`/`bmesh`/`mathutils`），**零第三方 Python 包**。
- 外层包装器 / 测试 / 安装脚本只需要 Python 3 标准库（实测 3.14）。
- 用环境变量 `BLENDER_EXE` 指定 Blender 路径（默认 `D:\program\steam\steamapps\common\Blender\blender.exe`）。

```powershell
$env:BLENDER_EXE = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
```

### 3) 可选但推荐：dsh-blender-plugin（DSH 用户）

在 DeepSeek Harness 里按插件仓库 [README](https://github.com/sixtysevenlf/dsh-blender-plugin) 安装
（npm / Plugins 页安装 `dsh-blender-plugin`，并安装其 `dsh_blender_bridge.zip` 扩展）。
启用后获得 `blender_run` / `blender_py` / `blender_see` / `blender_op` 等工具。

安装本仓库给 DSH agent 的技能（让 agent 自动知道怎么调用）：

```powershell
python tools\install_skill.py               # 复制到 %USERPROFILE%\.dsh\skills\blender-mg-kit
```

### 4) Windows 隐藏控制台（建议）

- `tools/run_mgkit.py`、`tools/install_nemo.py` 已对 Blender 子进程使用 `CREATE_NO_WINDOW`，不弹窗。
- 自己在 PowerShell 里起 Blender 用 `Start-Process -WindowStyle Hidden -Wait`，或 `pythonw.exe`；
  在 Python 里用 `subprocess.run(..., creationflags=subprocess.CREATE_NO_WINDOW)`。
- DSH 的 `blender_run` 作业由插件无窗口启动；GUI 通道是用户自己开的 Blender。

## 快速开始

### 方式 A：DSH agent（推荐，走插件通道）

**无头作业**（`blender_run(kind="headless")`，默认 `--factory-startup`，全新 Blender 进程）：

```text
blender_run(action="submit", kind="headless",
  script_file="E:/code/blender-mg-kit/mgkit/adapters/dsh_job.py",
  args="plan E:/code/blender-mg-kit/examples/nemo/title_card.json",
  outdir="E:/code/out/title",
  out_json="E:/code/out/title/result.json",
  timeout_ms=300000)
# 然后 wait → collect；result.parsed 是完整 JSON，outdir 顶层文件进 artifacts
```

> `args` 里的 Windows 路径请用**正斜杠**（反斜杠会被插件当转义吃掉）。
> 入口同时输出 `MGKIT_RESULT` 与最后一行 `HEADLESS`，后者被插件解析为 `result.parsed`。

**GUI 持久内核**（`blender_py`，不重置场景，改一步看一步）：

```python
import sys; sys.path.insert(0, r"E:/code/blender-mg-kit")
from mgkit.adapters import dsh_live
dsh_live.status()
dsh_live.plan(r"E:/code/blender-mg-kit/examples/nemo/title_card.json")  # 默认保留当前场景
dsh_live.state("TitleCard")
dsh_live.run("camera_move", {"move": "orbit_right", "duration": 3.0})
```

更多：`docs/dsh.md`（通道矩阵、协议、`DSH_ARGS`/`DSH_OUTDIR`、与 `blender_op`/`blender-modeling` 的协作）。

### 方式 B：本地 CLI（人 / CI）

Windows 下用隐藏窗口包装器（不弹控制台、回显输出）：

```powershell
cd E:\code\blender-mg-kit

python tools\run_mgkit.py nemo check
python tools\run_mgkit.py nemo apply examples\nemo\title_card.json --json
python tools\run_mgkit.py nemo state --project examples\nemo\out\title_card.blend --no-keys
python tools\run_mgkit.py nemo catalog effects glow
python tools\run_mgkit.py nemo render out\still.png --project examples\nemo\out\title_card.blend --comp TitleCard --frame 12
python tools\run_mgkit.py nemo render out\film.mp4 --project examples\nemo\out\title_card.blend --comp TitleCard --kind MP4 --size 50
python tools\run_mgkit.py nemo jsx examples\nemo\annonce.jsx --save out\annonce.blend

# 旧 3D Set 算子 / recipe 仍然可用
python tools\run_mgkit.py catalog
python tools\run_mgkit.py describe plexus
python tools\run_mgkit.py run plexus --set count=90 --render out\plexus.png --frame 30 --json
python tools\run_mgkit.py recipe examples\recipes\showcase_plexus_nebula.json --json
```

等价的原始调用：`blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- <同样的参数>`。
注意 CLI 每次调用都会新起一个 Blender 进程（约 2–4 秒启动开销）；在 DSH 里优先用方式 A。

## 声明式 Nemo Plan

一个 JSON 文件 = comp + 图层 + 效果 + 关键帧 + 3D Set + 渲染/保存。相对路径按仓库根解析。
完整字段与坑见 [docs/nemo.md](docs/nemo.md)。最小示例：

```json
{
  "comp": {"name": "TitleCard", "preset": "16_9", "rate": "25", "seconds": 3, "color": "#05070f"},
  "layers": [
    {"kind": "RECT", "name": "BG", "color": "#0a1024", "x": 960, "y": 540, "sx": 480, "sy": 270},
    {"kind": "TEXT", "name": "Title", "text": "HELLO", "color": "#f8fafc",
     "x": 960, "y": 420, "size": 150,
     "keys": [{"frame": 0, "y": 520, "opacity": 0}, {"frame": 20, "y": 420, "opacity": 100}],
     "ease": "BOTH",
     "fx": [{"kind": "glow", "params": {"rayon": 30, "force": 80, "couleur": "#38bdf8"}}],
     "animate_text": {"style": "UP", "by": "1", "out": "IN"}}
  ],
  "render": {"path": "out/title.png", "frames": [34]},
  "save": "out/title.blend"
}
```

| 顶层字段 | 说明 |
|---|---|
| `comp` | `{"name","preset","rate","seconds","color","mode"}`；预设 `16_9 / 9_16 / 1_1 / 4_5 / 4K / CUSTOM`；**帧从 0 开始** |
| `layers` | 图层数组：`kind`（SOLID/TEXT/RECT/ELLIPSE/NULL/GRADIENT/ADJUST）、`name`、`color`、`x/y`、`sx/sy`、`r`、`opacity`、TEXT 的 `text/size/align/tracking/line_height`、`fx`、`keys`、`ease`、`animate_text`、`expressions`、`blend`、`flip` |
| `scene3d` | `{name, options:{seed,fps,frames,resolution}, ops:[{op,params}], place, colors, depth}`：跑 18 个 3D 算子并用 `decor PLACE` 嵌入 comp |
| `jsx` | 一个/多个 `.jsx` 路径（AE 风格脚本，无头下禁止弹窗/提问） |
| `render` | `{path, frames|frame, percent}` 出 PNG；或 `{path, kind:"MP4|PRORES|WEBM|H265|PNG|SOUND", size, image, span, moteur}` 出成片/序列 |
| `save` / `open` / `reset` / `seed` / `state` | 保存路径 / 先打开已有工程 / 是否清空场景（默认 true）/ 3D 种子 / 返回状态 |

## 示例（`examples/nemo/`）

| plan | 演示内容 | 成图 |
|---|---|---|
| `title_card.json` | comp + SOLID/RECT/ELLIPSE + 文字逐字 UP 动画 + 关键帧缓动 + glow 效果 | `examples/renders/nemo_title_card.png` |
| `kinetic_type.json` | 多段文字动画（POP/FADE）+ 表达式 wiggle + 发光装饰 + 淡入 | `examples/renders/nemo_kinetic_type.png` |
| `three_d_launch.json` | `scene3d`：particle_field + plexus + camera_move + camera_shake + dof → `decor PLACE` → 文字图层 | `examples/renders/nemo_three_d_launch.png` |
| `jsx_annonce.json` + `annonce.jsx` | 用 AE 风格 JSX 创建 comp/文字/关键帧/表达式 | `examples/renders/nemo_jsx_annonce.png` |

每个 plan 都带 `save`（`examples/nemo/out/*.blend`）与 `render`；`python tests/run_nemo_plans.py` 会逐个重跑并校验产物。

## AE 插件效果复刻库（2D + 3D MG）

参考本机 AE 插件（Trapcode Suite / Plexus / Fast Bokeh / Twitch / Halftone / m'sHalftone / LongShadow / Sapphire / Magic Bullet / CompositeBrush），
在 Nemo-first 框架里复刻了 16 组效果：**10 组 2D 平面效果**（纯 Nemo 效果栈）+ **6 个 3D 新算子**（补 Nemo 没有的 Trapcode 3D 能力）。
完整对照表、参数与限制见 [docs/plugin-effects.md](docs/plugin-effects.md)；`nemo presets [word]` 可列出全部预设。

| 2D 预设（`examples/nemo/fx2d_*.json`） | 复刻的插件效果 | 成图 |
|---|---|---|
| `fx2d_halftone` | Halftone / m'sHalftone：Print Dots（`trame`）、Dithered Pixels（`tramage`）、Comic Ink（`croise`） | [png](examples/renders/nemo_fx2d_halftone.png) |
| `fx2d_longshadow` | LongShadow：`shadow` 长阴影、`extrude` 立体挤出 | [png](examples/renders/nemo_fx2d_longshadow.png) |
| `fx2d_neon_light` | Sapphire Glow/Rays/LensFlare/Lightning + Trapcode Shine/Starglow：`stroke/glow/flare/bolt/rays` | [png](examples/renders/nemo_fx2d_neon_light.png) |
| `fx2d_glitch_vhs` | Glitch / VHS / CRT / 色散：`crt/glitch/vhs/aberration/grain` | [png](examples/renders/nemo_fx2d_glitch_vhs.png) |
| `fx2d_kaleido_distort` | Sapphire 扭曲族：`kaleido/turb/wave/ripple` | [png](examples/renders/nemo_fx2d_kaleido_distort.png) |
| `fx2d_color_looks` | Magic Bullet 调色 look：Teal/Orange、Bleach Bypass、Warm Film、Noir Contrast | [png](examples/renders/nemo_fx2d_color_looks.png) |
| `fx2d_transitions` | 转场中段：`wipe/iris/blocks/stores/brule/radial` | [png](examples/renders/nemo_fx2d_transitions.png) |
| `fx2d_ascii_crt` | ASCII 字符画 / CRT 老电视 / Pixelate（`ascii/crt/mosaic`） | [png](examples/renders/nemo_fx2d_ascii_crt.png) |
| `fx2d_keying` | CompositeBrush 抠像合成：`key/sansnoir/luma` | [png](examples/renders/nemo_fx2d_keying.png) |
| `fx2d_bg_motion` | 2D 生成式背景：`reseau/ondes/particles/stars` | [png](examples/renders/nemo_fx2d_bg_motion.png) |

| 3D 预设（`examples/nemo/mg3d_*.json`） | 复刻的 Trapcode 插件 | 成图 |
|---|---|---|
| `mg3d_form_field` | **Form** → `form_field`：3D 粒子雕塑（torus/sphere/grid/helix/text）+ 湍流/morph/渐变 | [png](examples/renders/nemo_mg3d_form_field.png) |
| `mg3d_mir_surface` | **Mir** → `mir_surface`：噪波位移霓虹网格地形（wire / solid） | [png](examples/renders/nemo_mg3d_mir_surface.png) |
| `mg3d_tao_ribbon` | **Tao + 3DStroke** → `tao_ribbon`：3D 路径逐段 reveal 的发光丝带/管 | [png](examples/renders/nemo_mg3d_tao_ribbon.png) |
| `mg3d_echospace` | **Echospace** → `echospace`：沿弧线/螺线排列的渐隐回声副本 | [png](examples/renders/nemo_mg3d_echospace.png) |
| `mg3d_lux_beams` | **Lux** → `lux_beams`：多束体积光锥（暖冷混色、摆动旋转） | [png](examples/renders/nemo_mg3d_lux_beams.png) |
| `mg3d_horizon_grid` | **Horizon / Sky** → `horizon_grid`：复古透视网格 + 条纹落日 + 渐变天空 | [png](examples/renders/nemo_mg3d_horizon_grid.png) |

| Halftone | Neon / Light | Mir Surface | Horizon Grid |
|---|---|---|---|
| ![halftone](examples/renders/nemo_fx2d_halftone.png) | ![neon](examples/renders/nemo_fx2d_neon_light.png) | ![mir](examples/renders/nemo_mg3d_mir_surface.png) | ![horizon](examples/renders/nemo_mg3d_horizon_grid.png) |

## Nemo 能力速查（通过 `mgkit.nemo`）

| 能力 | 用法 |
|---|---|
| 新建 comp | `comp_new`（`comp` 字段 / `nemo.new_comp`） |
| 添加图层 | `add_layer(kind, color)` + `ak_x/ak_y/ak_sx/ak_sy/ak_r/ak_opacity`；TEXT 用 `data.body`、`data.size`（1.0=100px） |
| 关键帧 | `frame_set(f)` → 改属性 → `keyframe_insert`；plan 里写 `keys` 自动完成 |
| 缓动 | `bpy.ops.nemo_kit.ease(mode="BOTH|IN|OUT")`；plan 里 `ease` |
| 效果 | `fx_add(kind)` + `o["fx1_rayon"]=...` + `update_tag()`；参数键用 `nemo catalog effects <word>` 查 |
| 文字动画 | `animate_text(style, by, out)`；40+ 种 style |
| 表达式 | `expr_text(path, text)`，如 `wiggle(2, 10)` |
| 混合/翻转 | `set_mode(mode)` / `layer_flip(axe)` |
| JSX | `nemo jsx <file.jsx>` / plan 的 `jsx`；返回 `error/journal/unsupported` |
| 状态读取 | `nemo state [--project x.blend] [--comp NAME]` → comps/layers/effects/keys |
| 目录 | `nemo catalog effects [word]`（0.8.9 共 151 个）/ `nemo catalog commands [word]`（530 个） |
| 静帧 | `nemo render out.png --project x.blend --comp NAME --frame N [--percent 50]` |
| 成片/序列/声音 | `nemo render out.mp4 --kind MP4|PRORES|WEBM|H265|PNG|SOUND [--size 50]` |
| 3D 场景嵌入 | `bpy.ops.nemo_kit.decor(do="PLACE", scene="MGSet")`；plan 的 `scene3d.place` |

API 与 plan 全字段：[docs/nemo.md](docs/nemo.md)。

## 3D Set 算子（24 ops / 7 组）

前 6 组（18 ops）是原有算子；`plugin3d` 组（6 ops）是新增的 Trapcode 3D 复刻算子。
它们只负责在独立 3D 场景里生成可复现的 3D 元素、灯光、相机与 GN 动画；
既可以通过 `scene3d.ops` 嵌进 Nemo comp，也可以单独 `run`/`recipe` 出 3D 画面或 `.blend`。

| 组 | op | 对应 AE 脚本 / 插件 | 做什么 |
|---|---|---|---|
| primitives | `primitive` | 创建 3D 盒子/球/圆柱/墙/骨牌/金字塔 | 倒角金属/半光泽基础体 + 三点布光舞台（6 种 kind） |
| primitives | `array` | 3D 对象高级阵列绑定、3D 空间摆放、Layers2Grid | line / grid / circle / helix / sphere / shell 六种三维阵列 + 尺寸/旋转/颜色变化 |
| primitives | `domino` | 创建 3D 骨牌 | 骨牌链错峰倒下（关键帧，无穿插） |
| spatial | `carousel` | Carousel Creator | 环形图片卡片旋转展示（真实图片或渐变占位卡片） |
| spatial | `image_wall` | ImagesWall / 图片墙 | rows×cols 图片/卡片墙 + 无缝正弦波浪 |
| spatial | `multiplane` | pt_Multiplane | 多层图片在不同深度 + 推近/环绕/平移，真视差 |
| spatial | `projection` | Projection 3D | 把图片/程序纹理从固定投影机位投到 3D 几何（UV 逐顶点烘焙） |
| networks | `plexus` | Plexus、Connect Layers PRO | 邻近连线网络：KDTree 连边、霓虹圆管、实例节点、沿边脉冲 |
| networks | `connector` | Dojo Array Connector、circuitFX | 节点阵列 + 电路折线/直线连接 + 沿路径生长的脉冲 |
| lines | `super_lines` | Super Lines、Trails | 4D 噪波驱动的流动霓虹线条，渐变 + 粗细变化 |
| lines | `line_growth` | foxReveal 路径生长 | spiral / arc / wave / circle / zigzag 路径错峰生长（Trim Curve） |
| lines | `light_trails` | Speed Lines、拖尾 | 白热头 + 渐细尾的彗星光轨，可循环 |
| particles | `particle_field` | Trapcode Particular | GN 粒子云：发射体形状 + 风 + 湍流 + 重力，发光或受光实例 |
| particles | `wind_sway` | Wind、AutoSway | 挂杆下成片卡片随风摆动（位置相位 + 噪波） |
| particles | `liquid_flow` | Super Liquids | 光泽/自发光液体流带（4D 噪波起伏 + 变半径） |
| camera | `camera_shake` | Twitch / Wiggle | 在相机 location/rotation F-Curve 上叠加 Noise 修改器；handheld / twitch / impact |
| camera | `camera_move` | EasyCam 运镜助手 | 9 种预设运镜 + 8 种缓动，逐关键帧 look-at |
| camera | `dof` | Fast Bokeh / Camera Lens Blur | 对焦物体/距离、f-stop、光圈叶片 |
| plugin3d | `form_field` | Trapcode Form | 3D 粒子雕塑：torus/sphere/grid/helix/text，湍流 + morph + 渐变 |
| plugin3d | `mir_surface` | Trapcode Mir | 噪波/波/涟漪位移的霓虹网格地形（wire 或 solid） |
| plugin3d | `tao_ribbon` | Trapcode Tao / 3D Stroke | 沿 3D 路径（helix/spiral/wave/circle）reveal 的发光丝带/管 |
| plugin3d | `echospace` | Trapcode Echospace | 沿 line/arc/spiral 排列的重复副本（旋转/缩放/渐隐） |
| plugin3d | `lux_beams` | Trapcode Lux | 多束体积光锥（additive/blended），摆动 + 整架旋转 |
| plugin3d | `horizon_grid` | Trapcode Horizon / Sky | 复古透视网格地面 + 渐变天空 + 条纹落日 + 相机浮动 |

每个 op 的完整参数表、CLI 示例与限制见 [docs/](docs/)：
[primitives](docs/primitives.md) · [spatial](docs/spatial.md) · [networks](docs/networks.md) ·
[lines](docs/lines.md) · [particles](docs/particles.md) · [camera](docs/camera.md)。

![3D Set hero — particle nebula + plexus + orbit + shake + DOF](examples/renders/showcase_plexus_nebula.png)

旧 `examples/recipes/`（15 个 recipe）与 `examples/cases/`（5 个 blender-modeling 建模 + mgkit 动效案例）**全部保留**，
测试仍通过；它们展示的是 3D Set 层单独使用、以及与 `dsh_blender_runtime`（geo/sweep/material/audit）协作的方式。

## CLI 参考

```text
mgkit {version}

Nemo Kit 命令：
  nemo check                         探测 Blender / Nemo Kit 版本与可用性
  nemo state [--project x.blend] [--comp NAME] [--no-keys]   读取 comp/图层/效果/关键帧
  nemo catalog [effects|commands] [word]                     效果/命令目录（含参数键与范围）
  nemo presets [word]                                        列出示例/插件效果预设（examples/nemo/presets.json）
  nemo apply <plan.json> [--save x.blend] [--render out.png] [--frame N] [--percent 50] [--state]
  nemo render <out> [--project x.blend] [--comp NAME] [--frame N] [--percent N]
              [--kind PNG|MP4|H265|PRORES|WEBM|SOUND] [--size 50] [--image PNG8] [--span COMP]
  nemo jsx <file.jsx> [--project x.blend] [--save out.blend]

3D Set 算子（也可加 `kit` 前缀）：
  catalog | describe <op> | run <op> [--params JSON] [--set k=v ...] | recipe <file.json>

通用：--save PATH --render PATH --frame N --render-frames 1,30,60 --engine eevee|cycles|workbench
      --samples N --resolution WxH --fps N --frames A-B --seed N --no-glare --view-transform
      --transparent --report PATH --json --keep-scene
```

- 结果协议：成功 `MGKIT_RESULT {json}`；失败 `MGKIT_ERROR {json}` + 退出码 1（`MGKIT_DEBUG=1` 带 traceback）。
- DSH 入口额外输出 `HEADLESS {json}`（最后一行），并默认把结果写到 `DSH_OUTDIR/result.json`。

## DSH 集成（详见 [docs/dsh.md](docs/dsh.md)）

- **headless 入口**：`mgkit/adapters/dsh_job.py`。读 `DSH_ARGS`（避开 `outdir` 抢占 argv）、`DSH_OUTDIR`；
  输出 `MGKIT_RESULT` + `HEADLESS`；文件不含 `from __future__ import annotations`（会被插件内联导致 SyntaxError）。
- **GUI 入口**：`mgkit/adapters/dsh_live.py`。在 `blender_py` 持久内核里调用，**不 reset 场景**；
  `status/plan/state/catalog/run/recipe/render_set`。
- **渲染**：Nemo comp 的成片/序列走 `nemo render`（`bpy.ops.nemo_kit.export`）；纯 3D `.blend` 可直接用
  `blender_run(kind="render")`。
- **技能**：`skills/blender-mg-kit/SKILL.md`（`python tools/install_skill.py` 安装到 `~/.dsh/skills/`）。
- **与插件自带能力协作**：3D 建模/材质/audit/交付门用 `blender_op` + `blender-modeling` 技能（`dsh_blender_runtime`）；
  动效合成/导出用 Nemo + mgkit；两者共享同一个 Blender 场景与 `.blend`。
- **Windows**：`args` 用正斜杠；子进程隐藏控制台（`CREATE_NO_WINDOW` / `Start-Process -WindowStyle Hidden` / `pythonw`）。

## 仓库结构

```
mgkit/
  nemo.py           Nemo Kit 桥 + 声明式 plan 执行器（新增，核心）
  cli.py            nemo check/state/catalog/apply/render/jsx + 旧 catalog/describe/run/recipe
  core.py           3D 算子注册表、参数校验、Runtime
  render.py         3D Set 的 EEVEE/Cycles 静帧渲染 + 合成器 Bloom
  ops/              24 个 3D 算子（primitives/spatial/networks/lines/particles/camera + plugin3d）
    plugin3d.py     新增 6 个 Trapcode 3D 复刻：form_field/mir_surface/tao_ribbon/echospace/lux_beams/horizon_grid
  adapters/
    protocol.py     MGKIT_RESULT / HEADLESS 输出协议
    dsh_job.py      blender_run(kind="headless") 入口（DSH_ARGS / DSH_OUTDIR / HEADLESS）
    dsh_live.py     blender_py 持久 GUI 内核助手（不 reset 场景）
tools/
  run_mgkit.py      Windows 隐藏窗口 CLI 包装器
  install_nemo.py   下载并安装 Nemo Kit 到 Blender（扩展 CLI）
  install_skill.py  安装 blender-mg-kit 技能到 ~/.dsh/skills/
skills/blender-mg-kit/SKILL.md   DSH 技能（Nemo-first）
docs/
  nemo.md           Nemo plan 字段 / API / 效果 / 坑（新增）
  dsh.md            DSH 通道、协议与协作（新增）
  plugin-effects.md AE 插件效果复刻对照表（2D + 3D，新增）
  primitives.md … camera.md   3D 算子参数手册
examples/nemo/     20 个 Nemo plan（4 基础 + 10 个 fx2d_* + 6 个 mg3d_*）+ annonce.jsx + presets.json + out/*.blend
examples/recipes/  15 个 3D recipe（保留）
examples/renders/  3D 预览 + nemo_*.png / nemo_fx2d_*.png / nemo_mg3d_*.png 成图
examples/cases/    5 个 blender-modeling + mgkit 案例（保留）
tests/
  run_nemo_plans.py Nemo plan + DSH 适配器回归（新增）
  run_recipes.py    3D catalog + 15 recipe 回归
  check_cases.py    5 个建模案例清单校验
```

## 测试

```powershell
python tests\run_nemo_plans.py              # nemo check + 全部 20 个 plan + DSH headless 适配器
python tests\run_nemo_plans.py --only title # 只跑文件名含 title 的 plan
python tests\run_recipes.py                 # 3D catalog + 15 个 recipe
python tests\run_recipes.py --only plexus
python tests\check_cases.py                 # 5 个建模案例（audit=pass + md5 + 1280×720）
```

当前状态：`run_nemo_plans.py` **20/20 PASS**（约 5 分钟：2D 效果预设渲染较重，单张 5–55s）；`run_recipes.py` **15/15 PASS**（约 27s）；`check_cases.py` 5/5 通过。

## 边界与已知限制

- **Nemo 效果适用性**：`mosaic/vhs/aberration/cartoon/rays/vignette` 只能放 ADJUST 层（整幅）；`key` 只能放 SOLID/GRADIENT；
  `trame` 对 TEXT 不生效；`particles` 会溢出源图层。详见 `docs/plugin-effects.md` §7。
- **Nemo Kit 版本**：以 **0.8.9** 为准。0.9.0 新增的 `fx_dosage`、`feu`、`modele3d`、`neon/verre/pellicule…`、
  `montage/film` 等在本仓库未验证；用前先升级并用 `nemo catalog` 确认。
- **新增 3D 算子的近似边界**：`lux_beams` 用多层加色锥壳近似体积光（非真实体积散射）；`form_field` 的 morph 是两种形体插值；
  `mir_surface` 用 Noise+Wave+Ripple（非分形）；`echospace` 的副本是独立对象（count>24 变慢）；`horizon_grid` 天空为屏幕空间渐变。
  详见 `docs/plugin-effects.md` 与 `nemo catalog`/`describe <op>`。
- **音频驱动**：Trapcode Sound Keys 类音频分析未复刻；可用 Nemo 声音层与 `spectrum`（2D 声谱）替代。
- **3D 遮挡**：`decor` 嵌入的 3D 物体在 Blender 静帧渲染里可能遮住 2D 图层（`ak_profondeur` 对遮挡的影响不稳定）；
  标题类画面让文字避开 3D 密集区，或把 3D Set 单独渲成 plate 再作为 footage 合成。
- **Nemo 2D 引擎**：0.8.9 的成片导出默认走 2D 引擎（快）；实测对带 3D 粒子场景的 50% 尺寸 PNG 序列导出出现花屏，
  此类场景先用 Blender 静帧/`moteur:"BLENDER"` 验证。
- **google_font** 需要 Blender 在线访问权限；离线时失败并保留原字体。
- **JSX** 无头下不能弹窗/提问/写文件；成功与否看 `error` 而不是 `{"FINISHED"}`。
- **并发**：多个 Blender 进程同时跑 EEVEE 偶发 GPU 崩溃，串行重跑即可。
- **CLI 启动开销**：每次 `tools/run_mgkit.py` 都会新起 Blender（约 2–4s）；DSH 里请用 `dsh_job.py`/`dsh_live.py`。
- **只验证了 Blender 5.3.1**（Windows）；Nemo Kit 0.8.9 官方支持 Blender ≥5.2 的 Windows x64 / macOS arm64 / Linux x64。
- **不是 AE 导出器**：没有 `.aep` 读写；与 AE 协作走 PNG/EXR 序列或 JSX 脚本。

## License 与致谢

- 本仓库代码：**MIT** © 2026 mifeixiong。
- [Nemo for Blender / Nemo Kit](https://github.com/mysteropodes/nemo-for-blender)：独立项目，**GPL-3.0-or-later**；
  本仓库不复制其源码，只通过 `bpy.ops.nemo_kit.*`、`ak_*` 属性与公开扩展模块调用。
- [dsh-blender-plugin](https://github.com/sixtysevenlf/dsh-blender-plugin)：DSH × Blender 插件；本仓库通过其作业/会话通道调用。
- 感谢 Nemo Kit 作者 mysteropodes 与 dsh-blender-plugin 作者 sixtysevenlf。
