# 案例展示 · Showcase Cases

![Contact sheet](contact_sheet.png)

5 个完整案例（V2 改版）：用 **blender-modeling** 运行时（`geo` / `sweep` / `material` / `audit_mesh`）建模英雄场景，再叠加 **mgkit** 动效算子，每个案例产出 3 张 1280×720 成图 + 可编辑 `case.blend` + `case.json` 清单（建模对象、op 参数、audit 回执、blend/渲染 md5）。

| slug | 案例 | 建模对象 | mgkit 算子 | audit_mesh | 成图 |
|---|---|---|---|---|---|
| `launch_stage` | 发布会舞台 / Launch Stage | 18 | particle_field · camera_move · camera_shake · dof | pass | render_0018 / 0050 / 0088 |
| `data_core` | 数据核心 / Data Core | 112 | plexus · camera_move · camera_shake · dof | pass | render_0012 / 0054 / 0096 |
| `gallery_carousel` | 旋转画廊 / Gallery Carousel | 43 | carousel · particle_field · camera_shake · dof | pass | render_0001 / 0055 / 0110 |
| `award_night` | 荣耀之夜 / Award Night | 18 | line_growth · light_trails · particle_field · camera_move · camera_shake · dof | pass | render_0025 / 0055 / 0085 |
| `liquid_lounge` | 液态光廊 / Liquid Lounge | 42 | liquid_flow · particle_field · camera_move · camera_shake · dof | pass | render_0016 / 0055 / 0096 |

合计 233 个建模对象、15 张成图；18 个 mgkit 算子中有 9 个在案例里直接出镜（其余 9 个见 `examples/recipes/` 的 15 个纯算子 recipe）。

## 复现方式

**依赖**：[dsh-blender-plugin](https://github.com/sixtysevenlf/dsh-blender-plugin)（DSH 插件，实测 v3.1.0-alpha.2.1 / addon v2.1.1；提供 `blender_run` 作业工具、随包的 `blender-modeling` 技能与 `dsh_blender_runtime` 运行时）+ Blender 5.3.x。`mgkit` 核心库与 `examples/recipes/` 不依赖该插件，只有本目录的案例脚本会 `import dsh_blender_runtime`。总览拼图 `make_contact_sheet.py` 另需 Pillow（可选）。

案例脚本在 DSH 的 `blender_run(kind="headless")` 作业里运行（全新 Blender 进程，无 GUI 会话）：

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

> **V2 改版**：5 个案例都按 `blender-modeling` + `product-film` 的构图 / 布光 / 材质 / 审片标准重做——先诊断旧图的造型、光比、色彩与元素密度问题，再改造型、材质、灯光与镜头（而不是只调参数）。改版要点写在各案例小节与文末「踩坑」。

---

## 1. 发布会舞台 / Launch Stage

- **场景**：奢侈品香水广告式静帧——黑曜石圆柱展台（r 0.505 m，高 0.46 m）配三道细金嵌线，台上是细长玻璃精华瓶（超椭圆截面 loft 瓶身 0.278×0.186×0.488 m、厚底玻璃、琥珀色精华液、金颈环、黑色漆面长盖、极简金徽标），背景半圆拱形光带（R 0.96/1.12 m）落在暖琥珀渐变光晕里。
- **建模**：`geo.loft` 瓶身、`geo.cyl` 展台/瓶盖、`sweep.build` 拱形光带与金嵌线、`material_build`（metal_paint / 自写 Fresnel 透明玻璃 / 液体渐变 / emission）+ 侧逆光布光。18 个对象全部通过 `audit_mesh`。
- **mgkit**：`particle_field`（55 粒细小暖金微尘）、`camera_move`（push_in 5.5%，3.2 s）、`camera_shake`（handheld 0.012 m / 0.08°）、`dof`（f/2.2，焦点 5.12 m）。
- **成图**：[render_0018](launch_stage/render_0018.png) · [render_0050](launch_stage/render_0050.png) · [render_0088](launch_stage/render_0088.png)
- **文件**：[build_case.py](launch_stage/build_case.py) · [case.blend](launch_stage/case.blend) · [case.json](launch_stage/case.json)

## 2. 数据核心 / Data Core

- **场景**：悬浮科幻数据核心——5 层强收分圆盘（r 1.42→0.62 m，z 1.10–2.99 m）带抛光边带、青色细嵌环与滚花外缘，中心发光细轴与信标；2 条高倾角细轨道环（抛光钢 / 品红发光）竖立成椭圆框住主体；低矮枪灰基座 + 深蓝高光地面 + 深蓝紫渐变背墙与径向光晕。
- **建模**：`geo.cyl`/`tube`/`box` 圆盘、边环、滚花与基座，`sweep.build` 轨道环，`material_build`（metal_paint 去噪 / emission）+ 五盏面光 + 体积雾。112 个对象通过 `audit_mesh`（146,512 tris）。
- **mgkit**：`plexus`（60 节点、max_links 2，青蓝为主、品红脉冲点缀，收细到 line_width 0.004）、`camera_move`（orbit_right 32°，仰视低机位，distance 12.2，3.2 s）、`camera_shake`（handheld 0.018 m / 0.12°）、`dof`（f/2.8，焦点 12.2 m）。
- **成图**：[render_0012](data_core/render_0012.png) · [render_0054](data_core/render_0054.png) · [render_0096](data_core/render_0096.png)
- **文件**：[build_case.py](data_core/build_case.py) · [case.blend](data_core/case.blend) · [case.json](data_core/case.json)

## 3. 旋转画廊 / Gallery Carousel

- **场景**：美术馆开幕式门廊——4 根深色金属立柱（R 5.0 m，金箍/金柱头/石基座）托起弧形环梁与青色灯线，两级深色石材圆台（R 3.85/3.30 m）配金线/青灯带，6 张定制展览海报卡片（`card_art.py` 程序生成：金环、潮汐、日蚀、夜曲、朱砂弧、青紫光带）绕轴慢转；抛光深色石地面 + 暖琥珀→深青黑渐变背墙。
- **建模**：`geo.cyl`/`box` 柱与柱头、`sweep.build` 环梁与嵌环、`geo.prism` 背景墙、`material_build`（metal_paint / 自写 emission）+ 9 盏灯（环境灯 specular_factor=0，条形灯只留高光）。43 个对象通过 `audit_mesh`（42,724 tris）；卡片贴图在 `_cards/`。
- **mgkit**：`carousel`（6 张图卡、半径 2.55、24 mm 低机位、rotation_speed 0.10、labels 关）、`particle_field`（110 粒微尘）、`camera_shake`（handheld 0.012 m / 0.07°）、`dof`（f/3.2，焦点 7.7 m）。
- **成图**：[render_0001](gallery_carousel/render_0001.png) · [render_0055](gallery_carousel/render_0055.png) · [render_0110](gallery_carousel/render_0110.png)
- **文件**：[build_case.py](gallery_carousel/build_case.py) · [card_art.py](gallery_carousel/card_art.py) · [case.blend](gallery_carousel/case.blend) · [case.json](gallery_carousel/case.json)

## 4. 荣耀之夜 / Award Night

- **场景**：颁奖礼主视觉——无把手现代切面金杯（28 面 `loft` 杯身、细长杯脚、球形节、阶梯圆足、卷边杯口、五角星顶饰，高 1.465 m）立在两层深色大理石领奖台（细金边、金铭牌条）上；背景是弧形摄影棚 cove（无地平线接缝）+ 径向暖金光晕 + 奖杯后方细金环。
- **建模**：`geo.loft`/`cyl`/`stack`/`prism` 奖杯与领奖台、`sweep.build` 光环、`material_build`（metal_paint 金/黑曜石/大理石 + emission 背景）+ 多盏面光与顶部聚光。18 个对象通过 `audit_mesh`。
- **mgkit**：`line_growth`（1 条细金螺旋轨道线）、`light_trails`（1 条短光轨）、`particle_field`（155 粒细小金色碎屑，只在上方）、`camera_move`（orbit_right 5°，低机位，3.0 s）、`camera_shake`（handheld 0.010 m / 0.06°）、`dof`（f/2.4，焦点 8.6 m）。
- **成图**：[render_0025](award_night/render_0025.png) · [render_0055](award_night/render_0055.png) · [render_0085](award_night/render_0085.png)
- **文件**：[build_case.py](award_night/build_case.py) · [case.blend](award_night/case.blend) · [case.json](award_night/case.json)

## 5. 液态光廊 / Liquid Lounge

- **场景**：沉浸式「液态黄金」光廊——6 道沿纵深排列的椭圆拱肋（深古铜金属 + 内嵌发光槽 + 磨砂全息光膜 + 落地基座），中心悬浮 `geo.loft` 液态金属水滴（1.0–3.12 m，玫瑰金）与 3 道倾斜光环，阶梯基座、镜面水感地面与圆形水池、走廊尽头拱形光门；配色琥珀橙 → 香槟金 → 玫红，暖雾体积光。
- **建模**：`sweep.build` 拱肋/发光槽/光环、`geo.prism` 全息膜与光门、`geo.loft` 水滴、`geo.cyl`/`box` 基座与地面、`material_build`（metal_paint / unlit 渐变）+ 6 盏面光 + 世界体积雾。42 个闭合对象通过 `audit_mesh`（25,668 tris）。
- **mgkit**：`liquid_flow`（6 条细光丝，thickness 0.020，横穿柱间与水池上方，琥珀→玫红渐变）、`particle_field`（150 粒微尘）、`camera_move`（push_in 7%，40 mm，3.2 s）、`camera_shake`（handheld 0.02 m / 0.12°）、`dof`（f/2.8，焦点 16.4 m）。
- **成图**：[render_0016](liquid_lounge/render_0016.png) · [render_0055](liquid_lounge/render_0055.png) · [render_0096](liquid_lounge/render_0096.png)
- **文件**：[build_case.py](liquid_lounge/build_case.py) · [case.blend](liquid_lounge/case.blend) · [case.json](liquid_lounge/case.json)

---

## 搭建案例时踩到的坑（已写进各 build_case.py 的规避代码）

1. **`material_build(preset="emission" / "unlit")` 在插件运行时里没把颜色/强度写进 Emission 节点**（节点保持白/1.0，`mix=1.0` 时还可能输出黑）。案例里用本地 `set_emission()` 直接写 Emission 节点输入。
2. **`sweep.build(close_path=True)` 闭合环**会在接缝处产生零面积/自交面，被 `audit_mesh` 报缺陷。规避：路径不重复首点 + `close_path=False, cap=True`，或建完后 `remove_doubles` + `dissolve_degenerate` 焊接；小半径环也可直接用 `geo.tube`/bmesh 圆环。
3. **`geo()` 建模对象的原点都在世界 (0,0,0)**：`dof` 的 `focus_object` 对的是物体原点，所以案例统一用 `focus_distance` 对焦。
4. **mgkit 的部分算子以原点/默认取景为中心**（`plexus`、`line_growth`、`light_trails`、`particle_field`、`carousel`）：叠在建模场景上时，案例在 `run_mgkit` 之后按需平移/缩放对应集合或对象（如 `Plexus_Network` 上移 z=2.2、`LineGrowth` 移到奖杯周围、`Carousel_Stage` 抬高到 z=2.0）。
5. **`particle_field` 等特效 op 可能重置 World**：需要自定义世界/雾/灯光的案例把 `build_world()` 放在 `run_mgkit` 之后调用。
6. **EEVEE 金属与反光**：metallic=1.0 在缺少可反射亮面时会发暗，案例用金属度 0.9–0.95 + 条形/面光源高光带；`metal_brushed` 噪波很密，大平面改用 `metal_paint`（`variation=0, bump=0` 去噪）；`concrete` 预设的 Voronoi 混色容易出彩虹块。大面积环境补光在抛光地面/卡片上会留下大块过曝反光斑——对「只做环境补光」的灯设 `light.data.specular_factor = 0`。
7. **EEVEE 透射玻璃**容易发白/发奶：launch_stage 改用 Fresnel 混合的 dithered 透明材质（Transparent BSDF + Principled，Layer Weight→Power→Mix）；需要真实折射时再上 `transmission` 并单独调光。
8. **AgX 下的自发光**：强度过高会去饱和成奶白/桃色，霓虹建议 1.5–4（或降 10–15% 强度），或改 `view_transform="Standard"`。
9. **开放舞台地面**（单面 quad）不算闭合网格，`audit_mesh` 会报 boundary/nonmanifold；案例把它排除在建模对象审计之外，或改用闭合薄板。
10. **`particle_field.size` 最小值是 0.005**；想更细的尘用低 emission + 少量 + 景深虚化。