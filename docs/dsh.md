# DSH × Blender 集成指南（blender-mg-kit 如何配合 dsh-blender-plugin）

blender-mg-kit 的第一调用面不是"再起一个 Blender CLI 进程"，而是直接复用
[dsh-blender-plugin](https://github.com/sixtysevenlf/dsh-blender-plugin) 的 Blender 通道：

| 通道 | 何时用 | mgkit 入口 | 特点 |
|---|---|---|---|
| `blender_run(kind="headless")` | 默认：一次生成/批量/长活/无 GUI | `mgkit/adapters/dsh_job.py` | 插件起 fresh `blender -b`；有界队列；产物进 artifacts |
| `blender_py` | 已有 GUI 会话，逐步改、逐步看 | `mgkit/adapters/dsh_live.py` | 持久内核；不重置场景；约 50–100ms/步 |
| `blender_see` | GUI 会话里看画面 | —（配合 `dsh_live`） | 视口/相机/自定义机位 |
| `blender_op` | 3D 建模、材质、audit、导出 | 插件自带 239 ops | 与 `blender-modeling` 技能配合 |
| `blender_run(kind="render")` | 已有纯 3D `.blend` 的声明式渲染 | 先用 mgkit 保存 `.blend` | 独立进程、GPU 槽、多 pass |
| CLI（`tools/run_mgkit.py`） | 人在终端 / CI / 无 DSH 环境 | `mgkit/cli.py` | 每次调用新起 Blender（约 2–4s 启动开销） |

实测插件版本：**dsh-blender-plugin 3.1.0-alpha.2.1**（6 个模型工具：`blender_session` / `blender_op` /
`blender_py` / `blender_see` / `blender_run` / `blender_inspect`）。

## 1. Headless 作业入口：`mgkit/adapters/dsh_job.py`

```text
blender_run(action="submit", kind="headless",
  script_file="E:/code/blender-mg-kit/mgkit/adapters/dsh_job.py",
  args="plan E:/code/blender-mg-kit/examples/nemo/title_card.json",
  outdir="E:/code/out/title",
  out_json="E:/code/out/title/result.json",
  timeout_ms=300000)
```

然后 `blender_run(action="wait", id=...)` → `blender_run(action="collect", id=...)`。

### 1.1 为什么需要专用入口（三个实测坑）

1. **`script_file` 会被插件内联**进临时包装脚本。若入口文件顶层有 `from __future__ import annotations`，
   它不再位于文件最前，Blender 直接 `SyntaxError`。`dsh_job.py` 因此**不写 future import**。
2. **`outdir` 会作为 `--` 后第一个 argv**。`DSH_ARGS` 环境变量（JSON 数组）不含它；
   `dsh_job.py` 优先读 `DSH_ARGS`，否则跳过 argv 里的 `DSH_OUTDIR`。
3. **`MGKIT_RESULT` 不会被解析进 `result.parsed`**。插件只认最后一条 `HEADLESS {json}`；
   `dsh_job.py` 同时打印 `MGKIT_RESULT`（人/CLI 兼容）与最后一行 `HEADLESS`（供 `result.parsed`、`out_json`）。

### 1.2 参数与结果

`args` 子命令：

| args | 说明 |
|---|---|
| `plan <plan.json> [--save x.blend] [--render out.png] [--frame N] [--percent 50] [--state] [--keep-scene]` | 执行 Nemo plan |
| `nemo check` | 环境探测 |
| `nemo state [--project x.blend] [--comp NAME] [--no-keys]` | 读取 comp/图层/效果/关键帧 |
| `nemo catalog effects [word]` / `nemo catalog commands [word]` | 效果/命令目录 |
| `nemo render <out> --project x.blend --comp NAME [--frame N] [--kind MP4 --size 50]` | 静帧/成片 |
| `nemo jsx <file.jsx> [--save out.blend] [--project x.blend]` | 运行 JSX |
| `run <op> [--set k=v ...] [--params JSON] [--render out.png --frame N]` | 旧 3D Set 算子 |
| `recipe <file.json>` | 旧 3D recipe |
| `catalog` / `describe <op>` | 3D op schema |

- 输出：`MGKIT_RESULT {json}` + 最后一行 `HEADLESS {json}`；失败时 `MGKIT_ERROR` + `HEADLESS {"ok":false,...}` + 退出码 1。
- 当 `DSH_OUTDIR` 存在且没有 `--report` 时，结果 JSON 同时写到 `DSH_OUTDIR/result.json`。
- `DSH_OUTDIR` 顶层文件会出现在 `collect` 的 artifacts；plan 的 `render.path`/`save` 建议写到 `outdir` 下
  （或使用仓库内相对路径）。
- `expect` 仍可配合（如 `{"minNewObjects": 1}`）；`bootstrap` 默认开启不影响本入口；`MGKIT_DEBUG=1` 让错误带 traceback。

### 1.3 路径与引号（重要）

- **`args` 里的 Windows 路径用正斜杠**：`E:/code/blender-mg-kit/...`。实测反斜杠会被插件当作转义吃掉
  （`E:\code\...` → `E:code...`）。`script_file`、`outdir`、`out_json`、`workdir` 等独立参数不受影响，
  但统一用正斜杠最稳。
- 含空格的路径：`args` 里用成对引号（插件不拆成对引号内的空格），例如 `--project "E:/My Work/a.blend"`。

## 2. GUI 实时入口：`blender_py` + `mgkit/adapters/dsh_live.py`

先确认有 GUI 会话（`blender_session(action="status")` / `list`）。然后在 `blender_py` 里：

```python
import sys; sys.path.insert(0, r"E:/code/blender-mg-kit")
from mgkit.adapters import dsh_live

dsh_live.status()                     # {"blender","nemo_available","version","effects","scene","objects","comps"}
dsh_live.plan(r"E:/code/blender-mg-kit/examples/nemo/title_card.json")  # 默认不 reset，保留用户场景
dsh_live.state("TitleCard")           # 与 nemo state 相同结构
dsh_live.run("camera_move", {"move": "orbit_right", "duration": 3.0})   # 在当前场景跑一个 3D op
dsh_live.recipe([{"op": "plexus", "params": {"count": 60}}])
dsh_live.render_set(r"E:/code/out/set.png", frame=30)   # 渲染当前 3D 场景（mgkit.render）
```

- `dsh_live.plan` 默认 `keep_scene=True`；要空场景时 `dsh_live.plan(path, reset=True)` 或 plan 内 `"reset": true`。
- 每次 `blender_py` 调用是新的命名空间，但 Blender 进程与场景持久；对象按名字重新获取，模块可缓存 import。
- 写权限受 `blender_session` 的租约/scope 约束；`mgkit` 不自行申请权限。
- 改完用 `blender_py(see=True)` 或 `blender_see(viewpoint="camera")` 看画面；
  动画用 `blender_see(mode="sequence", ...)` 或渲染两个帧对比。
- 重活（>1s，如 3D Set 生成 + 全尺寸渲染）建议转 `blender_run(kind="headless")`。

## 3. 与插件自带能力协作

| 需求 | 用谁 |
|---|---|
| 3D 建模、曲面、装配、材质、audit、交付门 | `blender_op` + `blender-modeling` 技能（`dsh_blender_runtime` 的 `geometry.geo` / `render.material` / `workflow.audit` 等） |
| 3D 程序化动效 Set（Plexus/粒子/光轨/相机/景深） | mgkit 的 18 个 op（`scene3d.ops` 或 `dsh_live.run`） |
| comp/图层/效果/文字/表达式/JSX/成片导出 | Nemo Kit（`mgkit.nemo` plan / `dsh_live.plan`） |
| 最终成片 | Nemo `export`（MP4/ProRes/PNG 序列/音频）；纯 3D 场景可用 `blender_run(kind="render")` |

`examples/cases/` 里的旧建模案例仍通过 `blender_run(kind="headless")` + `dsh_blender_runtime` 运行，
演示了「`dsh_blender_runtime` 建模/材质/audit + mgkit 动效 + 渲染」的协作方式。

## 4. 技能安装（让 DSH agent 自动发现）

```powershell
python tools\install_skill.py            # 复制到 %USERPROFILE%\.dsh\skills\blender-mg-kit
# 或手动：把 skills\blender-mg-kit 复制到 ~/.dsh/skills/
```

技能文件：`skills/blender-mg-kit/SKILL.md`（frontmatter `name: blender-mg-kit`）。
安装后重开 DSH 会话即可在可用技能列表看到 `blender-mg-kit`。
它和插件自带的 `blender-modeling` 技能互补：前者管 Nemo 合成与 mgkit 编排，后者管 3D 建模与验收。

## 5. Windows 隐藏控制台

- `tools/run_mgkit.py`、`tools/install_nemo.py` 起 Blender 子进程时都加了
  `creationflags=CREATE_NO_WINDOW`，不会弹控制台窗口。
- 自己写 PowerShell 包装时：
  ```powershell
  Start-Process -FilePath $blender -ArgumentList @("-b","--python-exit-code","1","-P",$cli,"--","nemo","check") -WindowStyle Hidden -Wait -NoNewWindow
  ```
  或在 Python 里 `subprocess.run(..., creationflags=subprocess.CREATE_NO_WINDOW)`；
  定时/后台任务用 `pythonw.exe` 启动。
- DSH 的 `blender_run` 作业本身由插件以无窗口方式启动，无需额外处理；GUI 通道是用户自己打开的 Blender。

## 6. 典型调用序列（DSH agent）

```text
# 1) 环境确认（一次就够）
blender_run(action="submit", kind="headless",
  script_file="E:/code/blender-mg-kit/mgkit/adapters/dsh_job.py",
  args="nemo check", outdir="E:/code/out/check")
# 2) 查效果键（例如 glow）
... args="nemo catalog effects glow"
# 3) 写/改 plan → 执行并出图
... args="plan E:/code/blender-mg-kit/examples/nemo/title_card.json",
    outdir="E:/code/out/title", out_json="E:/code/out/title/result.json"
# 4) wait → collect → 读图（read_image / blender_see）→ 迭代
# 5) 成片（可选）
... args="nemo render E:/code/out/title.mp4 --project E:/code/blender-mg-kit/examples/nemo/out/title_card.blend --comp TitleCard --kind MP4 --size 100"
```

## 7. 旧 CLI 仍然可用

```powershell
cd E:\code\blender-mg-kit
python tools\run_mgkit.py nemo check
python tools\run_mgkit.py nemo apply examples\nemo\title_card.json --json
python tools\run_mgkit.py nemo state --project examples\nemo\out\title_card.blend --no-keys
python tools\run_mgkit.py nemo catalog effects glow
python tools\run_mgkit.py nemo render out\still.png --project examples\nemo\out\title_card.blend --comp TitleCard --frame 12
python tools\run_mgkit.py run plexus --set count=80 --render out\plexus.png --frame 30 --json
python tools\run_mgkit.py recipe examples\recipes\showcase_plexus_nebula.json --json
```

等价的原始 Blender 调用：`blender -b --factory-startup --python-exit-code 1 -P mgkit/cli.py -- <同样的参数>`；
其中 `nemo *` 命令会在 reset 后自动启用 Nemo 扩展。
