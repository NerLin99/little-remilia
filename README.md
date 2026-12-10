# Remilia / 小蕾米桌宠（macOS）

原 Windows 版蕾米桌宠的 **macOS 移植版**。

## 原作者注明

| | |
|------|------|
| **原作者** | [ZanyZebra](https://space.bilibili.com/3493128021478349/)（bilibili） |
| **原作品** | Windows 版蕾米 / 小蕾米桌宠（资源与交互设计归原作者） |
| **本仓库** | macOS 移植与后续功能（悬停陪伴、菜单开关等） |
| **声明** | 本作品免费。若你付费购买，请申请退款。 |

无边框透明桌宠，不占用 Dock（`LSUIElement`），可置顶并出现在每个桌面 Space / 全屏应用上。

---

## 普通用户：直接运行

从 [GitHub Release](https://github.com/NerLin99/little-remilia/releases) 下载 **`Remilia-macOS.zip`**：

1. 下载最新 Release 里的 `Remilia-macOS.zip` 并解压
2. **双击即可运行**，无需安装 Python，也无需执行其它脚本

> 只需这一个 `.app`；仓库源码里不再附带构建产物。

### 若系统提示「无法验证开发者」

本应用默认未做 Apple 公证。第一次打开可以：

- 右键点击 `Remilia.app` → **打开** → 仍要打开
- 或到 **系统设置 → 隐私与安全性** 中允许打开

退出请右键小蕾米 → **退出**（没有 Dock 图标）。

---

## 功能

- 拖拽移动、单击反应、双击切换表情、滚轮缩放
- 画画动画结束后弹出随机作品
- 悬停气泡：陪伴时长（今天 / 一共）+ 随机碎碎念
- 按时段问候（早 / 中 / 晚）；久坐会换一句台词或表情
- 根据角色原有语气重写日常问候与搭话，并以“绳匠”称呼玩家
- 可在菜单中开关：
  - **始终置顶**
  - **透明区域点击穿透**（只让角色可见像素接收鼠标）
  - **安静模式**（暂停主动问候、提醒和自动动作）
  - **启动时问候**
  - **自动画画**（隔一段时间自己掏笔）
  - **离开回来打招呼**（锁屏/唤醒后欢迎回来）
  - **休息提醒**（默认每 45 分钟轻提示一句）
- 可选择自动画画和休息提醒的时间间隔
- 可跟随 Cursor / Codex / DSH 的任务状态：工作中、等待确认、本轮结束、出错
- 启动时会检查动画、画作和偏移配置，错误会写入轮转日志

### 跟随 Agent

右键菜单 **跟随 Agent** 可选：同时跟随、只跟随 Cursor、只跟随 Codex、只跟随 DSH、关闭跟随。还可以固定到某一个项目。

- **Cursor**：读取 `~/.agent_traffic_light/status.json`（由 [Cursor Agent Status](https://github.com/NerLin99/Cursor-Agent-Status) 一类 hook 写入），并对照当前打开的 Cursor 窗口，已关闭项目的残留记录不会继续显示。只跟随 Cursor 时，这些窗口里的 Codex 思考也会带动桌宠。
- **Codex**：读取本地 `~/.codex/sessions/` 会话文件。思考阶段会显示为工作中；同一项目如果又开始新的一轮，不再被上一轮的「本轮结束」挡住。长时间执行或等待审批会保留最后状态；已结束的历史会话不会一直占着显示。
- **DSH**：读取 `~/.dsh/storages/session_projcache/sessions/` 的会话投影。进行中的回合、待回答问题、待确认变更会显示；空白会话和已归档会话会忽略，过久的已结束回合会自动收起。
- 三个来源的气泡都尽量放在一行：来源、项目、模型、推理强度。只有打开闪电（fast）时才在末尾加 ⚡️。Cursor 读当前对话的模型配置；Codex 读会话设置，缺了再看当前选择；DSH 读会话的模型选择，模型名里带 flash 视为闪电。
- 需要你确认时会换成提醒表情并显示气泡；单击可标记「本轮已查看」。手动画画、点击反应和待机小动作仍可进行，不会被 Agent 工作卡住。

菜单里的 **模拟 Agent** 只用于本地调试，不读取真实 Cursor / Codex / DSH。

---

## 操作

| 操作 | 效果 |
|------|------|
| 左键拖拽 | 移动 |
| 左键单击 | 随机表情反馈 |
| 左键双击 | 切换表情 |
| 滚轮 | 缩放 |
| 鼠标悬停 | 显示陪伴时长 / 碎碎念 |
| 右键 → 画画 | 绘画动画，然后弹出随机作品 |
| 右键 → 重置位置和大小 | 回到主屏右下角，缩放 100% |
| 右键 → 始终置顶 | 置顶，并在所有 Space 显示 |
| 右键 → 透明区域点击穿透 | 不阻挡角色透明像素下方的窗口 |
| 右键 → 安静模式 | 暂停主动打扰，手动互动仍然可用 |
| 右键 → 自动画画 | 开关自动画画 |
| 右键 → 自动画画间隔 | 选择随机画画的时间范围 |
| 右键 → 离开回来打招呼 | 开关锁屏/唤醒问候 |
| 右键 → 休息提醒 | 开关久坐轻提示 |
| 右键 → 休息提醒间隔 | 选择 25 / 45 / 60 / 90 分钟 |
| 右键 → 跟随 Agent | 选择同时跟随 / 只跟随 Cursor / 只跟随 Codex / 关闭跟随 |
| 右键 → 跟随 Agent → 固定项目 | 只显示某一个项目 |
| 右键 → 跟随 Agent → 标记本轮已查看 | 收起「本轮回复已结束」提醒 |
| 右键 → 模拟 Agent | 用假数据调试表情与气泡（开发用） |
| 右键 → 复制诊断信息 | 复制版本、资源状态和日志位置 |
| 右键 → 关于 | 作者信息与陪伴时长 |
| 右键 → 退出 | 保存并退出 |

设置文件：

- 打包版 `.app`：`~/Library/Application Support/Remilia/settings.json`
- 源码运行：项目目录下的 `settings.json`

日志文件：`~/Library/Application Support/Remilia/remilia.log`（最多保留 4 个约 1 MB 的日志文件）。

---

## 开发者：从源码运行

环境：macOS 13+，Python 3.12+（推荐 3.13）。

依赖版本已锁定；`requirements.txt` 是运行依赖，`requirements-dev.txt` 额外包含打包工具。

```bash
./start.command
```

若本地已有 `dist/Remilia.app`，`start.command` 会优先打开它。强制用源码：

```bash
REMILIA_USE_PYTHON=1 ./start.command
```

或在已经装好依赖的 conda 环境里：

```bash
python main.py
```

### 打包 `.app`

```bash
./build_app.sh
```

`./build_app.sh` 会把 `Remilia.app` 和用于上传 Release 的 `Remilia-macOS.zip` 写到项目的 `dist/`。它们都**不要提交进 Git 仓库**。

分发时使用 `dist/Remilia-macOS.zip`。

打包使用当前激活的 Python，并默认从清华 PyPI 镜像安装 `requirements-dev.txt`。

默认构建使用本地 ad-hoc 签名。拥有 Developer ID 证书时可以正式签名：

```bash
REMILIA_CODESIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)" ./build_app.sh
```

若已通过 `xcrun notarytool store-credentials` 创建钥匙串配置，还可以同时公证：

```bash
REMILIA_CODESIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)" \
REMILIA_NOTARY_PROFILE="remilia-notary" ./build_app.sh
```

### 测试与自动构建

```bash
python3 -m unittest discover -v
```

GitHub Actions 会在推送和 PR 时运行测试、构建并上传 `.app` 压缩包；推送 `v*` 标签时会自动创建 GitHub Release。

---

## 目录结构

```
.
├── main.py            # 程序入口（转发到 remilia.app.main）
├── remilia/           # 源码包
│   ├── app.py         # 组装 QApplication 与桌宠
│   ├── pet_widget.py  # 桌宠窗口与交互
│   ├── agent_state.py # 多来源 Agent 任务存储与聚焦
│   ├── cursor_adapter.py  # 读取 Cursor 本地 status.json
│   ├── codex_adapter.py   # 读取 Codex 本地会话 JSONL
│   ├── dsh_adapter.py     # 读取 DSH session_projcache
│   ├── presentation.py    # 根据本地动作 + Agent 状态选择 GIF / 气泡
│   ├── behavior.py    # 陪伴计时 / 文案纯逻辑
│   ├── preferences.py # 设置校验与时间间隔预设
│   ├── resources.py   # 素材清单与完整性检查
│   ├── diagnostics.py # 可复制的诊断信息
│   ├── state.py       # 绘画流程与 Agent 状态枚举
│   ├── settings.py    # 配置读写（原子写）
│   ├── macos.py       # macOS 原生适配
│   ├── logging.py     # 统一日志
│   ├── content/       # dialogue.py 文案与纯函数
│   └── widgets/       # 气泡、画作弹窗与右键菜单
├── start.command      # 启动（优先 dist/.app，否则源码）
├── build_app.sh       # 打包 Remilia.app
├── remilia.spec       # PyInstaller 配置
├── requirements.txt
├── requirements-dev.txt
├── tests/             # 无 GUI 依赖的单元测试
├── offsets.json       # GIF 位置偏移
├── assets/            # gif / pics / 图标
├── build/             # 打包中间产物（gitignore）
└── dist/              # 打包输出（gitignore）
```

---

## English

### Credits

- **Original author:** [ZanyZebra](https://space.bilibili.com/3493128021478349/) (bilibili) — Windows Remilia desktop pet
- **This repo:** macOS port and later features
- Free software — if you paid for it, request a refund

### End users

Download **`Remilia-macOS.zip`** from the latest [GitHub Release](https://github.com/NerLin99/little-remilia/releases), extract it, then double-click `Remilia.app`. No Python install required.

If macOS blocks an unsigned app: right-click → **Open**, or allow it under **System Settings → Privacy & Security**. Quit from the pet’s right-click menu (no Dock icon).

### Features

Drag, click reactions, double-click expressions, scroll to scale, drawing + random artwork popup, hover companionship tips, time-of-day greetings, quiet mode, precise transparent hit areas, configurable auto-draw / rest intervals, welcome-back messages, rotating diagnostics logs, and optional Cursor / Codex / DSH task following (working, waiting for confirmation, turn finished, error). Bubbles also show the current model and reasoning effort, and append ⚡️ only when fast mode is on.

### Develop

macOS 13+, Python 3.12+.

```bash
./start.command
# or force source:
REMILIA_USE_PYTHON=1 ./start.command
```

Build:

```bash
./build_app.sh   # → dist/Remilia.app
```

Test:

```bash
python3 -m unittest discover -v
```

Distribute `dist/Remilia-macOS.zip`. Settings live in `~/Library/Application Support/Remilia/settings.json` for the packaged app.
