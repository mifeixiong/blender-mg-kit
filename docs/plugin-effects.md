# AE 插件效果复刻对照（2D + 3D MG）

参考插件来自本机 `E:\video\extintion` 与 `E:\video\AE\素材\插件`：
Trapcode Suite（Particular / Form / Mir / Tao / 3DStroke / Echospace / Lux / Horizon / Shine / Starglow / Sound Keys）、
Plexus、Fast Bokeh、Twitch、Halftone（AE Sweets）、m'sHalftone、LongShadow、Sapphire、
Magic Bullet Suite、CompositeBrush、FX Console、AE 脚本管理器。

原则：**2D/屏幕效果优先用 Nemo Kit 原生效果栈**（不重复造轮子）；
**Nemo 没有的 3D 程序化动效才在 mgkit 里新增 3D 算子**；所有复刻都给出可运行的 plan 与成图。

## 1. 2D 平面效果（Nemo 效果栈）

预设位于 `examples/nemo/fx2d_*.json`，成图 `examples/renders/nemo_fx2d_*.png`。
用 `nemo apply <plan>`（或 DSH `plan <plan>`）一键复现；效果参数键见 `nemo catalog effects <word>`。

| AE 插件 / 效果 | Nemo 复刻方式 | 预设 / 示例 |
|---|---|---|
| **Halftone（AE Sweets）** / **m'sHalftone**：Print Dots | `trame`（encres 墨色数、forme、taille 点径、angle、contraste、encre/papier） | `fx2d_halftone.json` |
| m'sHalftone：Dithered Pixels | `tramage`（taille、niveaux、clair/sombre、lum） | `fx2d_halftone.json` |
| m'sHalftone：Comic style / Halftone transition | `cartoon` + `trame`（或 `croise`/`hatch`）；转场叠 `wipe`/`blocks` | `fx2d_halftone.json`、`fx2d_transitions.json` |
| **LongShadow** | `shadow`（大 distance + direction，模拟长投影）；立体版 `extrude`（profondeur/biseau/couleur/ombre） | `fx2d_longshadow.json` |
| **Sapphire**：Glow / Rays / LensFlare / LightBolt | `glow`、`rays`、`flare`、`bolt`（参数：rayon/force/seuil、longueur/force/seuil、taille/force、largeur/branches/agit） | `fx2d_neon_light.json` |
| **Trapcode Shine / Starglow**（2D 光效） | `rays` + `glow` + `flare` 组合；`spectrum` 可做扫光 | `fx2d_neon_light.json` |
| **Sapphire**：Turbulence / Wave / Ripple / Polar / Mirror / Kaleidoscope | `turb`、`wave`、`ripple`、`polar`、`mirror`、`kaleido`（branches/rot/ech） | `fx2d_kaleido_distort.json` |
| **Sapphire**：FilmDamage / Glitch / VHS / CRT | `glitch`、`vhs`、`crt`、`aberration`、`grain` | `fx2d_glitch_vhs.json`、`fx2d_ascii_crt.json` |
| **Sapphire**：Vignette / Grain / Blur / Glow | `vignette`、`grain`、`blur`/`dblur`/`rblur`、`glow` | `fx2d_color_looks.json`、`fx2d_neon_light.json` |
| **Magic Bullet**：Mojo / Colorista / Film / Renoiser / Cosmo | 调色栈：`balance`、`curves`、`expo`、`levels`、`hue`、`vib`、`tint`、`tri`、`photo`、`lut`、`bw`；胶片感加 `grain`/`vignette`；柔光加 `glow`/`blur` | `fx2d_color_looks.json` |
| **CompositeBrush**：颜色抠像 / 合成 | `key`（Remove a Color：couleur/tol/doux/bord）、`sansnoir`（去黑）、`mask`/`luma`/`choke` | `fx2d_keying.json` |
| **Sapphire / Nemo 转场**：Wipe / Iris / Tile / Slats / Clock / Cards / Burn | `wipe`、`iris`、`blocks`、`stores`、`radial`、`cards`、`brule`、`gwipe`（`fin` 0→100 驱动进度） | `fx2d_transitions.json` |
| **Trapcode / Plexus 的 2D 背景观感**：星点、粒子、点线网络、环波、声谱 | Nemo 生成式效果：`stars`、`particles`、`reseau`、`ondes`、`spectrum`、`fluide`、`caustic` | `fx2d_bg_motion.json` |
| **FX Console**（快捷面板） / **AE 脚本管理器**（脚本管理） | 非效果类插件，无需复刻；对应能力是 Nemo 的搜索/命令面板与 `.jsx` 脚本支持（`nemo jsx`） | — |
| **Randomatic**（随机属性动画） | Nemo 表达式：`wiggle(freq, amp)`、`random()`、`seedRandom()` 等（`expressions` 字段） | `kinetic_type.json` 等 |

说明：
- 这些效果都是 Nemo 原生效果，不依赖第三方 AE 插件；参数键是法语且跨版本稳定（`nemo catalog effects` 可查）。
- 同一个图层可叠多个效果（`fx1_*`、`fx2_*`…，最多 12 个）；顺序影响结果，plan 的 `fx` 数组按顺序添加。
- Nemo 0.8.9 没有 0.9.0 的 `neon/verre/pellicule/secousse/feu` 等效果；本仓库预设只用 0.8.9 已验证效果。
- 转场类效果通常需要关键帧驱动 `fin`（如 0→100）；预设里为展示中段可写静态值。

## 2. 3D 动效（mgkit 算子 + Nemo 3D 图层）

预设位于 `examples/nemo/mg3d_*.json`，成图 `examples/renders/nemo_mg3d_*.png`；
这些 plan 用 `scene3d.ops` 生成 3D Set，再 `decor PLACE` 嵌入 Nemo comp 并叠加文字。

| AE 插件 / 效果 | mgkit 复刻 | 说明 / 示例 |
|---|---|---|
| **Trapcode Particular** | `particle_field`（已有） | GN 粒子云：发射体形状 + 风 + 湍流 + 重力，发光实例；`three_d_launch.json` |
| **Trapcode Form** | `form_field`（新增） | 3D 粒子组成形体（torus/sphere/grid/helix/text），带湍流与颜色渐变；`mg3d_form_field.json` |
| **Trapcode Mir** | `mir_surface`（新增） | 噪波位移的霓虹网格地形（Grid + GN + Wireframe/发光材质）；`mg3d_mir_surface.json` |
| **Trapcode Tao** / **3DStroke** | `tao_ribbon`（新增） | 沿 3D 路径（helix/spiral/wave/circle）生长的发光丝带/管，带 taper 与 reveal 动画；`mg3d_tao_ribbon.json` |
| **Trapcode Echospace** | `echospace`（新增） | 沿 line/arc/spiral 排列的重复副本，带旋转/缩放/颜色渐隐与整体动画；`mg3d_echospace.json` |
| **Trapcode Lux** | `lux_beams`（新增） | 多束体积光锥（渐变透明发光材质）旋转扫动；`mg3d_lux_beams.json` |
| **Trapcode Horizon / Sky** | `horizon_grid`（新增） | 复古透视网格地面 + 渐变天空/落日 + 相机运动；`mg3d_horizon_grid.json` |
| **Plexus** | `plexus` / `connector`（已有） | KDTree 邻近连线网络 / 电路走线 + 沿边脉冲；`three_d_launch.json`、`examples/recipes/networks_*.json` |
| **Twitch** | `camera_shake`（已有） | 相机 F-Curve Noise：handheld / twitch / impact |
| **Fast Bokeh** | `dof`（已有） | 对焦距离/物体、f-stop、光圈叶片 |
| **Trapcode Sound Keys**（音频驱动） | 未复刻 | mgkit 不做音频分析；Nemo 有声音层与 `spectrum`（2D 声谱）可用 |
| **Trapcode Starglow / Shine**（3D 场景上的光晕） | 用 Nemo 2D 光效（`glow/rays/flare`）叠加在 comp 上，或在 3D 材质里用高 emission | `fx2d_neon_light.json` |
| **Sapphire 3D 类**（3DShape / Rays / LensFlare 等） | 3D 几何用 mgkit 算子；2D 光效/扭曲用 Nemo 效果栈 | 见上表 |

## 3. 旧 3D 算子与插件对应（保留）

| 组 | op | 对应 AE 插件 / 脚本 |
|---|---|---|
| primitives | `primitive` `array` `domino` | 3D 基础体 / 高级阵列 / 骨牌（AE 脚本类） |
| spatial | `carousel` `image_wall` `multiplane` `projection` | Carousel Creator / ImagesWall / pt_Multiplane / Projection 3D |
| networks | `plexus` `connector` | Plexus / Connect Layers PRO / Dojo Array Connector / circuitFX |
| lines | `super_lines` `line_growth` `light_trails` | Super Lines / Trails / foxReveal / Speed Lines |
| particles | `particle_field` → `particle_field` `wind_sway` `liquid_flow` | Trapcode Particular / Wind·AutoSway / Super Liquids |
| camera | `camera_shake` `camera_move` `dof` | Twitch / EasyCam / Fast Bokeh |

## 4. 如何自己新增一个复刻预设

1. `nemo catalog effects <关键词>` 找效果 kind 与参数键/默认值/范围（或读 `docs/nemo.md`）。
2. 复制 `examples/nemo/` 下最接近的 plan，改 `comp`、`layers`、`fx`、`keys`。
3. `python tools\run_mgkit.py nemo apply examples\nemo\<plan>.json --json` 跑通。
4. 用读图工具看 `examples/renders/<...>.png`，迭代到满意；动画看两个帧。
5. 把新 plan 登记到 `examples/nemo/presets.json`（name/category/title/plugins/effects/description/plan/render），
   `nemo presets [word]` 即可被 agent 发现。
6. 若需要 Nemo 没有的 3D 效果：在 `mgkit/ops/` 新增 op（参考 `plugin3d.py`），按 AGENTS.md 约定注册、
   写 `scene3d.ops` 示例并跑 `tests/run_nemo_plans.py`。
## 5. 新增 3D 算子参数速查（`describe <op>` 可看完整 schema）

| op | 关键参数（默认值） | 输出 / 说明 |
|---|---|---|
| `form_field` | `shape`=torus（torus/sphere/grid/helix/text）、`count`=6000、`size`=0.02、`radius`=2.2、`turbulence`=0.35、`frequency`=0.55、`speed`=1.0、`morph`=0.35、`tilt`=58、`color_a`/`color_b`、`emission`=1.6、`text`="FORM"、`seed`=0 | 3D 粒子雕塑；GN 旋转/形变/噪声，实例化球 + halo |
| `mir_surface` | `size`=12、`resolution`=56、`amplitude`=0.9、`frequency`=0.55、`speed`=0.9、`pattern`=mixed（mixed/noise/wave/ripple）、`wire`=true、`color_a`/`color_b`、`emission`=4.0、`seed`=0 | 噪波位移网格地形；wire 线框 + glow 副本 / solid 金属 |
| `tao_ribbon` | `path`=helix（helix/spiral/wave/circle）、`width`=0.055、`strands`=3、`twist`=1.0、`radius`=2.2、`color_a`/`color_b`、`glow`=3.6、`duration`=2.0、`loop`=true、`speed`=0.3、`seed`=0 | NURBS 曲线 + taper + bevel_factor_end reveal 动画 + 自转 |
| `echospace` | `source`=torus（torus/cube/ring/sphere）、`count`=9、`spacing`=1.15、`shape`=spiral（line/arc/spiral）、`arc`=150、`size`=0.52、`twist`=24、`color_a`/`color_b`、`emission`=1.8、`spin`=0.6、`seed`=0 | N 个渐隐副本沿路径排列，各自自转 + rig 旋转/浮动 |
| `lux_beams` | `beams`=9、`spread`=46、`length`=8.5、`radius`=0.5、`color`=#ffc46b、`color_b`=#7fc8ff、`color_mix`=0.5、`intensity`=1.0、`blend`=additive（additive/blended）、`origin`=center（center/lamp）、`speed`=0.6、`spin`=0.3、`seed`=0 | 每束 4 层嵌套锥壳 + 灯位球；摆动 + 整架旋转 |
| `horizon_grid` | `grid_size`=70、`grid_divisions`=44、`horizon_color`=#ff4d8d、`sun_color`=#ffc247、`sun_size`=3.2、`sky_color`=#070620、`camera_height`=2.0、`speed`=1.2、`seed`=0 | GN 网格 + Wireframe 滚动地面；Window 渐变天空；条纹太阳；相机 bob |

注意：这些 op 使用 AgX 视图变换时，自发光强度 >1.5–2 容易过曝；默认值与示例 plan 已调好。
`lux_beams` 的加色混合需要深色背景；`mir_surface` 的 `wire=false` 依赖灯光（无灯会自动加三点面光）。

## 6. 2D 预设的实现要点（便于改参数）

- 每个 `fx2d_*.json` 都是「深色底 + 标题/标签 + 2–3 个 panel + 页脚」的版式；panel 是 RECT/SOLID 图层加效果，
  panel 内容溢出时可把源形状缩小到 panel 内（参考 `fx2d_kaleido_distort.json` 的修法）。
- 效果参数键为法语（`nemo catalog effects <kind>` 可查）；颜色参数用 hex。
- 转场类效果的 `fin` 是进度（0–100），展示中段就写 44–55；动画时可对它打关键帧。
- 调色 look 用 `balance`（阴影/高光色）、`vib`（饱和度）、`photo`（对比/曝光）、`tri`（三向色）、
  `bw`（黑白）、`levels`、`expo`、`grain`、`vignette` 组合；`tri`/`photo` 的具体键见 `nemo catalog effects tri`。
- 抠像：`key`（couleur/tol/doux/bord）去掉指定颜色，`sansnoir` 去黑，`luma` 用亮度做透明。
## 7. 2D 预设实测限制（Nemo 0.8.9）

- `mosaic / vhs / aberration / cartoon / rays / vignette / edges / sharp` 只能放在 **ADJUST 图层**（作用于其下方全部图层，整幅画面，不能按 panel 局部限定）；
  预设通过图层顺序控制作用域（ADJUST 放在目标内容之后、标题/其他 panel 之前）。
- `key` 只能放在 `SOLID`/`GRADIENT`（整幅 MESH 层）；`GRADIENT` 与 `SOLID` 忽略 x/y/sx/sy（恒为整幅），所以 panel 底图用 `RECT + degrade/ramp`。
- `trame`（Print Dots）在 TEXT 上不生效；大字半调用「半调渐变带 + 深色文字叠放」。`ascii/crt/glitch/craie/croise` 可直接作用于 TEXT。
- `particles` 会溢出源图层边界：用较小的源 RECT + 低 `elan` / 短 `vie` / 窄 `cone` 限制在 panel 内。
- `kaleido` 在 `ech 100` 时保持在面板内，`ech>100` 会放大溢出；`polar` 会卷成超出画幅的大圆；`cards` 仅支持图像层，`gwipe` 需要梯度贴图，`spectrum` 需要音频层。
- `degrade` 的 `fx/fy` 是渐变终点（像素），`n` 为色标数；`mosaic` 的 `h/v` 是整幅画面的块数。
- 预设渲染耗时（1920×1080，帧 0）：约 1.4–8.6s/张；`run_nemo_plans.py` 全量约 5 分钟（`fx2d_glitch_vhs` 的 VHS 噪声最慢）。
