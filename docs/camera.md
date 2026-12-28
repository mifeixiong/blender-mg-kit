# camera — 相机抖动 / 运镜 / 景深（camera 工作流）

对应 AE：**Twitch**（相机抖动）、**EasyCam**（运镜助手）、**Fast Bokeh**（景深/散景）。
三个 op 都可独立 `run`，也可在 `recipe` 里和任意造景 op 组合。全部无头安全、幂等。

| op | 作用 | AE 对应 |
| --- | --- | --- |
| `camera_shake` | 在相机 location/rotation F-Curve 上叠加 Noise 修改器（ADD） | Twitch / Wiggle |
| `camera_move` | 预设运镜，烘焙为带缓动的关键帧（逐关键帧 look-at） | EasyCam 运镜助手 |
| `dof` | 打开相机景深：对焦物体/距离、f-stop、光圈叶片 | Fast Bokeh / Camera Lens Blur |

> **组合顺序**：`camera_move` 会重建相机的 location/rotation 曲线（清掉旧曲线），
> 所以 **先 `camera_move`，后 `camera_shake`**；`dof` 任何时候都可以跑。
> 相机来源：场景已有相机则用已有的（`scene.camera`），没有则由 `rt.get_camera()` 创建默认 3/4 相机。

---

## 1. `camera_shake` — Twitch 风格抖动

在相机的 location（X/Y/Z）和 rotation（Euler X/Y/Z；四元数相机则写 4 个分量）F-Curve 上添加
`FModifier 'NOISE'`，`blend_type='ADD'`，所以**叠加在已有 keyframe 运动之上**，不破坏原动画。

- 如果某通道还没有 F-Curve：先在 `scene.frame_start` / `scene.frame_end` 插入起止关键帧（保持当前姿态），
  再挂噪波 —— 否则噪波会把静止相机"拽"到 0 附近。
- 每个轴有独立的 noise offset/phase/scale 抖动（由 `seed` + `rt.seed` 确定性生成），三轴不会同步移动。
- 重跑幂等：会先移除旧的 `MG_Shake*` 修改器再重建。

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `mode` | enum | `handheld` | `handheld` 轻微手持漂移 / `twitch` 强而快的抖动 / `impact` 一次性冲击后衰减 |
| `strength` | float | `-1` | 位移幅度（米）；`-1` = 用 mode 预设 |
| `rotation` | float | `-1` | 旋转幅度（度）；`-1` = 用 mode 预设 |
| `scale` | float | `-1` | 噪波尺度（帧，Blender Noise 修改器的 Scale；**越小抖动越快越碎**）；`-1` = mode 预设 |
| `speed` | float | `-1` | 频率倍率：实际 scale = `scale / speed`；`-1` = mode 预设 |
| `seed` | int | `0` | 每轴噪波偏移的本地种子（确定性） |
| `channels` | enum | `both` | `both` / `location` / `rotation`，只抖动其中一个通道 |
| `impact_time` | float | `0.0` | 仅 `impact`：冲击发生在 scene.frame_start 之后多少秒 |
| `impact_length` | float | `0.8` | 仅 `impact`：冲击衰减回原运动的时长（秒） |

**mode 预设**（`strength` / `rotation` 单位分别为米 / 度）：

| mode | strength | rotation | scale | depth | 特点 |
| --- | --- | --- | --- | --- | --- |
| `handheld` | 0.04 | 0.35 | 22 | 1 | 缓慢、克制的呼吸感 |
| `twitch` | 0.14 | 3.2 | 1.4 | 1 | 逐帧跳动的强抖动 |
| `impact` | 0.5 | 4.5 | 1.6 | 2 | 限定在 `[impact_time, impact_time+impact_length]` 窗口内，快速起振 + 衰减到 0 |

**示例**

```powershell
python tools/run_mgkit.py run camera_shake --set mode=twitch --set seed=1 `
    --render examples/renders/_shake.png --render-frames 20,21 --json

# impact：1.2 秒后一记冲击，0.6 秒内衰减
python tools/run_mgkit.py run camera_shake --set mode=impact --set impact_time=1.2 --set impact_length=0.6 --json

# 自定义：手持位移 0.08m、旋转 1.5°、频率 ×2
python tools/run_mgkit.py run camera_shake --set mode=handheld --set strength=0.08 --set rotation=1.5 --set speed=2 --json
```

**验收**：`examples/renders/camera_shake_twitch_0020.png` 与 `camera_shake_twitch_0021.png` 是相邻两帧，
主体和方块环整体位移明显（约 20–30 px），`_0060.png` 显示抖动持续叠加在推镜运动上。

**提示 / 限制**

- 旋转幅度是"每个轴"的幅度，实际画面偏移 ≈ `rotation / FOV`（50 mm 约 40° 水平 FOV，1° ≈ 2.5% 画面宽）。
- 抖动由 F-Curve 修改器实现，只在动画求值（`frame_set` / 渲染）时生效；在视口里也能实时看到。
- 逐帧检查位移请渲染相邻帧（如 `--render-frames 20,21`）。
- 噪波频率接近或超过帧率一半（`scale` < 1）时会变成逐帧随机跳变，属正常现象。
- 四元数旋转相机（`rotation_mode='QUATERNION'`）只会在 4 个分量上叠加噪波，效果不如 Euler 直观，建议先转 Euler。

---

## 2. `camera_move` — EasyCam 风格运镜

给定起止位姿，沿路径每 1–4 帧采样一次，**在 Python 里先应用缓动曲线**，再写入
location + rotation_euler 关键帧（采样点之间 LINEAR）；旋转在每个采样点用 look-at 重新烘焙，
所以环绕时目标始终保持在画面中心（不会出现"切线穿模"或约束依赖）。

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `move` | enum | `push_in` | 见下方运镜表 |
| `target` | vector | `[0,0,0]` | 相机注视的点，也是环绕/推拉的中心 |
| `distance` | float | `10` | `origin=default` 时相机到 target 的起始距离（米） |
| `height` | float | `3` | `origin=default` 时相机相对 target 的高度（米，自动夹在 ±0.98·distance 内） |
| `azimuth` | float | `30` | `origin=default` 时的水平方位角（度；0 = 在 -Y 轴上正对 target，正值偏向 +X） |
| `amount` | float | `0.35` | `push_in`/`pull_out`：行进距离占当前距离的比例；`dolly_*`/`crane_*`：位移 = 距离 × amount |
| `angle` | float | `30` | `orbit_left/right`：绕 target 扫过的角度（度）；`whip_pan`：水平甩镜角度（度，正值向右） |
| `lens` | float | `0` | 焦距 mm；`0` = 保持相机当前焦距 |
| `duration` | float | `3.0` | 运动时长（秒，按 `scene.render.fps` 换算帧数） |
| `ease` | enum | `in_out` | `in_out`（smoothstep）/ `in` / `out` / `linear` / `expo_in` / `expo_out` / `expo_in_out` / `sine_in_out` |
| `origin` | enum | `current` | `current`：从相机当前位置出发（在 `start_frame` 处求值）；`default`：按 target/distance/height/azimuth 摆位 |
| `start_frame` | int | `0` | 起始帧；`0` = `scene.frame_start` |

**运镜预设**

| move | 运动 | 用到的量 |
| --- | --- | --- |
| `push_in` | 沿视线向 target 推进 | `amount`（结束距离 = 起始距离 × (1 − amount)，最小保留 5%） |
| `pull_out` | 沿视线远离 target | `amount`（结束距离 = 起始距离 × (1 + amount)） |
| `orbit_left` / `orbit_right` | 绕 target 的竖直轴环绕（相机在左/右侧），全程注视 target | `angle` |
| `dolly_left` / `dolly_right` | 相机沿自身右方向水平平移（横移），继续注视 target（视差变化） | `amount` |
| `crane_up` / `crane_down` | 相机垂直升降，继续注视 target | `amount` |
| `whip_pan` | 机位不动，沿当前视线方向水平甩镜 | `angle`（配合 `ease=expo_out` 更像"甩"） |

**示例**

```powershell
# 从默认机位绕 target 向右环绕 45°，3 秒，in_out 缓动，42mm
python tools/run_mgkit.py run camera_move --set move=orbit_right --set target=[0,0,1.1] --set angle=45 `
    --set origin=default --set distance=15.5 --set height=5.2 --set azimuth=30 --set lens=42 `
    --render examples/renders/_move.png --render-frames 1,46,91 --json

# 在已有相机位置上推近 32%，2.5 秒；再叠加 twitch 抖动
python tools/run_mgkit.py recipe examples/recipes/camera_shake_twitch.json
```

**验收**：`examples/renders/camera_move_orbit_0001.png`（起始）→ `_0046.png`（中段）→ `_0091.png`（结束）：
相机从 30° 方位绕到 75°，三个发光球始终居中，方块环的透视随环绕连续变化。

**提示 / 限制**

- `origin=current` 时相机会在第 1 帧重新对准 `target`；如果只想沿当前视线推进且不改变构图，
  请把 `target` 设成相机当前注视点，或直接用 `origin=default` 摆位。
- 曲线是"烘焙关键帧"（每 1–4 帧一个，LINEAR），与 AE 的"转换为关键帧"类似：精确但不可再编辑缓动曲线；
  如需修改请重跑 op（幂等，会覆盖旧曲线）。
- 缓动作用于路径进度；`orbit_*` 的位置沿圆弧插值（不是首尾直线），旋转逐帧 look-at，无滚转（roll=0）。
- 运动超出 `scene.frame_end` 时会自动把 `scene.frame_end` 延长到结束帧；`start_frame` 之前保持起始位姿。
- 会清除相机原有的 location/rotation 曲线（包括旧抖动），因此先 move 后 shake。
- 相机 `rotation_mode` 会被设为 `XYZ`（Euler），便于逐关键帧烘焙。

---

## 3. `dof` — 景深 / 散景

直接写 `camera.data.dof`：`use_dof=True`、`focus_object` / `focus_distance`、`aperture_fstop`、
`aperture_blades`、`aperture_rotation`、`aperture_ratio`。EEVEE 与 Cycles 均生效；幂等。

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `focus_object` | str | `""` | 按物体名对焦（覆盖 `focus_distance`）；留空 = 不用物体对焦 |
| `focus_distance` | float | `0` | 对焦距离（米）；`0` = 自动（相机正前方到世界原点的投影距离） |
| `fstop` | float | `2.8` | 光圈 f 值；越小景深越浅、散景越大 |
| `blades` | int | `7` | 光圈叶片数（多边形散景）；`0` = 正圆 |
| `rotation` | float | `0` | 叶片旋转角度（度） |
| `ratio` | float | `1.0` | 变形宽银幕光圈比例（1 = 圆形散景） |

**示例**

```powershell
# 对焦到场景里的球体，f/1.4，7 叶光圈
python tools/run_mgkit.py run dof --set focus_object=Prim_Sphere_00 --set fstop=1.4 --set blades=7 --json

# 按距离对焦 6 米，f/1.2
python tools/run_mgkit.py run dof --set focus_distance=6 --set fstop=1.2 --json
```

**验收**：`examples/renders/camera_dof_bokeh.png`（来自 `examples/recipes/camera_dof_bokeh.json`）：
主体橙色球清晰锐利，背景三排彩色发光球化成大小不一的圆形散景，左下角前景光斑提供纵深。

**提示 / 限制**

- 散景需要**对焦平面之外有明亮的小高光/自发光点**；只有漫反射暗背景时只会看到轻微虚化。
  自发光强度建议 6–12（AgX 下过高会全部发白，失去颜色）。
- 景深强度取决于焦距、光圈和主体到背景的距离差：想更夸张用更小的 `fstop`（0.8–1.4）或更近的对焦距离。
- `focus_object` 用物体原点距离（`matrix_world.translation`）作为对焦距离；大物体的表面与原点不一致时，
  可改用 `focus_distance` 手动指定。
- `focus_object` 不存在时抛出参数错误并列出场景中的 mesh 名称，便于纠正。
- 仅作用于当前 `scene.camera`（没有则创建默认相机）。
- EEVEE 的散景用相机抖动实现，默认 `--samples 32` 已足够平滑；低采样时散景边缘可能有噪点。

---

## Recipe

| recipe | 依赖 op | 渲染 | 说明 |
| --- | --- | --- | --- |
| `examples/recipes/camera_move_orbit.json` | `array` + `primitive` + `camera_move` | `camera_move_orbit.png`，frames `[1, 46, 91]` | 方块环 + 三发光球，45° 环绕 |
| `examples/recipes/camera_shake_twitch.json` | `array` + `primitive` + `camera_move` + `camera_shake` | `camera_shake_twitch.png`，frames `[20, 21, 60]` | 推镜 + twitch 抖动，20/21 相邻帧可对比位移 |
| `examples/recipes/camera_dof_bokeh.json` | `primitive` + `array` ×4 + `camera_move` + `dof` | `camera_dof_bokeh.png`，frames `[46]` | 主体对焦 + 三排背景散景 + 前景光斑 |

```powershell
python tools/run_mgkit.py recipe examples/recipes/camera_move_orbit.json
python tools/run_mgkit.py recipe examples/recipes/camera_shake_twitch.json
python tools/run_mgkit.py recipe examples/recipes/camera_dof_bokeh.json
```

## 已知限制汇总

- `camera_move` 会覆盖相机原有 location/rotation 曲线，不保留旧动画（这是运镜 op 的预期行为）。
- `camera_shake` 对已有动画是叠加；但如果相机某通道原本没有曲线，会补一对起止关键帧保持原位。
- 缓动/抖动都依赖 F-Curve 求值：`--save` 的 .blend 里需要按帧播放或渲染才能看到效果（静帧 `--frame N` 可指定帧）。
- 景深不做自动对焦动画（rack focus）：需要变焦请多次调用 `dof` 或在 .blend 中给 `focus_distance` 打关键帧。
