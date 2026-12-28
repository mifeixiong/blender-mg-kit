# 案例展示 · Showcase Cases

![Contact sheet](contact_sheet.png)

5 个完整案例：用 **blender-modeling** 运行时（`geo` / `sweep` / `material` / `audit_mesh`）建模英雄场景，再叠加 **mgkit** 动效算子，每个案例产出 3 张 1280×720 成图 + 可编辑 `case.blend` + `case.json` 清单（建模对象、op 参数、audit 回执、blend/渲染 md5）。

| slug | 案例 | 建模对象 | mgkit 算子 | audit_mesh | 成图 |
|---|---|---|---|---|---|
| `launch_stage` | 发布会舞台 / Launch Stage | 19 | particle_field · camera_move · camera_shake · dof | pass | render_0018 / 0050 / 0088 |
| `data_core` | 数据核心 / Data Core | 64 | plexus · camera_move · camera_shake · dof | pass | render_0012 / 0054 / 0096 |
| `gallery_carousel` | 旋转画廊 / Gallery Carousel | 86 | carousel · camera_shake · dof | pass | render_0001 / 0040 / 0080 |
| `award_night` | 荣耀之夜 / Award Night | 31 | line_growth · light_trails · particle_field · camera_move · camera_shake · dof | pass | render_0025 / 0055 / 0085 |
| `liquid_lounge` | 液态光廊 / Liquid Lounge | 10 | liquid_flow · particle_field · camera_move · camera_shake · dof | pass | render_0016 / 0055 / 0096 |

合计 210 个建模对象、15 张成图；18 个 mgkit 算子中有 9 个在案例里直接出镜（其余 9 个见 `examples/recipes/` 的 15 个纯算子 recipe）。

## 复现方式

案例脚本依赖 blender-modeling 运行时（`dsh_blender_runtime`），在 DSH 的 `blender_run(kind="headless")` 作业里运行（全新 Blender 进程，无 GUI 会话）：

```js
const sub = await tools.blender_run({
  action: "submit", kind: "headless",
  script_file: "E:\\code\\blender-mg-kit\\examples\\cases\\launch_stage\\build_case.py",
  outdir: "E:\\code\\blender-mg-kit\\examples\\cases\\launch_stage\\_job",
  timeout_ms: 300000,
});
const id = (sub.text.match(/job-[a-z0-9-]+/) || [])[0];
await tools.blender_run({ action: "wait", id, timeout_ms: 300000 });
await tools.blender_run({ action: "collect", id, tail: 6000 });
```

每个脚本可独立重跑：`reset_scene()` → 建模 → 灯光 → `run_mgkit(steps)` → `audit_objects(modeled)` → `render_stills(...)` → `finish(...)`。共享辅助层是 [`_case_lib.py`](_case_lib.py)，总览拼图由 [`make_contact_sheet.py`](make_contact_sheet.py) 生成（需要 Pillow）。

校验：

```powershell
python tests\check_cases.py      # audit=pass + 文件/md5/1280x720 全部核对
```

---

## 1. 发布会舞台 / Launch Stage

- **场景**：暗调高端发布会——三层深色金属圆形展台（直径 4.4/3.6/2.8 m），台上约 0.82 m 高的深蓝漆面精华瓶（超椭圆截面 loft 瓶身 + 金色瓶颈/颈环/切面金盖 + 发光徽标），背景金/青双色光环拱门（sweep 圆环），深色高光地面。
- **建模**：`geo.cyl` 展台、`geo.loft` 瓶身、`geo.cyl`/`prism` 瓶盖与徽标、`sweep.build` 圆环拱门、`material_build`（metal_paint / emission）+ 6 盏面光。19 个对象全部通过 `audit_mesh`。
- **mgkit**：`particle_field`（400 粒金/青微尘，环绕拱门）、`camera_move`（orbit_right 10°，3.2 s）、`camera_shake`（handheld 0.03 m / 0.22°）、`dof`（f/2.0，焦点 8.1 m）。
- **成图**：[render_0018](launch_stage/render_0018.png) · [render_0050](launch_stage/render_0050.png) · [render_0088](launch_stage/render_0088.png)
- **文件**：[build_case.py](launch_stage/build_case.py) · [case.blend](launch_stage/case.blend) · [case.json](launch_stage/case.json)

## 2. 数据核心 / Data Core

- **场景**：悬浮科幻数据核心——6 层枪灰/钢质圆盘沿 Z 轴堆叠（z 1.20–3.39），每层带青/紫自发光边环与层间光环，中心发光细轴贯穿；3 条倾斜轨道环（2 金属 + 1 紫色发光）带轨道舱；底部金属基座 + 深色反光地面。
- **建模**：`geo.cyl`/`tube` 圆盘与边环、`sweep.build` 轨道环、`geo.box` 轨道舱、`material_build`（metal_paint / emission）。64 个对象通过 `audit_mesh`（108,296 tris）。
- **mgkit**：`plexus`（88 节点 / 124 边 / 124 脉冲，球壳包住核心）、`camera_move`（orbit_right 34°，3.2 s）、`camera_shake`（handheld 0.025 m / 0.18°）、`dof`（f/2.8，焦点 10.4 m）。
- **成图**：[render_0012](data_core/render_0012.png) · [render_0054](data_core/render_0054.png) · [render_0096](data_core/render_0096.png)
- **文件**：[build_case.py](data_core/build_case.py) · [case.blend](data_core/case.blend) · [case.json](data_core/case.json)

## 3. 旋转画廊 / Gallery Carousel

- **场景**：深蓝夜色环形展厅——阶梯圆台上 8 张真实样例图卡绕轴慢转，外圈 10 根细柱（金色柱头/柱箍/柱础）+ 金色顶环梁，地面青色自发光环与金色镶边环。
- **建模**：`geo.cyl` 阶梯圆台与柱身、`geo.box` 柱头/柱箍/柱础、`sweep.build` 闭合环与顶环梁、`material_build`（metal_paint / emission）+ 7 盏灯。86 个对象通过 `audit_mesh`（57,472 tris）。
- **mgkit**：`carousel`（8 张图、半径 2.35、rotation_speed 0.06、camera_distance 9.8、labels）、`camera_shake`（handheld 0.035 m / 0.28°）、`dof`（f/2.8，焦点 7.45 m）。
- **成图**：[render_0001](gallery_carousel/render_0001.png) · [render_0040](gallery_carousel/render_0040.png) · [render_0080](gallery_carousel/render_0080.png)
- **文件**：[build_case.py](gallery_carousel/build_case.py) · [case.blend](gallery_carousel/case.blend) · [case.json](gallery_carousel/case.json)

## 4. 荣耀之夜 / Award Night

- **场景**：颁奖时刻——深色三层漆面领奖台（2.4×1.6×0.5 m）上立 1.465 m 金色高脚奖杯（缟玛瑙底座 + 阶梯环 + 球节杯脚 + loft 杯身 + 卷边杯口 + sweep 把手 + 五角星顶饰），背后 6 根琥珀发光舞台光柱。
- **建模**：`geo.box`/`stack`/`loft`/`prism` 领奖台与奖杯、`sweep.build` 把手、`material_build`（metal_paint / unlit 发光）+ 多盏面光/条形高光灯。31 个对象通过 `audit_mesh`。
- **mgkit**：`line_growth`（4 条螺旋光带错峰生长）、`light_trails`（8 条暖金光轨）、`particle_field`（520 粒金色碎屑）、`camera_move`（orbit_right 8°，3.0 s）、`camera_shake`（handheld 0.026 m / 0.20°）、`dof`（f/2.8，焦点 8.65 m）。
- **成图**：[render_0025](award_night/render_0025.png) · [render_0055](award_night/render_0055.png) · [render_0085](award_night/render_0085.png)
- **文件**：[build_case.py](award_night/build_case.py) · [case.blend](award_night/case.blend) · [case.json](award_night/case.json)

## 5. 液态光廊 / Liquid Lounge

- **场景**：暗场光廊——5 根深色金属单柱（不同高度 1.8–3.5 m）带竖向自发光灯槽（青/暖橙交替），深色高光地面，青色液体光带穿行其间，紫色轮廓光。
- **建模**：`geo.box` 单柱与灯槽、`material_build`（metal_paint / emission）、`add_plane` 地面、3 盏面光。10 个闭合对象通过 `audit_mesh`（地面为开放平面，不计入闭合网格审计）。
- **mgkit**：`liquid_flow`（5 条自发光液体光带，thickness 0.066，spread 2.9）、`particle_field`（460 粒微尘）、`camera_move`（orbit_left 24°，3.2 s）、`camera_shake`（handheld 0.035 m / 0.25°）、`dof`（f/2.8，焦点 10.4 m）。
- **成图**：[render_0016](liquid_lounge/render_0016.png) · [render_0055](liquid_lounge/render_0055.png) · [render_0096](liquid_lounge/render_0096.png)
- **文件**：[build_case.py](liquid_lounge/build_case.py) · [case.blend](liquid_lounge/case.blend) · [case.json](liquid_lounge/case.json)

---

## 搭建案例时踩到的坑（已写进各 build_case.py 的规避代码）

1. **`material_build(preset="emission")` 在插件运行时里没把 `color`/`strength` 写进 Emission 节点**（节点保持白/1.0，`mix=1.0` 时还可能输出黑）。案例里用本地 `set_emission()` 直接写节点输入，或改用 `preset="unlit"` 再写 Emission 节点。
2. **`sweep.build(close_path=True)` 闭合环**会在接缝处产生零面积/自交面，被 `audit_mesh` 报缺陷。规避：路径不重复首点 + `close_path=False, cap=True`，或建完后 `remove_doubles` + `dissolve_degenerate` 焊接；小半径环也可直接用 `geo.tube`/bmesh 圆环。
3. **`geo()` 建模对象的原点都在世界 (0,0,0)**：`dof` 的 `focus_object` 对的是物体原点，所以案例统一用 `focus_distance` 对焦。
4. **mgkit 的部分算子以原点/默认取景为中心**（`plexus`、`line_growth`、`light_trails`、`particle_field`、`carousel`）：叠在建模场景上时，案例在 `run_mgkit` 之后按需平移/缩放对应集合或对象（如 `Plexus_Network` 上移 z=2.45、`LineGrowth` 移到奖杯周围）。
5. **`particle_field` 等特效 op 可能重置 World**：需要自定义世界/灯光的案例把 `build_world()` 放在 `run_mgkit` 之后调用。
6. **EEVEE 金属**：metallic=1.0 在缺少可反射亮面时会发暗，案例用金属度 0.9–0.95 + 条形/面光源高光带；`metal_brushed` 噪波很密，大平面改用 `metal_paint`；`concrete` 预设的 Voronoi 混色容易出彩虹块，案例里改用深色 `metal_paint`。
7. **AgX 下的自发光**：强度过高会去饱和成奶白，霓虹建议 1.5–4，或改 `view_transform="Standard"`。
8. **开放舞台地面**（单面 quad）不算闭合网格，`audit_mesh` 会报 boundary/nonmanifold；案例把它排除在建模对象审计之外，或改用闭合薄板（如 launch_stage 的 `GEO_Launch_Ground`）。