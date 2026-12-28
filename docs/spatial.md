# spatial 模块 — 环形图片轮播 / 图片墙 / 多层视差 / 投影映射

`mgkit/ops/spatial.py` 提供 4 个空间类动态图形算子，对应 AE 脚本/插件的常见需求：

| op | AE 对应 | 一句话 |
| --- | --- | --- |
| `carousel` | Carousel Creator / pt_Carousel | 环形图片卡片旋转展示（可循环） |
| `image_wall` | ImagesWall（图片墙） | rows×cols 图片/渐变卡片墙 + Z 向正弦错峰 wave 动画 |
| `multiplane` | pt_Multiplane | N 层不同深度的图层 + 相机推近/环绕，产生真实视差 |
| `projection` | Projection 3D | 固定投影机把图片/程序纹理投到 3D 几何体上，相机移动仍有真实透视视差 |

所有算子：headless 可运行、确定性（`seed`）、独立成场景、可在 recipe 中组合。

## 通用约定

- **集合与命名**：`Carousel`、`ImageWall`、`Multiplane`、`Projection` 四个集合；对象名以集合名作前缀
  （`Carousel_Card_00`、`ImageWall_Card_05`、`Multiplane_Layer_02`、`Projection_Surface_03` 等）。
- **图片路径**：`images` / `image_dir` / `image` 支持绝对路径；相对路径以**仓库根**为基准。
  图片按 sRGB 载入，等比裁切（centre cover）铺满卡片，不拉伸。找不到的图片会跳过并回退到渐变占位卡片
  （`projection` 回退到程序纹理），不会报错。
- **占位卡片**：无图（或图不够时）用程序化着色器生成：多段渐变 + 柔光高光 + 图案叠加（rings / stripes / grid /
  sunburst / checker / gradient 轮换）+ 细边框 + 序号文字（`labels=true`，可用 `labels=false` 关闭）。
- **颜色**：`colors` 为十六进制颜色列表（`#rrggbb`），占位卡片/图层/图案按顺序取色。
- **相机**：`carousel` 与 `image_wall` 只在场景没有相机时设置相机（不抢已有相机）；`multiplane` 与 `projection`
  的相机运动是算子核心，会**重新定位并给场景相机打关键帧**（放在 recipe 中应排在相机类算子之前，或配合
  `camera_shake` / `dof` 这类后处理算子使用）。
- **循环**：帧范围取自 `--frames A-B`（默认 1–150 @ 30fps）。`carousel` 的 `rotation_speed` 是「每循环圈数」；
  `image_wall` 的 `wave_cycles` 是整数；两者都带 CYCLES 修改器，范围外播放也连续循环。`multiplane` 单向运动默认
  不循环，`pingpong=true` 可往返循环。
- **渲染**：场景用 EEVEE 光线追踪 + 深色渐变背景 + 反光地面 + 轻微辉光；`glow` 控制卡片/表面自发光强度。
- **幂等**：同一场景重复运行同一算子不会崩溃（集合复用，材质/对象自动加后缀）。

## carousel

环形图片卡片轮播：`count` 张圆角卡片均匀排布在半径 `radius` 的圆环上（绕 Z 轴，卡片朝外），整体绕环心匀速旋转。
有真实图片时用 Image Texture（sRGB，等比 cover 裁切）；无图时生成渐变/图案占位卡片（带 01…N 序号）。
地面有发光圆环和倒影，背景为深色径向渐变。

### 参数

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `count` | int | 10 | 卡片数量（3–40） |
| `radius` | float | 3.4 | 圆环半径（m） |
| `card_width` / `card_height` | float | 1.8 / 2.45 | 卡片尺寸（m） |
| `corner_radius` | float | 0.12 | 圆角半径（m） |
| `images` | list | `[]` | 图片路径列表（绝对路径或相对仓库根）；不足 `count` 时循环使用 |
| `image_dir` | str | `""` | `images` 为空时扫描该目录下的图片（png/jpg/webp/tif/bmp/exr/hdr，按文件名排序） |
| `colors` | list | 6 色渐变盘 | 占位卡片配色 |
| `rotation_speed` | float | 1.0 | 每循环旋转圈数（1.0 = 整个帧范围转 360°；负数反向） |
| `tilt` | float | 9.0 | 相机俯角（度，从环上方看） |
| `camera_distance` | float | 0.0 | 相机距离；0 = 自动取景（保证所有卡片完整入画） |
| `camera_height` | float | 0.0 | 相机高度；0 = 由 `tilt` 推导 |
| `camera_lens` | float | 45.0 | 相机焦距（mm） |
| `labels` | bool | true | 占位卡片是否绘制序号 |
| `glow` | float | 0.32 | 卡片表面自发光强度（真实图片在此基础上 +0.6） |
| `bg` | color | `#06070c` | 背景色 |
| `seed` | int | 0 | 占位图案变化种子 |

### 示例

```powershell
# 默认（全占位卡片，直接出片）
python tools/run_mgkit.py run carousel --render examples/renders/spatial_carousel_default.png --frame 30 --json

# 真实图片 + 慢速旋转
python tools/run_mgkit.py run carousel `
  --set images=examples/assets/spatial_sample_01.png,examples/assets/spatial_sample_02.png,examples/assets/spatial_sample_03.png,examples/assets/spatial_sample_04.png,examples/assets/spatial_sample_05.png,examples/assets/spatial_sample_06.png `
  --set count=9 --set rotation_speed=0.6 `
  --render examples/renders/spatial_carousel_images.png --frame 30 --json

# 目录取图 + 反向旋转 + 低机位
python tools/run_mgkit.py run carousel --set image_dir=examples/assets --set count=8 --set rotation_speed=-1 --set tilt=4 `
  --render examples/renders/spatial_carousel_dir.png --frame 30 --json
```

**要点 / 限制**：卡片是单面圆角平面 + Solidify 厚度，不支持多行文字排版；`tilt` 为负表示从环下方看。
相机自动取景用卡片包围点做拟合（含俯角），改 `count`/`radius`/卡片尺寸都会自动重新取景。

## image_wall

rows × cols 的图片/渐变卡片墙，卡片位于 XZ 平面朝 −Y（左上角为第 01 张）。每张卡片独立做 Z 向正弦错峰动画
（wave）：`z = base + wave * sin(2π * (wave_cycles * t + phase))`，`t` 为帧范围归一化进度。整数 `wave_cycles` +
相位只影响错峰不影响首尾一致性 → 无缝循环。

### 参数

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `rows` / `cols` | int | 3 / 4 | 行数 / 列数 |
| `card_width` / `card_height` | float | 1.55 / 1.1 | 卡片尺寸（m） |
| `gap_x` / `gap_y` | float | 0.2 / 0.42 | 水平 / 垂直间距（m）；`gap_y` 默认留出 wave 空间避免行间穿插 |
| `corner_radius` | float | 0.07 | 圆角半径 |
| `images` / `image_dir` | list / str | `[]` / `""` | 图片（按行优先循环铺满整个网格） |
| `colors` | list | 6 色渐变盘 | 占位卡片配色 |
| `wave` | float | 0.22 | Z 向正弦振幅（m）；0 关闭 wave |
| `wave_cycles` | int | 1 | 每循环正弦周期数（整数保证无缝循环） |
| `wave_shift` | float | 1.0 | 相位在墙面上的展开量（周期数） |
| `wave_mode` | enum | `diagonal` | 相位分布：`diagonal` / `ripple` / `columns` / `rows` |
| `labels` | bool | true | 占位卡片序号 |
| `camera_distance` | float | 0.0 | 相机距离；0 = 自动取景（含 wave 振幅余量） |
| `camera_angle` | float | 0.0 | 相机水平环绕偏移（度），给一点角度可看到透视纵深 |
| `camera_lens` | float | 50.0 | 相机焦距（mm） |
| `glow` | float | 0.32 | 卡片自发光强度 |
| `bg` | color | `#06070c` | 背景色 |
| `seed` | int | 0 | 占位图案种子 |

### 示例

```powershell
# 默认占位卡片墙
python tools/run_mgkit.py run image_wall --render examples/renders/spatial_image_wall.png --frame 30 --json

# 真实图片 + 涟漪错峰 + 轻微侧视角
python tools/run_mgkit.py run image_wall `
  --set images=examples/assets/spatial_sample_01.png,examples/assets/spatial_sample_02.png,examples/assets/spatial_sample_03.png,examples/assets/spatial_sample_04.png,examples/assets/spatial_sample_05.png,examples/assets/spatial_sample_06.png `
  --set wave_mode=ripple --set camera_angle=8 `
  --render examples/renders/spatial_image_wall_images.png --frame 30 --json
```

**要点 / 限制**：`wave_shift` 越大错峰越密；振幅超过 `gap_y/2` 时相邻行会互相穿插（可接受的重叠，或加大 `gap_y`）。
每张卡片 12×`wave_cycles` 个线性关键帧，动画平滑且可循环。

## multiplane

N 层图层放在不同深度（y 从 `+spread/2` 最后层到 `-spread/2` 最前层），全部朝 −Y。每层的**物理尺寸由静止时的
目标视大小反推**：最后层视大小 = `layer_width × layer_height`（自动取景下约占画面宽 77% / 高 86%），最前层为其
`front_scale` 倍，中间层线性过渡 → 任意 `spread` 都呈现「嵌套窗口」隧道构图，同时保留真实深度视差。
相机在帧范围内做 push_in / push_out / orbit / orbit_push / pan / static 运动（smoothstep 缓入缓出，24 个线性关键帧），
图层间距越大视差越明显。后层叠加向背景色的雾化（深度感）。

### 参数

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `count` | int | 5 | 深度层数（2–12） |
| `images` / `image_dir` | list / str | `[]` / `""` | 图片，**最后层在前**（index 0 = 最远），不足循环 |
| `colors` | list | 6 色渐变盘 | 占位图层配色 |
| `spread` | float | 3.5 | 最后层到最前层的总深度（m） |
| `layer_width` / `layer_height` | float | 5.2 / 3.25 | 最后层（最大层）的尺寸（m） |
| `front_scale` | float | 0.4 | 最前层相对最后层的静止视大小 |
| `corner_radius` | float | 0.08 | 圆角半径 |
| `camera_move` | enum | `orbit_push` | `push_in` / `push_out` / `orbit` / `orbit_push` / `pan` / `static` |
| `speed` | float | 1.0 | 运动量倍率（作用于 push/orbit/pan 距离） |
| `pingpong` | bool | false | 相机往返一次（首尾回到起点，可循环） |
| `push_distance` | float | 2.0 | speed=1 时推近/拉远距离（m，自动夹紧避免穿过最前层） |
| `orbit_angle` | float | 16.0 | speed=1 时水平环绕总角度（度） |
| `pan_distance` | float | 1.8 | speed=1 时水平平移距离（m） |
| `camera_distance` | float | 0.0 | 相机到原点距离；0 = 自动取景 |
| `camera_lens` | float | 45.0 | 相机焦距 |
| `camera_height` | float | 0.5 | 相机高度（m） |
| `labels` | bool | true | 占位图层序号 |
| `glow` | float | 0.32 | 图层自发光强度 |
| `bg` | color | `#06070c` | 背景色 |
| `seed` | int | 0 | 占位图案种子 |

### 示例

```powershell
# 默认占位图层 + 环绕推近
python tools/run_mgkit.py run multiplane --render examples/renders/spatial_multiplane.png --frame 30 --json

# 真实图片 + 往返循环
python tools/run_mgkit.py run multiplane `
  --set images=examples/assets/spatial_sample_06.png,examples/assets/spatial_sample_05.png,examples/assets/spatial_sample_01.png,examples/assets/spatial_sample_02.png,examples/assets/spatial_sample_03.png `
  --set camera_move=orbit --set pingpong=true --set orbit_angle=20 `
  --render examples/renders/spatial_multiplane_images.png --frame 30 --json
```

**要点 / 限制**：前层是小尺寸卡片而非带 alpha 的抠像，因此是「隧道/画中画」效果而不是传统实拍多层合成；
`push_in` 末尾相机靠近时最前层会明显放大（可减小 `push_distance` 或 `speed`）。

## projection

相机投射映射（Projection 3D 的核心）：在 `Projection_Projector`（真实相机对象）处定义固定投影机位，
对每个几何体顶点按投影机矩阵计算投影机空间 UV，**烘焙进网格的 `ProjUV` UV 层**；材质用 `UVMap(ProjUV)` 采样
图片或程序纹理。因此纹理是「钉在物体表面」的：渲染相机环绕/推近时，贴图位置不随镜头变化，能看到真实透视视差
和跨面的连续投影（绝不用 Window/屏幕坐标）。投影机焦距默认自动拟合（保证整个几何体落在投影机视锥内），
也可用 `projector_lens` 手动指定；视锥外按 `outside` 处理（clamp / repeat / mirror）。

### 参数

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `image` | str | `""` | 要投射的图片路径；为空则用程序纹理 `pattern` |
| `pattern` | enum | `rings` | `gradient` / `rings` / `checker` / `grid` / `stripes` / `sunburst` |
| `colors` | list | 4 色 | 程序纹理配色（粉/橙/青/蓝） |
| `geometry` | enum | `boxes` | 被投射几何：`boxes`（8 个不同高度的盒子）/ `plane`（细分带轻微浮雕的墙）/ `grid`（7×2×4 立方体阵列）/ `spheres`（10 个球） |
| `subdiv` | int | 24 | `plane` 的细分段数；`spheres` 的段数 = 2×subdiv；`boxes`/`grid` 派生少量面细分 |
| `camera_move` | enum | `orbit` | `orbit` / `push_in` / `pan` / `orbit_push` / `static`（投影机不动） |
| `speed` | float | 1.0 | 运动量倍率 |
| `orbit_angle` | float | 26.0 | speed=1 时水平环绕总角度（度） |
| `push_distance` | float | 1.5 | speed=1 时推近距离（m） |
| `pan_distance` | float | 2.2 | speed=1 时水平平移距离（m） |
| `camera_distance` | float | 0.0 | 相机距离；0 = 自动取景（按所有相机姿态拟合） |
| `camera_lens` | float | 45.0 | 渲染相机焦距 |
| `projector_lens` | float | 0.0 | 投影机焦距；0 = 自动拟合几何体 |
| `outside` | enum | `clamp` | 视锥外显示：`clamp`（拉伸边缘）/ `repeat` / `mirror` |
| `glow` | float | 0.3 | 投射表面自发光强度（图片投射为 +0.35） |
| `floor` | bool | true | 是否添加 z=0 的深色反光地面 |
| `bg` | color | `#06070c` | 背景色 |
| `seed` | int | 0 | 图案种子 |

### 示例

```powershell
# 默认：程序 rings 纹理 + boxes + 相机环绕（帧 1 → 60 可看到贴图固定在盒子上的视差）
python tools/run_mgkit.py run projection --render examples/renders/spatial_projection.png --frame 30 --json

# 真实图片投射 + 环绕推近
python tools/run_mgkit.py run projection --set image=examples/assets/spatial_sample_03.png `
  --set camera_move=orbit_push --render examples/renders/spatial_projection_image.png --frame 60 --json

# 其他几何体
python tools/run_mgkit.py run projection --set geometry=spheres --set pattern=checker --render examples/renders/spatial_projection_spheres.png --frame 30 --json
python tools/run_mgkit.py run projection --set geometry=grid --set pattern=stripes --render examples/renders/spatial_projection_grid.png --frame 30 --json
python tools/run_mgkit.py run projection --set geometry=plane --set pattern=grid --set subdiv=48 --render examples/renders/spatial_projection_plane.png --frame 30 --json
```

**要点 / 限制**：
- UV 是按顶点烘焙的，投影映射在面内是线性插值（不是逐像素的透视校正投影）：`boxes`/`plane`/`spheres` 默认
  已有足够顶点细分，误差可忽略；若自行放大 `geometry` 尺寸或使用很大的投影机视场，可增大 `subdiv`。
- 投影 UV 按渲染宽高比（`--resolution`，默认 16:9）计算；改变输出画幅比例时请保持 16:9，否则投影会被拉伸。
- `projection` 生成的 `Projection_Projector` 是普通相机对象（不会被渲染），并附带一盏同位置的聚光灯模拟投影光。
- 几何体是算子内置的 4 种布局，不接受外部几何体；需要自定义几何时可复用其思路（烘焙 `ProjUV` + UVMap 采样）。

## Recipe

| recipe | 内容 | 渲染 |
| --- | --- | --- |
| `examples/recipes/spatial_carousel.json` | carousel（6 张真实样例图，9 张卡片，0.6 圈/循环） | `examples/renders/spatial_carousel_recipe.png` |
| `examples/recipes/spatial_projection.json` | projection（真实图片投射 + orbit_push） | `examples/renders/spatial_projection_recipe.png` |
| `examples/recipes/spatial_multiplane.json` | multiplane（5 张图）+ `dof`（相机景深，演示与其他模块组合） | `examples/renders/spatial_multiplane_recipe.png` |

```powershell
python tools/run_mgkit.py recipe examples/recipes/spatial_carousel.json --json
python tools/run_mgkit.py recipe examples/recipes/spatial_projection.json --json
python tools/run_mgkit.py recipe examples/recipes/spatial_multiplane.json --json
```

等价的 Blender 直跑方式（`python tools/run_mgkit.py` 只是隐藏窗口包装器）：

```powershell
$B = "D:\program\steam\steamapps\common\Blender\blender.exe"
& $B -b --factory-startup --python-exit-code 1 -P E:\code\blender-mg-kit\mgkit\cli.py -- run carousel --render out.png --frame 30 --json
```

## 样例素材

`examples/assets/spatial_sample_01.png` … `06.png` 是随模块提供的小样例图（960×640，纯 numpy 生成）：
日落山峦、霓虹波纹、包豪斯色块、放射光芒、海面波光、极光。可用于 `images` / `image_dir` / `projection.image`。

## 验收记录

- 单算子默认预览（1280×720）：`spatial_carousel_default.png`、`spatial_image_wall.png`、`spatial_multiplane.png`、
  `spatial_projection.png`。
- 真实图片：`spatial_carousel_images.png`、`spatial_image_wall_images.png`、`spatial_multiplane_images.png`、
  `spatial_projection_image.png`（`spatial_sample_03.png` 投射到 boxes）。
- 多帧动画：carousel 第 1/75/149 帧（01 → 06 → 回到 01，首尾无缝）；multiplane 第 1/75/149 帧（前层相对后层
  明显位移，视差成立）；projection 第 1/60 帧 `spatial_projection_f0001.png` / `spatial_projection_f0060.png`
  （相机环绕，条纹仍贴在盒子上）。
- 几何体变体：`spatial_projection_spheres.png`、`spatial_projection_grid.png`、`spatial_projection_plane.png`。
- 幂等：同一 recipe 连续两次 `carousel` + `image_wall` 不崩溃、相机不被二次覆盖。

## 已知限制

1. 占位卡片是程序化渐变/图案，不含位图素材；需要「像设计稿」时请通过 `images` / `image_dir` 提供图片。
2. 所有算子都会创建自己的背景板/地面/灯光（`MG_Lights` 只在无灯时创建）；在已有场景中叠加其他几何体类算子时
   它们会出现在同一空间里，请自行安排或作为独立镜头使用。
3. `multiplane` / `projection` 会移动并关键帧化场景相机，不能与另一个相机动画算子（如 `camera_move`）同时争用
   同一相机；可后接 `camera_shake`、`dof` 等叠加型算子。
4. `projection` 的几何体为内置布局；UV 为顶点烘焙（见上），默认细分下精度足够。
5. 没有导出 AE 工程或视频的能力（由其他模块/lead 负责）；本模块只产出 Blender 场景与 PNG 预览。

