# particles — 粒子 / 风摆 / 液体流带（Geometry Nodes）

对应 AE 插件：**Trapcode Particular**（`particle_field`）、**Trapcode Wind + AutoSway**（`wind_sway`）、**Super Liquids / Trapcode Tao**（`liquid_flow`）。

三个算子全部由 Geometry Nodes 驱动，动画只依赖 `Scene Time` 节点（不烘焙关键帧、不依赖帧缓存），种子确定，可无头运行，可单独 `run` 也可在 `recipe` 中组合。

集合 / 对象命名：集合 `Particles`；对象 `Particles_Field`、`Particles_WindSway`（+ 挂杆 `Particles_WindSway_Rod`）、`Particles_LiquidFlow`；材质前缀 `Particles_*`。

---

## 1. `particle_field` — Particular 风格粒子场

在 `Points` 节点上生成 `count` 个点，按 `emitter` 形状分布，再在 GN 里用 Scene Time 做位移：绕 Z 轴环绕（`swirl` × `speed`）+ 周期风漂移（`wind`）+ 周期重力下沉（`gravity`）+ 4D 噪波湍流（`turbulence`）。位移全部有界（环绕 / 周期振荡），默认 150 帧内不会飘出画面。实例几何体在实例化后 Realize，使每个粒子的调色板索引属性 `mg_t` 可被材质里的 ColorRamp 读取（颜色按发射体半径由内到外渐变，带随机抖动）。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `count` | int | 1600 | 粒子数量（1–20000） |
| `emitter` | enum | `sphere` | 发射体形状：`sphere` / `box` / `ring`（XY 平面圆环）/ `plane`（XY 圆盘） |
| `spread` | float | 3.0 | 发射体半径 / 半边长（米） |
| `size` | float | 0.05 | 粒子基础半径（米），每颗粒子再乘 0.35–2.05 的随机分布（平方偏小） |
| `wind` | vector(3) | `[0.6, 0.0, 0.25]` | 风向量：方向 + 周期漂移幅度（米） |
| `turbulence` | float | 0.9 | 4D 噪波位移幅度（米） |
| `speed` | float | 1.0 | 全局运动速率倍率 |
| `gravity` | float | 0.4 | 重力下沉幅度（米，余弦周期下沉，保证有界） |
| `shape` | enum | `sphere` | 实例几何体：`sphere` / `cube` / `streak`（沿轨道切向拉长的光条）/ `shard`（低面数碎片） |
| `colors` | list | `["#ffd27a","#ff6b4a","#a45bff","#3fd0ff"]` | 调色板（hex 列表），按粒子空间位置+随机挑选 |
| `emission` | float | 2.2 | 自发光强度；`0` = 受光粒子（自动加 3 点面光 + studio lights，适合 cube/shard） |
| `swirl` | float | 1.0 | 环绕速率倍率（0 = 不环绕） |
| `seed` | int | 0 | 本地种子 |

示例：

```powershell
# 默认发光星云（1280x720）
python tools\run_mgkit.py run particle_field --render examples\renders\particles_field.png --frame 30 --json

# 环形发射 + 光条涡旋
python tools\run_mgkit.py run particle_field --set emitter=ring --set shape=streak --set spread=2.8 `
    --set count=1300 --set emission=3 --set 'colors=["#ff7a3d","#ffd27a","#ff3d81","#8a5cff"]' `
    --render examples\renders\particles_streak.png --frame 40 --json

# 受光方块（emission=0）
python tools\run_mgkit.py run particle_field --set emitter=box --set shape=cube --set emission=0 `
    --set count=500 --set size=0.12 --render examples\renders\particles_cubes.png --frame 30 --json
```

AE 对应：Particular 的 Emitter（Sphere/Box/Ring/Plane）+ Physics（Wind/Gravity/Turbulence）+ Particle（Size/Color）+ Instance Shape（Sphere/Cube/Streak）。

限制与提示：
- 运动是有界的环绕 + 周期振荡，不是单向飞出的发射器；想要“喷泉”效果请把 `emitter` 设为 `plane`/`ring` 并加大 `wind` 与 `turbulence`。
- `streak` 始终沿环绕切向对齐，最适合 `sphere` / `ring` 发射体；`cube` / `shard` 会随机翻滚。
- 发光强度建议 1.5–3（AgX + Bloom 下 >4 容易过曝发白）；需要更亮可提高 `emission` 并降低 `count`/`size`。
- 实例已 Realize，`count` 很大时（>8000）面数会明显增加，可接受但渲染变慢。

---

## 2. `wind_sway` — 风摆卡片墙（Wind / AutoSway）

用 `Mesh Grid` 生成 `cols × rows` 个挂点（XZ 平面，顶部有一根细挂杆），每个挂点实例化一张带轻微弧度的薄卡片，卡片原点在顶边中点，绕顶边做三个轴的摆动：前后翻飞（X 轴 flap）、左右摆（Y 轴 lean）、绕竖轴扭转（Z 轴 twist）。角度 = 位置行波相位（`x*1.25 + z*0.85`）+ 每张卡随机相位/振幅 + Scene Time 驱动的双频正弦，形成从左到右传播的节奏波。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `cols` | int | 16 | 每行卡片数 |
| `rows` | int | 8 | 行数 |
| `card_width` | float | 0.40 | 卡片宽度（米） |
| `card_height` | float | 0.58 | 卡片高度（米） |
| `amplitude` | float | 38.0 | 摆动幅度（角度，0–180） |
| `frequency` | float | 0.5 | 摆动频率（Hz，基于 Scene Time 秒） |
| `colors` | list | `["#ff5a5f","#ffb347","#ffe66d","#5ad1e6","#7b6cf6"]` | 调色板（hex 列表），每张卡随机取色 |
| `seed` | int | 0 | 本地种子（同时影响相位偏移） |
| `gap` | float | 0.18 | 卡片间距（占卡片尺寸的比例） |
| `emission` | float | 0.5 | 卡片自发光强度（0 = 纯受光纸片） |

示例：

```powershell
python tools\run_mgkit.py run wind_sway --render examples\renders\particles_wind_sway.png --frame 30 --json

# 更大摆幅 + 冷色调
python tools\run_mgkit.py run wind_sway --set cols=12 --set rows=6 --set amplitude=55 --set frequency=0.8 `
    --set 'colors=["#00e5ff","#3d7bff","#8a5cff","#ff3d9a","#ffd27a"]' `
    --render examples\renders\particles_sway_cool.png --frame 40 --json
```

AE 对应：Wind（风力/方向）+ AutoSway（基于位置相位的摆动）+ 卡片阵列；可理解为“一排排旗子被风吹动”。

限制与提示：
- 卡片是刚性实例（每张整体旋转），弧度是构建时固定的浅弓形，不是逐顶点布料解算；
- 增大 `frequency` 只改变速度（基于秒），预览时建议在 30–60 帧看相位变化；
- 墙的尺寸 = `cols/rows × card_* × (1+gap)`，相机仅在场景没有相机时按默认尺寸设置，参数改大很多时请配合 camera 算子的 `set_camera` 或缩小尺寸。

---

## 3. `liquid_flow` — 液体流带（Super Liquids / Tao）

用 `Curve Line` + `Resample Curve` 生成一条 97 点的直线，`Duplicate Elements` 复制成 `count` 条（按 `spread` 垂直等距排开），每条在点域按 `u`（沿长度 0–1）做位移：端部钉住的正弦行波（相位含 Scene Time 与每条带的 `sid`，波沿长度方向流动）+ 4D 噪波起伏（Y 方向自由、Z 方向受间距限制避免互相穿插）。`Curve to Mesh`（圆截面 14 边、封口）后，再在网格域把每个截面环按各自中心线缩放为脉动半径（端部收细、中段粗、沿长度有脉动）。注意 Blender 5.3 的 Curve to Mesh 不再读取曲线 radius 属性，所以半径缩放是在成网格后做的。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `count` | int | 5 | 流带数量（1–14） |
| `length` | float | 6.5 | 流带长度（米，沿 X 居中） |
| `thickness` | float | 0.09 | 流带基础半径（米） |
| `color` | color | `#3fd8ff` | 液体颜色（hex） |
| `speed` | float | 0.8 | 流动速率倍率（波沿长度移动的速度） |
| `turbulence` | float | 0.6 | 起伏幅度（米） |
| `material` | enum | `glossy` | `glossy`（低粗糙 + coat + 微弱自发光，受光高光）或 `emissive`（强自发光霓虹，强度 6） |
| `seed` | int | 0 | 本地种子（相位偏移 + 噪波偏移） |
| `spread` | float | 2.8 | 流带堆叠的垂直总跨度（米） |

示例：

```powershell
python tools\run_mgkit.py run liquid_flow --render examples\renders\particles_liquid_flow.png --frame 30 --json

# 霓虹自发光粉紫流带
python tools\run_mgkit.py run liquid_flow --set material=emissive --set color=#ff3d9a `
    --set count=4 --set thickness=0.08 --set turbulence=0.7 --set speed=1.0 `
    --render examples\renders\particles_liquid_emissive.png --frame 30 --json
```

AE 对应：Super Liquids / Trapcode Tao 的曲线流带（Spline + Noise 起伏 + Taper 半径 + 高光/自发光材质）。

限制与提示：
- 流带两端固定在一条直线上（端部有收细），不是自由飞溅的液滴；需要“流淌”感可提高 `speed` 并加 `turbulence`。
- `glossy` 依赖面光高光，配方里请保留/添加 studio lights（算子会在场景无灯时自动添加）；`emissive` 会自动切到暗世界、不加灯。
- 竖向波动被限制在 `min(turbulence, spacing*0.4)`，因此 `count` 多、`spread` 小时流带不会互相穿插；横向（Y）波动不受限，能形成前后层次。
- 半径在成网格后逐环缩放，修改 `thickness` 不需要重建曲线。

---

## 组合 recipe

- `examples/recipes/particles_galaxy.json`：`particle_field` 发光星云（1800 粒子，帧 30）。
- `examples/recipes/particles_nebula_liquid.json`：`particle_field`（星云背景）+ `liquid_flow`（前景青色光泽流带）叠加，验证跨算子组合（相机由先执行的 `particle_field` 设置，`liquid_flow` 只补灯与材质）。

```powershell
python tools\run_mgkit.py recipe examples\recipes\particles_galaxy.json --json
python tools\run_mgkit.py recipe examples\recipes\particles_nebula_liquid.json --json
# 多帧检查运动（输出 _0001/_0076 后缀）
python tools\run_mgkit.py recipe examples\recipes\particles_nebula_liquid.json --render-frames 1,76 --json
```

组合注意：三个算子都把几何建在原点附近；同场景叠加多个 `particles` 算子时，后执行的不会移动已有相机，因此请把**最广景别**的算子放在 recipe 第一步（例如 `particle_field` 的默认相机 ±4m 能容纳 `liquid_flow` 的流带）。`wind_sway` 的卡片墙宽约 7.5m，与其他算子直接叠加会占据画面中央，建议单独使用或配合相机算子调整。

## 验收记录（本机 Blender 5.3.1 / EEVEE / 1280×720）

- 单独 run：`particle_field`、`wind_sway`、`liquid_flow` 均 exit 0，渲染约 2–4 秒/张。
- 运动：三个算子分别渲染帧 1 / 76 / 150，粒子云旋转重排、卡片角度变化、流带波形移动，且 150 帧时全部仍在画面内。
- 变体：`particle_field`（ring+streak 发光、box+cube 受光）、`wind_sway`（amplitude=55/frequency=0.8 冷色）、`liquid_flow`（emissive 粉色）均通过目视检查。
- 幂等：同一 recipe 中连续两次调用同名算子（不同参数）不报错，对象/节点组被替换而非叠加。
- 预览图：`examples/renders/particles_galaxy.png`、`particles_nebula_liquid.png`、`particles_field.png`、`particles_wind_sway.png`、`particles_liquid_flow.png`。
