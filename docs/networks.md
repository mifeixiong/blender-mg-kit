# networks — 邻近连线网络 & 阵列连接器

`networks` 模块用 **Geometry Nodes** 实现两类 AE 常见的「连线/走线」效果，全部可无头运行、确定性（`seed`）、不逐帧烘焙：

| op | 对应 AE | 一句话 |
|----|---------|--------|
| `plexus` | Trapcode Plexus / Rowbyte Plexus / Connect Layers PRO | 在球/盒/平面/螺旋内散布节点，KDTree 求邻近边，霓虹管 + 发光节点 + 沿边流动的脉冲 |
| `connector` | Dojo Array Connector / circuitFX | `cols × rows` 节点阵列（可倾斜），PCB 风格直角/45° 折线或直线连接，脉冲沿路径生长 |

两个 op 的集合/命名空间独立（`Plexus` / `Connector`，对象 `Plexus_*` / `Connector_*`，材质同名前缀），
重跑同一 op 会先清空自己的集合并重建（幂等）；**已有相机不会被移动**，**已有 World 不会被覆盖**，
因此在 recipe 里可以和相机类 op（如 `camera_move`）或其他几何 op 组合。

---

## 与 AE 插件/脚本的对应

- **Trapcode Plexus / Rowbyte Plexus**：AE 里用图层/文字/路径/Mask 作为点，再按距离连线并加 Pulse。
  这里点由 `shape` + `count` + `size` + `seed` 程序化生成（`plexus`），`max_distance` / `max_links` 对应连线距离与密度，
  `line_width` / `node_size` / `color_a`·`color_b` 对应线宽、点大小与配色，`pulse_speed` / `pulse_length` / `pulse_strength` 对应 Pulse 的速度、长度和亮度；
  AE 的 Lines 渲染器 ≈ `Curve to Mesh` 倒角管，Pulses ≈ `Trim Curve` 截取的高亮段，Sphere 节点 ≈ `Instance on Points` 的 Icosphere。
- **Connect Layers PRO**：按图层距离连线并做生长/脉冲 → `plexus` 的 KDTree 邻接（`max_distance`、`max_links`）与沿边脉冲；
  差别是点集来自程序化分布，而不是外部图层位置。
- **Dojo Array Connector**：网格阵列节点 + 节点间连线 → `connector` 的 `cols`、`rows`、`spacing`、`tilt`、`yaw`、`show_nodes`、`node_size`、`links`、`reach`；
  `links` 控制连线数量，`reach` 控制连线跨度。
- **circuitFX**：PCB 风格走线动画 → `connector` 的 `style="circuit"`（直角 + 45° 折线、`fillet` 圆角）与 `pulse_color` 沿路径生长的发光脉冲；
  `style="direct"` 则对应普通的点对点连线。

---

## 实现原理（两个 op 共用）

1. **Python 侧只做一次**：生成节点坐标（拒绝采样保证最小间距）→ KDTree 求边（`plexus`）或生成走线折线（`connector`），写成一个「顶点 + 边」的 Mesh 对象。
2. **Geometry Nodes 修饰器**（保存的 `.blend` 里可直接打开调整）：
   - `Mesh to Curve` → （`connector`：`Fillet Curve` 圆角）→ `Curve to Mesh`（曲线圆截面倒角）生成细管；
   - `Mesh to Points` → `Instance on Points`（Icosphere）生成发光节点，节点尺寸通过 `Scale` 字段实例化，不 realize；
   - **脉冲**：复制同一条曲线 → `Trim Curve`（Factor 模式）截取一段 → 更粗的 `Curve to Mesh` + 高亮材质。
     `Scene Time.Seconds × pulse_speed × 方向(±1) + 每样条随机相位` 取小数（`FRACT`）作为 Start，End = Start + `pulse_length`。
     随机相位/方向来自 spline 域的 `Random Value` 字段，**不需要关键帧、不逐帧烘焙**，任意帧跳转/倒放都正确。
3. **材质**：纯 Emission（`ShaderNodeEmission`），`plexus` 用物体空间坐标沿轴做 `color_a → color_b` 渐变；
   发光由 `mgkit/render.py` 的合成器 Glare(Bloom) 产生（`--no-glare` 可关闭）。
4. **构图**：仅在 `scene.camera is None` 时，根据实际几何范围 + 焦距 + 俯仰/方位角计算一个刚好装下主体的相机（16:9 安全边距）。
   所以无论 `size` / `count` / `cols` / `rows` / `tilt` 怎么改，单独 run 都不会跑出画面。
5. **时间**：`Scene Time` 以秒为单位（`frame / fps`），`pulse_speed` 的单位是「每秒走过多少个样条长度」，与 fps 无关；默认场景 1–150 帧 @ 30fps。

---

## op `plexus`

在 `sphere`（球体壳+内部混合）、`box`（立方体）、`plane`（XZ 平面，正对默认相机）、`helix`（1.6 圈螺旋）中散布节点；
KDTree 半径 `max_distance` 内的邻居按距离排序，每个节点最多新增 `max_links` 条边（去重），孤立节点会补一条到最近邻的边。
默认画面：深色背景上的青蓝→品红渐变霓虹球状网络，节点为发光小球，每条边上有一段高亮脉冲在移动。

### 参数

| 参数 | 类型 | 默认 | 范围 | 说明 |
|------|------|------|------|------|
| `count` | int | 90 | 4–600 | 节点数量 |
| `shape` | enum | `sphere` | `sphere` `box` `plane` `helix` | 节点分布形状 |
| `size` | float | 2.2 | 0.3–20 | 球半径 / 盒半边长 / 平面半宽 / 螺旋半径（米） |
| `max_distance` | float | 0.95 | 0.05–10 | KDTree 邻接半径（米），越大边越多 |
| `max_links` | int | 3 | 1–8 | 每个节点最多新增的边数（控制密度、避免成团） |
| `node_size` | float | 0.05 | 0–1 | 节点小球半径（米） |
| `line_width` | float | 0.012 | 0.001–0.3 | 边管半径（米） |
| `color_a` | color | `#27e0ff` | hex | 渐变色 A（渐变轴负方向端） |
| `color_b` | color | `#ff3bd4` | hex | 渐变色 B（渐变轴正方向端） |
| `glow` | float | 4.0 | 0–40 | 发光总倍率（边 ≈ 0.20×，节点 ≈ 0.38×，脉冲 ≈ 1.2×） |
| `pulse_speed` | float | 0.35 | 0–10 | 脉冲速度（样条长度/秒；0 = 静止） |
| `pulse_length` | float | 0.22 | 0.02–1 | 脉冲长度占整条边的比例 |
| `pulse_width` | float | 2.2 | 0.5–8 | 脉冲管半径 = `line_width × pulse_width` |
| `pulse_strength` | float | 1.2 | 0–10 | 脉冲亮度 = `glow × pulse_strength` |
| `seed` | int | 0 | — | 局部种子（与全局 `--seed` 共同决定结果） |

返回值 summary：`objects` / `collection` / `shape` / `nodes` / `edges` / `pulses`。

### 示例

```powershell
# 默认霓虹球（单帧）
python tools\run_mgkit.py run plexus --render examples\renders\networks_plexus_demo.png --frame 30 --json

# 自定义：盒子分布 + 更密连线
python tools\run_mgkit.py run plexus --set shape=box --set count=100 --set max_distance=1.3 --set max_links=3 --set seed=2 \
    --render examples\renders\networks_plexus_box.png --frame 30 --json

# 平面网络，检查两帧脉冲运动
python tools\run_mgkit.py run plexus --set shape=plane --set count=80 --set max_distance=0.9 --set max_links=2 --set size=2.4 \
    --render examples\renders\networks_plexus_motion.png --render-frames 1,45 --json
```

（`tools\run_mgkit.py` 是隐藏窗口包装器，等价于 `blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- run plexus ...`。）

### 调参提示

- 密度公式近似：`边数 ≈ count × max_links`（上限），`max_distance` 决定能否连到足够邻居。球体默认 `count=90, max_distance=0.95` 约 140 条边；
  `box` 体积更大，建议 `max_distance ≥ 1.2`；`plane`/`helix` 更扁/更细，建议 `max_distance` 0.75–0.95。
- 节点太挤：调大 `count` 或调小 `size`，拒绝采样的最小间距会按 `count^(-1/3)` 自动缩放。
- 想让网络更「通透」：降低 `max_links` 到 2；想更「致密」：`max_links` 3–4 并把 `line_width` 调细到 0.008–0.010。
- 配色：`color_a`/`color_b` 沿物体空间对角轴 `(0.45, 0.15, 0.88)` 渐变，改颜色即时生效；单色可用同一个 hex。

---

## op `connector`

`cols × rows` 节点阵列（XY 平面、居中），按 `tilt`（绕 X 轴，顶边向后倾）和 `yaw`（绕 Z 轴）旋转后摆在原点。
每条连接在起点 `reach` 跳以内随机选终点，优先覆盖尚未连线的节点。

- `style='circuit'`：直角 + 45° 折线，随机选择 L 形、Z 形（横-竖-横 / 竖-横-竖）、45° 斜切（横-45°-横 / 竖-45°-竖）走线；
  拐角用 `Fillet Curve`（Poly 模式）倒圆，圆角半径 = `fillet`（受 `Limit Radius` 限制，不会吃穿短线段）。
- `style='direct'`：节点间直线。
- 底图走线用 `color` 常亮，脉冲用 `pulse_color` 沿每条路径（含拐角）流动；`style='circuit'` 时脉冲方向随机，`direct` 时恒为起点→终点。
- `show_nodes=false` 时不创建节点对象，只剩走线与脉冲（适合做背景纹理）。

### 参数

| 参数 | 类型 | 默认 | 范围 | 说明 |
|------|------|------|------|------|
| `cols` | int | 9 | 2–40 | 列数 |
| `rows` | int | 6 | 2–40 | 行数 |
| `spacing` | float | 0.95 | 0.1–10 | 网格间距（米） |
| `tilt` | float | 18 | -80–80 | 绕 X 轴倾斜角度（度，正值顶边向后倒） |
| `yaw` | float | 0 | -80–80 | 绕 Z 轴偏航角度（度） |
| `style` | enum | `circuit` | `circuit` `direct` | 走线方式 |
| `links` | int | 34 | 0–400 | 连接数量（唯一节点对，不足时自动取可用上限） |
| `reach` | int | 2 | 1–12 | 一条连接最多跨几个节点（切比雪夫距离） |
| `show_nodes` | bool | true | — | 是否绘制节点焊盘 |
| `node_size` | float | 0.085 | 0–1 | 节点小球半径（米） |
| `line_width` | float | 0.022 | 0.001–0.3 | 走线管半径（米） |
| `fillet` | float | 0.16 | 0–1 | circuit 走线拐角圆角半径（米） |
| `color` | color | `#35e6ff` | hex | 走线 / 节点颜色（节点为提亮版，走线沿 X 有轻微渐变） |
| `pulse_color` | color | `#ff58d8` | hex | 脉冲颜色 |
| `glow` | float | 1.45 | 0–40 | 走线发光强度（节点 ≈ 1.5×，脉冲 ≈ `pulse_strength`×） |
| `pulse_speed` | float | 0.5 | 0–10 | 脉冲速度（路径长度/秒；0 = 静止） |
| `pulse_length` | float | 0.2 | 0.02–1 | 脉冲长度占整条路径的比例 |
| `pulse_width` | float | 2.0 | 0.5–8 | 脉冲管半径 = `line_width × pulse_width` |
| `pulse_strength` | float | 3.4 | 0–10 | 脉冲亮度 = `glow × pulse_strength` |
| `seed` | int | 0 | — | 局部种子（决定连哪几对节点、走线形状、相位） |

返回值 summary：`objects` / `collection` / `style` / `nodes` / `links` / `segments`（折线段数）。

### 示例

```powershell
# 默认电路板（9×6，34 条走线，tilt 18°）
python tools\run_mgkit.py run connector --render examples\renders\networks_connector_circuit.png --frame 30 --json

# 直线风格 + 更斜的透视
python tools\run_mgkit.py run connector --set style=direct --set links=22 --set tilt=24 --set yaw=14 \
    --render examples\renders\networks_connector_direct.png --frame 30 --json

# 无节点背景纹理（12×5，隐藏焊盘，长脉冲）
python tools\run_mgkit.py run connector --set cols=12 --set rows=5 --set links=30 --set show_nodes=false \
    --set pulse_length=0.35 --render examples\renders\networks_connector_bg.png --frame 30 --json
```

### 调参提示

- `links` 越大、`reach` 越大越密；`links=34, reach=2` 时 54 个节点约 2/3 被连上，其余作为独立焊盘留白，更像 PCB。
- `tilt` 0 时阵列正对相机（平面构图）；`tilt` 18–30 有轻微俯视透视；`tilt > 45` 会明显压扁画面，需配合 `yaw` 或增大 `rows`。
- 走线可能互相交叉（与 circuitFX / PCB 走线一致），当前不做避障；如要更干净可减小 `reach` 或 `links`。
- `fillet=0` 得到硬直角；`fillet` 建议在 `0.1–0.25 × spacing` 之间，过大时 `Limit Radius` 会自动收缩到半段长。

---

## Recipes（组合示例）

| 文件 | 内容 | 输出 |
|------|------|------|
| `examples/recipes/networks_plexus_demo.json` | `plexus`（球体，105 节点，seed 7），渲染第 1/30/60 帧验证脉冲运动 | `examples/renders/networks_plexus_recipe_*.png` |
| `examples/recipes/networks_connector_board.json` | `connector`（10×6 电路板，seed 4）+ `camera_move`（`origin=current`，push_in 8%，3 秒缓入缓出），渲染第 1/60 帧 | `examples/renders/networks_connector_recipe_*.png` |

```powershell
python tools\run_mgkit.py recipe examples\recipes\networks_plexus_demo.json --json
python tools\run_mgkit.py recipe examples\recipes\networks_connector_board.json --json
```

`camera_move` 使用 `origin="current"` 从 `connector` 计算好的相机构图开始推镜，因此两个 op 可以无缝组合；
如果把 `plexus`/`connector` 放在其他相机 op 之后，它们也不会再改相机。

---

## 性能与限制

- **播放轻量**：没有关键帧动画数据，也没有逐帧几何缓存；时间完全由 Geometry Nodes 的 `Scene Time` 驱动，任意帧定位开销一致。
- **几何量**：边管 = 边数 × 环向 4 边 × 段数；脉冲再复制一遍（环向 5 边，带端盖）；节点是 Icosphere(2 级, 80 三角) 实例。
  默认 `plexus` 约 140 条边 ≈ 几千三角面 + 90 个实例，EEVEE 1280×720 单帧约 2–3 秒（含 Blender 启动）；
  `count=600, max_links=8` 极端情况可达约 4000 条边，建议改用 `max_links=2–3` 或降低 `count`。
- **兼容性**：需要 Blender 4.x/5.x 的 Geometry Nodes（`Trim Curve`、`Fillet Curve`、`Scene Time`、`Instance on Points`）；在 Blender 5.3.1 无头模式下验证。
- **限制**：
  - 节点位置由程序生成，不能直接引用外部层/物体坐标（不像 Plexus 的「从图层取点」）；需要特定布局请用 `seed` / `shape` / `size` / `spacing` 逼近，或保存 `.blend` 后手动编辑 `Plexus_Network` / `Connector_Nodes` 网格顶点。
  - 脉冲在 `Start + pulse_length > 1` 回绕时会被裁短（占空比在回绕瞬间略变小），不影响循环播放观感。
  - `connector` 走线不做碰撞/避障，可能交叉或重叠；同一节点对只连一次。
  - `plexus`/`connector` 两个 op 同场景叠放时都以原点为中心（没有 offset 参数），若需并排/错位构图，请通过相机 op 或保存 `.blend` 后平移集合。
  - 发光依赖合成器 Bloom（默认开启）；`--no-glare` 下只有纯自发光颜色，没有光晕。
  - 未做循环（loop）闭合：`pulse_speed` 是线性速度，若渲染成片并循环，请让总帧数 × `pulse_speed` 为整数，或接受相位跳变。

## 预览图

| 文件 | 说明 |
|------|------|
| `examples/renders/networks_plexus_sphere.png` | `plexus` 默认参数，第 30 帧 |
| `examples/renders/networks_plexus_box.png` | `shape=box, count=100, max_distance=1.3, seed=2` |
| `examples/renders/networks_plexus_plane.png` | `shape=plane, count=80, max_distance=0.9, max_links=2, size=2.4` |
| `examples/renders/networks_plexus_helix.png` | `shape=helix, count=80, max_distance=0.75` |
| `examples/renders/networks_plexus_motion_0001.png` / `_0045.png` | 默认参数第 1 / 45 帧，脉冲位置不同 |
| `examples/renders/networks_connector_circuit.png` | `connector` 默认参数，第 30 帧 |
| `examples/renders/networks_connector_direct.png` | `style=direct, links=22, tilt=24, yaw=14` |
| `examples/renders/networks_connector_bg.png` | `cols=12, rows=5, show_nodes=false, pulse_length=0.35`（无节点背景纹理示例） |
| `examples/renders/networks_connector_motion_0001.png` / `_0045.png` | 默认参数第 1 / 45 帧，脉冲沿路径移动/生长 |
| `examples/renders/networks_plexus_recipe_*.png` | recipe 1 的第 1 / 30 / 60 帧 |
| `examples/renders/networks_connector_recipe_*.png` | recipe 2 的第 1 / 60 帧（含推镜） |
