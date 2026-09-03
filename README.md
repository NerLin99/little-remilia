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

从 [GitHub Release](https://github.com/NerLin99/little-remilia/releases) 下载 **`Remilia.app`**：

1. 下载最新 Release 里的 `Remilia.app`（压缩包解压后即可）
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
- 可在菜单中开关：
  - **始终置顶**
  - **自动画画**（隔一段时间自己掏笔）
  - **离开回来打招呼**（锁屏/唤醒后欢迎回来）
  - **休息提醒**（默认每 45 分钟轻提示一句）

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
| 右键 → 自动画画 | 开关自动画画 |
| 右键 → 离开回来打招呼 | 开关锁屏/唤醒问候 |
| 右键 → 休息提醒 | 开关久坐轻提示 |
| 右键 → 关于 | 作者信息与陪伴时长 |
| 右键 → 退出 | 保存并退出 |

设置文件：

- 打包版 `.app`：`~/Library/Application Support/Remilia/settings.json`
- 源码运行：项目目录下的 `settings.json`

---

## 开发者：从源码运行

环境：macOS 13+，Python 3.12+（推荐 3.13）。

```bash
./start.command
```

若本地已有 `dist/Remilia.app`，`start.command` 会优先打开它。强制用源码：

```bash
REMILIA_USE_PYTHON=1 ./start.command
```

或手动：

```bash
# 虚拟环境默认放在 ~/.cache/remilia/venv（避免 iCloud 路径问题）
python3 -m venv ~/.cache/remilia/venv
~/.cache/remilia/venv/bin/pip install -r requirements.txt
~/.cache/remilia/venv/bin/python main.py
```

### 打包 `.app`

```bash
./build_app.sh
```

产物默认在 `dist/Remilia.app`，仅用于本地运行或上传到 Release，**不要提交进 Git 仓库**。

同目录下的 `dist/Remilia/` 是 PyInstaller 中间目录，**分发时只需 `.app`**。

构建脚本会把 venv 放在 `~/.cache/remilia/`，默认使用清华 PyPI 镜像。

---

## 目录结构

```
.
├── main.py            # 程序入口（转发到 remilia.app.main）
├── remilia/           # 源码包
│   ├── app.py         # 组装 QApplication 与桌宠
│   ├── pet_widget.py  # 桌宠窗口与交互
│   ├── behavior.py    # 陪伴计时 / 文案纯逻辑
│   ├── settings.py    # 配置读写（原子写）
│   ├── macos.py       # macOS 原生适配
│   ├── logging.py     # 统一日志
│   ├── content/       # dialogue.py 文案与纯函数
│   └── widgets/       # companion_tip / artwork_popup
├── start.command      # 启动（优先 dist/.app，否则源码）
├── build_app.sh       # 打包 Remilia.app
├── remilia.spec       # PyInstaller 配置
├── requirements.txt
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

Download **`Remilia.app`** from the latest [GitHub Release](https://github.com/NerLin99/little-remilia/releases), then double-click to run. No Python install required.

If macOS blocks an unsigned app: right-click → **Open**, or allow it under **System Settings → Privacy & Security**. Quit from the pet’s right-click menu (no Dock icon).

### Features

Drag, click reactions, double-click expressions, scroll to scale, drawing + random artwork popup, hover companionship tips (today / total + chatter), time-of-day greetings, and optional auto-draw / welcome-back / rest reminders.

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

Ship only `Remilia.app`. Settings live in `~/Library/Application Support/Remilia/settings.json` for the packaged app.
