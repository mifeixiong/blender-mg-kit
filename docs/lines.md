# lines — 流动线条 / 路径生长 / 光轨（Geometry Nodes + 曲线）

`mgkit/ops/lines.py` 提供 3 个算子，对应 AE 生态里的 **Super Lines**（霓虹流线）、**foxReveal / Trim Paths 路径生长**、**Speed Lines / Trails（彗星光轨）** 以及 **Super Liquids 的流线感**。
所有几何都由 **Geometry Nodes + 曲线** 生成，动画全部由 **Scene Time** 节点驱动（不逐帧烘焙、不写关键帧），改动任意参数后重新 `run` 即可。

| op | 一句话 | 动画驱动 | 默认帧 30 画面 |
|---|---|---|---|
| `super_lines` | 多条霓虹流线：4D 噪波弯曲 + 渐变配色 + 粗细变化 + 发光 | 4D Noise 的 W = Scene Time × speed（持续流动，可循环） | 深底青/品红/蓝紫流线 |
| `line_growth` | 多路径错峰生长：spiral / arc / wave / circle / zigzag | Trim Curve 的 End = clamp((Scene Time − Delay) / Duration) | 部分生长、头部白热的螺旋 |
| `light_trails` | 彗星/光轨：头亮尾透明、沿路径渐细的发光拖尾 | Trim Curve 的 Start/End 窗口 = fract(Scene Time × speed / 路径长 + Phase) | 多条带白色热头的青色光轨 |

## 通用约定

- 集合：`SuperLines`、`LineGrowth`、`LightTrails`；对象名前缀同名（`SuperLines_00`、`LineGrowth_spiral_00`、`LightTrails_00`）；材质名以 `Lines_` 开头。
- 仅当场景没有相机时，才创建正面 50 mm 相机（位于 `(0, -11, 0)` 看向原点，视野约 7.9 m × 4.5 m），不会移动已有相机；所有构图都落在 x∈[-3.9, 3.9]、z∈[-2.1, 2.1]。
- 世界背景设为 `#04050c`、强度 0.35（深色底）。
- 发光由材质 Emission + `render.py` 的合成器 Bloom（Glare）共同产生，默认 `glow` 值针对默认 `AgX` 视图变换调好；想要更艳的霓虹色，可加 `--view-transform Standard`（见示例）。
- 同一 recipe 里可以多次调用同一个 op（节点组、材质按参数复用，对象名自动续号），也可以和 `primitives` / `particles` 等其他模块的 op 混用。

---

## super_lines

沿 X 方向延展的流线：每条线先由 40 个控制点构成一条轻微起伏的 POLY 曲线，Geometry Nodes 中 `Resample Curve`（默认 110 点）→ `Set Position`（4D Noise Texture 位移，W 随时间前进）→ `Curve to Mesh`（圆形截面，`Scale` 字段给出两端收细 + 噪波粗细变化）。材质沿 `grad` 属性在 **color2 → color1 → color2** 之间按 HSV 路径循环变色（避免 RGB 中间色发灰），并用 `fade` 属性在两端淡出。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `count` | int | 26 | 线条数量（1–120），按 z 方向分层抖动分布 |
| `length` | float | 6.6 | 基础线长（米），每条线在 55%–105% 之间随机 |
| `thickness` | float | 0.03 | 基础管半径（米），每条线再乘 0.75–1.35 |
| `color1` | color | `#00e5ff` | 主色（线中部） |
| `color2` | color | `#ff1f8f` | 辅色（两端 / 循环色） |
| `speed` | float | 1.0 | 4D 噪波流动速度（0 = 静止，10 = 很快） |
| `turbulence` | float | 0.42 | 噪波位移幅度（米），越大弯曲越剧烈 |
| `noise_scale` | float | 0.36 | 噪波空间频率，越小波长越长（越舒展） |
| `glow` | float | 3.6 | 自发光强度（Bloom 阈值 1.0，AgX 下 3–5 较均衡；Standard 下 1.5–3 更艳） |
| `seed` | int | 0 | 布局 / 相位种子 |

```powershell
# 默认霓虹流线（AgX）
python tools/run_mgkit.py run super_lines --render examples/renders/lines_super_lines.png --frame 30 --json
# 更艳的 Standard 版本
python tools/run_mgkit.py run super_lines --view-transform Standard --render examples/renders/lines_super_lines_standard.png --frame 30
# 自定义：少量、更粗、更弯的品红-橙流线
python tools/run_mgkit.py run super_lines --set count=14 --set thickness=0.05 --set turbulence=0.7 --set color1=#ffd166 --set color2=#ff2d55 --render out.png --frame 30
```

**调参提示**：`turbulence` 0.25–0.55 是“流动丝带”区间，>0.8 会开始互相缠绕；`noise_scale` 0.25–0.45 适合当前 8 m 宽构图；线条太糊时降低 `glow` 或 `thickness`；想更密可把 `count` 提到 40–60 并同步降低 `thickness`。

---

## line_growth

路径生长动画。每条路径是一条独立的 POLY 曲线对象，Geometry Nodes：`Resample Curve`（按路径长度 80–480 点）→ `Trim Curve`（Factor 模式，Start=0，End 由 Scene Time 计算）→ 轻微 4D 噪波抖动 → `Curve to Mesh`。裁剪后的曲线重新计算 `Spline Parameter`，作为 `grad` 属性驱动材质：主体色在末端 26% 逐渐变成白热头部，强度同步提升，形成“发光笔尖”。多条路径按 `stagger` 错峰开始，颜色在 `color1 → color2` 之间按 HSV 渐变分配。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `shape` | enum | `spiral` | `spiral` / `arc` / `wave` / `circle` / `zigzag` |
| `count` | int | 6 | 路径数量（1–40） |
| `thickness` | float | 0.038 | 管半径（米） |
| `color1` | color | `#6ff2ff` | 第一条路径颜色 |
| `color2` | color | `#ff5ec4` | 最后一条路径颜色（中间路径按 HSV 插值） |
| `duration` | float | 2.4 | 单条路径从 0 长到 100% 所需秒数（每条再乘 0.85–1.1 的随机系数） |
| `stagger` | float | 0.22 | 相邻路径开始时间的间隔（秒） |
| `loop` | bool | false | false：长满后保持；true：循环重新生长 |
| `turbulence` | float | 0.04 | 生长中的轻微抖动幅度（米） |
| `glow` | float | 5.0 | 自发光强度 |
| `seed` | int | 0 | 布局种子 |

**时间**：全部长完约 `(count−1)×stagger + duration×1.1` 秒（默认 ≈ 3.7 s）。第 1 帧几乎为空，**第 30 帧**能看到清晰的错峰部分生长，第 90 帧基本长满。

```powershell
python tools/run_mgkit.py run line_growth --render examples/renders/lines_line_growth.png --frame 30 --json
python tools/run_mgkit.py run line_growth --set shape=wave --set count=6 --set duration=2.0 --set stagger=0.18 --render out.png --frame 30
python tools/run_mgkit.py run line_growth --set shape=circle --set loop=true --set count=5 --render out_loop.png --frame 45
python tools/run_mgkit.py run line_growth --set shape=zigzag --set color1=#ffd166 --set color2=#ff5a36 --render out_zig.png --frame 45
```

**各形状布局**：`spiral` 沿画面宽度交替上下两行放置、向外交替倾斜；`arc` 是从底边升起的拱形弧线；`wave` 是上下堆叠、从左到右生长的正弦波行；`circle` 是以画面中心为圆心的同心圆，起始角各不相同；`zigzag` 是上下堆叠的锯齿行。

---

## light_trails

彗星 / 光轨。每条彗星沿一条约 24 m 长、轻微起伏的路径飞行，路径两端各伸出画面约 8 m。Geometry Nodes：`Resample Curve` → `Trim Curve` 取一个长度 = `length` 的移动窗口（Start = fract(t·speed/路径长 + Phase)，End = min(Start + length/路径长, 1)）→ 4D 噪波扰动（尾部更强，形成拖尾的“絮状”感）→ `Curve to Mesh`，半径 = `thickness × Factor^taper`。材质沿 `grad`（0=尾，1=头）：尾部透明 → 主体色 → 头部 `head_color` 白热，同时驱动 alpha 与发光强度。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `count` | int | 16 | 彗星数量（1–80） |
| `length` | float | 5.0 | 拖尾长度（米，尾到头） |
| `thickness` | float | 0.05 | 头部管半径（米），每条再乘 0.72–1.28 |
| `color` | color | `#66e6ff` | 拖尾主体色 |
| `head_color` | color | `#ffffff` | 头部热核颜色 |
| `speed` | float | 8.5 | 头部飞行速度（米/秒） |
| `taper` | float | 2.8 | 半径衰减指数（越大尾部越细越尖） |
| `turbulence` | float | 0.22 | 絮状噪波位移幅度（米），尾部更强 |
| `bend` | float | 1.1 | 飞行路径的上下起伏曲率（0 = 近乎直线） |
| `glow` | float | 5.2 | 自发光强度 |
| `seed` | int | 0 | 相位 / 车道 / 曲率种子 |

**循环**：窗口从路径起点滑到终点后从起点重新出现，而路径两端都在画面之外，所以**循环时不会在画面内跳变**。周期 ≈ `24 / speed` 秒（默认 ≈ 2.8 s），5 秒内至少完整循环一次，不会飞出画面。

```powershell
python tools/run_mgkit.py run light_trails --render examples/renders/lines_light_trails.png --frame 30 --json
python tools/run_mgkit.py run light_trails --set count=24 --set color=#ffb347 --set head_color=#fff3d6 --set speed=11 --set length=6 --render out_gold.png --frame 30
python tools/run_mgkit.py run light_trails --set count=8 --set thickness=0.08 --set taper=1.8 --set length=3.2 --set bend=2.0 --render out_fat.png --frame 30
```

---

## Recipes

- `examples/recipes/lines_flow_showcase.json` → `examples/renders/lines_flow_recipe.png`：`super_lines`（青-品红 22 条）+ `light_trails`（暖金色 9 条）叠加，冷暖分层。
- `examples/recipes/lines_growth_showcase.json` → `examples/renders/lines_growth_recipe.png`：`line_growth`（spiral × 6）+ `light_trails`（暖金 7 条，第 45 帧渲染）。

```powershell
python tools/run_mgkit.py recipe examples/recipes/lines_flow_showcase.json --json
python tools/run_mgkit.py recipe examples/recipes/lines_growth_showcase.json --json
# 多帧确认运动
python tools/run_mgkit.py run light_trails --render 'examples/renders/lines_light_trails_{frame}.png' --render-frames 1,30,60
```

## 与 AE 的对应关系

| AE 插件 / 脚本 | 本模块对应 | 说明 |
|---|---|---|
| Super Lines（流动霓虹线） | `super_lines` | 4D 噪波位移 ≈ Noise 湍流置换；`grad` 颜色循环 ≈ 沿路径 Color Ramp；`fade` ≈ 两端不透明度渐变；`thickness` 变化 ≈ 宽度渐变 |
| foxReveal / Trim Paths 路径生长 | `line_growth` | Trim Curve End ≈ Trim Paths 的 End 属性；`stagger` ≈ 多图层错峰延迟；白热头部 ≈ 末端发光渐变 |
| Speed Lines / Trails（拖尾） | `light_trails` | Trim 窗口 + 半径 taper + alpha/强度渐变 ≈ 拖尾 / 彗星效果；`bend` ≈ 路径弯曲；`turbulence` ≈ 拖尾扰动 |
| Super Liquids 的流线感 | `super_lines`（低 `turbulence` + 高 `count`） | 多条细长流线叠加可获得液体流动质感 |

## 已知限制

- Blender 5.3 的 `Curve to Mesh` 不读取曲线的 radius 属性，因此粗细（含 taper）全部通过 `Scale` 字段输入实现；没有使用曲线对象的原生 bevel（在 5.3 中带 bevel 的曲线会在 GN 之前被转为网格）。
- `line_growth` 的 `spiral` / `arc` / `circle` 在 `count=1` 时会居中放大，`wave` / `zigzag` 在 `count=1` 时位于画面中线。
- 管线为 EEVEE 调优（透明混合 + Emission）；切到 Cycles 也能渲染，但透明线条的排序 / 噪点表现可能不同。
- 透明材质在 EEVEE 下为 BLENDED，大量线条相互重叠时没有逐像素排序，默认深底 + Bloom 下不可见；极端参数（如 `count` 120、`thickness` 0.3）可能出现过曝，请配合降低 `glow`。
- `super_lines` 的 4D 噪波持续前进，不做首尾无缝的周期匹配（长时间连续播放不会跳变，只是形状持续演化）。
