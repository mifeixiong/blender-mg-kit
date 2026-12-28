# primitives — 3D 基础体 / 高级阵列 / 骨牌连锁

本模块对应一批 AE 脚本能力：创建 3D 盒子、球、圆柱、墙、骨牌、金字塔，3D 空间摆放，
3D 对象高级阵列绑定，Layers2Grid，以及骨牌连锁倒下。全部在无头 Blender 中用 `bmesh` 生成，
不依赖选择/激活对象/视口上下文；每次运行都确定性（`seed` 固定随机序列）。

三个算子：

| op | 作用 | 集合 |
| --- | --- | --- |
| `primitive` | 单件或一排 3D 基础体（box / sphere / cylinder / wall / pyramid / domino），带倒角、PBR 材质和影棚布光 | `Primitives_Hero` |
| `array` | 把基础体按 line / grid / circle / helix / sphere / shell 做真三维阵列，可带大小/旋转/颜色变化与调色板 | `Primitives_Array` |
| `domino` | 骨牌阵列 + 错峰连锁倒下关键帧动画（绕底边前缘旋转，最后叠压收尾） | `Primitives_Domino` |

公共约定：

- 地面 `Primitives_Ground`（集合 `Primitives_Stage`）、三点面光 `Primitives_Key / Primitives_Fill / Primitives_Rim`（集合 `Primitives_Lights`）由第一个调用的 primitives 算子创建；同一场景里重复调用会复用地面、并在已有灯光时不再加灯。
- **相机只在场景还没有相机时才设置**（按生成物的包围盒自动取景，50 mm，3/4 俯视）。在 recipe 中把 `array` 放在前面即可决定整组镜头，后续 `primitive` 用 `location` 摆进画面。
- 材质名带参数指纹（`Primitives_Body_<颜色>_m.._r.._e.._c..`），不同参数不会互相覆盖；骨牌点数材质为 `Primitives_PipMat`。
- 构图尺度：默认场景约 2–12 m，相机 50 mm；默认 `1280x720` 下构图正常。

## 形状与尺寸

`size` 是每个形状的特征尺寸（米）：

| kind | 几何 |
| --- | --- |
| `box` | 立方体，边长 = `size` |
| `sphere` | UV 球（48×24 段，平滑着色），直径 = `size` |
| `cylinder` | 圆柱（72 段 + 倒角），直径 = `size`，高 = `size` |
| `pyramid` | 四棱锥，底边 = `1.25*size`，高 = `1.1*size` |
| `wall` | 墙板，宽(X) = `4*size`，厚(Y) = `0.32*size`，高(Z) = `1.4*size` |
| `domino` | 骨牌，宽(X) = `0.5*size`，厚(Y) = `0.22*size`，高(Z) = `size`；两面有随机点数与中分线（子对象 `_Pips`，跟随父级） |

`bevel` 是倒角宽度占 `size` 的比例（内部会按最薄边自动限幅；球体不加倒角）。

## op `primitive`

创建单件或沿 X 轴排成一排的基础体。

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `kind` | enum | `box` | `box` / `sphere` / `cylinder` / `wall` / `pyramid` / `domino` |
| `size` | float | `1.0` | 特征尺寸（米），0.05–50 |
| `color` | color | `#ff6b4a` | 基础色（hex） |
| `metallic` | float | `0.7` | 金属度 0–1 |
| `roughness` | float | `0.22` | 粗糙度 0–1 |
| `emission` | float | `0.0` | 自发光强度，0 = 关闭；2–6 配合合成器 Bloom 出光晕 |
| `bevel` | float | `0.07` | 倒角宽度 / size，0 = 硬边 |
| `count` | int | `1` | 复制数量（1–24），沿 X 轴等距排列并整体居中 |
| `spacing` | float | `0.0` | 中心距（米）；0 = 自动 `1.45*size` |
| `rotation` | vector | `[0,0,0]` | 每件的 XYZ 欧拉旋转（度） |
| `location` | vector | `[0,0,0]` | 组的世界偏移（地面接触点） |
| `palette` | list | `[]` | 颜色列表（hex），按序循环覆盖 `color` |
| `seed` | int | `0` | 本地随机种子（骨牌点数等） |

```powershell
# 单件主视觉（倒角金属方块）
python tools/run_mgkit.py run primitive --params '{"kind":"box","size":1.2,"color":"#ff6b4a","metallic":0.7,"roughness":0.22,"bevel":0.07}' `
    --render examples/renders/primitives_hero.png --frame 30 --resolution 1280x720 --json

# 一排圆柱 + 调色板 + 旋转
python tools/run_mgkit.py run primitive --set kind=cylinder --set count=5 --set size=0.9 `
    --set palette='["#ff6b4a","#ffc24a","#57e0b0","#4fd8ff","#7c6bff"]' --set rotation='[0,0,15]' `
    --render examples/renders/primitives_row.png --frame 30 --json
```

## op `array`

把基础体按 pattern 摆放成阵列。`line` / `grid` / `circle` 落在地面；`helix` 从地面起沿 Z 上升；`sphere` / `shell` 悬浮在地面上方。

| pattern | 布局 | 用到的参数 |
| --- | --- | --- |
| `line` | 沿 X 轴直线 | `count`, `spacing` |
| `grid` | XY 平面网格（rows 沿 Y，cols 沿 X） | `rows`, `cols`, `spacing`（忽略 `count`） |
| `circle` | XY 平面圆环，物件绕 Z 指向圆心方向 | `count`, `radius` |
| `helix` | 沿 Z 上升的螺旋，第一件贴地 | `count`, `radius`, `spacing`（每步上升）, `turns` |
| `sphere` | 斐波那契球面均匀分布（空心球壳） | `count`, `radius` |
| `shell` | `rows` 层同心球壳（半径从 `radius` 递减到 `0.58*radius`），每层按数量均分 | `count`, `rows`, `radius` |

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `kind` | enum | `box` | 同 `primitive` 的 6 种形状 |
| `pattern` | enum | `grid` | `line` / `grid` / `circle` / `helix` / `sphere` / `shell` |
| `count` | int | `24` | 物件数（1–400）；grid 用 rows×cols |
| `rows` | int | `4` | grid 的行数（Y）或 shell 的层数 |
| `cols` | int | `6` | grid 的列数（X） |
| `spacing` | float | `1.7` | line/grid 的中心距；helix 的每步上升 |
| `radius` | float | `3.0` | circle / helix / sphere / shell 半径 |
| `turns` | float | `2.0` | helix 圈数 |
| `size` | float | `0.8` | 单个基础体尺寸 |
| `color` | color | `#5aa9ff` | 基础色（未给 palette 时） |
| `palette` | list | `[]` | 颜色列表，按 `i % len` 循环分配 |
| `metallic` | float | `0.7` | 金属度 |
| `roughness` | float | `0.22` | 粗糙度 |
| `emission` | float | `0.0` | 自发光强度（0 = 关闭） |
| `variation` | float | `0.25` | 随机变化强度 0–1：尺寸 ±35%、XY 旋转抖动 ±0.5 rad、Z 旋转抖动 ±0.6 rad、色相/饱和度/明度抖动 |
| `bevel` | float | `0.07` | 倒角比例 |
| `rotation` | vector | `[0,0,0]` | 基础 XYZ 欧拉旋转（度），每件叠加 pattern 朝向与随机抖动 |
| `location` | vector | `[0,0,0]` | 阵列的世界偏移 |
| `seed` | int | `0` | 本地随机种子（变化量、骨牌点数） |

```powershell
# 默认 grid：4×6 彩色方块
python tools/run_mgkit.py run array --params '{"kind":"box","pattern":"grid","rows":4,"cols":6,"spacing":1.7,"size":0.8,"palette":["#ff6b4a","#ffc24a","#4fd8ff"],"variation":0.3}' `
    --render examples/renders/primitives_array.png --frame 30 --resolution 1280x720 --json

# 螺旋球阵
python tools/run_mgkit.py run array --set kind=sphere --set pattern=helix --set count=36 --set radius=2.2 --set spacing=0.32 --set turns=2.5 --set size=0.42 `
    --render examples/renders/primitives_helix.png --frame 30 --json
```

相机方向按 pattern 自动选择：grid 俯角更大（`(0.30,-1,0.60)`），sphere/shell 更平视，其余 `(0.56,-1,0.48)`；边距 1.14。

## op `domino`

骨牌链沿 X 轴从 `-X` 到 `+X` 排列，逐块向前（+X）倒下。每块骨牌的原点在底边前缘（`x` 为牌宽前端、`z=0`），因此旋转轴在底部。

动画为两段（纯关键帧，不用物理）：

1. **倒下**：第 `i` 块在 `start + i*delay` 秒开始，用 `duration` 秒从 0 加速倒到与下一块背面的接触角（`lean_angle = asin((spacing - 0.25*size)/size)`，不超过 `fall_angle`），不会穿过下一块；最后一块直接倒到 `fall_angle`。
2. **叠压收尾**：下一块倒走后，前一块继续落向它已倒下的顶面，形成真实的“叠瓦”终态（`settle_angle` 约为 `acos(0.5*size/spacing)` 附近）。

关键帧采样自加速曲线（`t^2.2` 与 `t^1.7`），每块约 12 个关键帧，兼容 Blender 5.x 的 slotted action（不依赖已移除的 `Action.fcurves`）。

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `count` | int | `18` | 骨牌数（2–60） |
| `spacing` | float | `0.0` | 中心距（米）；0 = 自动 `0.76*size`；下限 `0.52*size` |
| `size` | float | `0.8` | 牌高（米），宽 0.5×、厚 0.22× |
| `color` | color | `#f3eee4` | 牌身颜色（象牙白） |
| `metallic` | float | `0.15` | 牌身金属度 |
| `roughness` | float | `0.30` | 牌身粗糙度 |
| `delay` | float | `0.08` | 相邻两块开始倒下的时间差（秒） |
| `fall_angle` | float | `82.0` | 最后一块的倒下角度（度） |
| `duration` | float | `0.42` | 单块从开始到接触下一块的时间（秒） |
| `start` | float | `0.0` | 第 1 帧之后再等待多少秒才开始 |
| `location` | vector | `[0,0,0]` | 链条世界偏移 |
| `seed` | int | `0` | 点数随机种子 |

返回摘要含 `spacing`、`lean_angle`、`settle_angle`、`duration_frames`、`last_frame`；若动画超出当前 `frame_end` 会自动延长场景帧范围（只增不减）。

```powershell
# 18 块骨牌，第 40 帧正好在波浪中段；第 75 帧是叠压终态
python tools/run_mgkit.py run domino --params '{"count":18,"size":0.8,"delay":0.08,"fall_angle":82.0,"duration":0.42}' `
    --render examples/renders/primitives_domino.png --frame 40 --resolution 1280x720 --json

# 看多帧
python tools/run_mgkit.py run domino --render examples/renders/primitives_domino.png --render-frames 1,20,40,56,75 --json
```

## Recipe 示例

- `examples/recipes/primitives_showcase.json`：`array`（circle 球环，决定镜头）+ 5 次 `primitive`（box / cylinder / pyramid / domino / wall，用 `location` 摆进环内）→ `examples/renders/primitives_showcase.png`。
- `examples/recipes/primitives_domino.json`：`domino` 默认参数，渲染第 40 帧 → `examples/renders/primitives_domino_recipe.png`。

```powershell
python tools/run_mgkit.py recipe examples/recipes/primitives_showcase.json --json
python tools/run_mgkit.py recipe examples/recipes/primitives_domino.json --json
```

## 与 AE 脚本的对应关系

| 原 AE 脚本 / 能力 | mgkit 对应 |
| --- | --- |
| 创建 3D 盒子 / 球 / 圆柱 / 墙 / 骨牌 / 金字塔 | `primitive` 的 `kind`（`box` / `sphere` / `cylinder` / `wall` / `domino` / `pyramid`） |
| 3D 空间摆放 | `location`、`rotation`、`size`（`primitive` 与 `array` 都有）；多件时 `count` + `spacing` |
| 3D 对象高级阵列绑定 | `array` 的 `pattern`（line/grid/circle/helix/sphere/shell）+ `variation` + `seed` |
| Layers2Grid | `array` + `pattern=grid` + `rows`/`cols`/`spacing`（按序循环 `palette` 上色） |
| 骨牌连锁倒下 | `domino`（`delay` / `duration` / `fall_angle` / `start`） |
| 插件里的金属/塑料材质预设 | `metallic` / `roughness` / `emission` / `bevel` / `color`（Principled BSDF + Coat） |

## 限制与提示

- **不是物理模拟**：骨牌只按几何接触角计算倾角，倒下速度是人工缓动（`t^2.2`）；没有碰撞形变、弹跳或音效。`fall_angle` 过大或 `spacing` 过小时，接触角会被夹到不穿插的安全范围。
- 相机只在无相机时设置；在 recipe 里若先跑了别的镜头算子，primitives 的自动取景不会生效，请用 `location` 把物件摆进已有镜头，或把 `array` 放第一个。
- 场景已有任意灯光时不会再建灯（与 `rt.studio_lights()` 的约定一致）；如需自己的布光请先加灯。
- `array` 的 `count` 上限 400；每个物件独立材质（颜色/变化不同时），物件很多时材质数量也会增加。`grid` 忽略 `count`，总数 = `rows*cols`。
- `emission` 在 AgX + Bloom 下强度 4 以上会明显泛白，建议 1.5–3 取得饱和光晕，或配合 `--view-transform Standard`。
- `rotation` 为度数的 XYZ 欧拉角；`circle` / `helix` 的物件会额外绕 Z 朝向径向，`variation` 再叠加随机抖动。
- 使用 `--no-glare` 可关闭合成器 Bloom（高光更干净）；`--transparent` 可输出带 alpha 的 PNG 供 AE 合成（地面仍会保留）。
- 每次运行都从空场景开始（除非 `--keep-scene`）；在同一场景内重复调用是安全的（集合/材质/地面复用，重名对象自动加后缀）。
