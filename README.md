# Remilia Desktop Pet / 蕾米桌宠

macOS port of the original Windows Remilia pet (author: [bilibili ZanyZebra](https://space.bilibili.com/)).

原 Windows 版蕾米桌宠的 macOS 移植（原作者：bilibili ZanyZebra）。

---

## English

### Requirements

- macOS 13+
- Python 3.12+ (for running from source), or use the packaged `.app`

### Run

Double-click `start.command`, or:

```bash
./start.command
```

From source:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

If a packaged app already exists, `start.command` prefers `dist/Remilia.app`.  
To force the Python entrypoint: `REMILIA_USE_PYTHON=1 ./start.command`

### Controls

| Action | Effect |
|--------|--------|
| Left drag | Move |
| Left click | Reaction |
| Left double-click | Switch expression |
| Scroll wheel | Scale |
| Right-click → Draw | Drawing animation, then random artwork |
| Right-click → Reset position & size | Bottom-right, scale 100% |
| Right-click → Always on top | Pin above windows on every desktop Space |
| Right-click → About | Credits |
| Right-click → Quit | Save and exit |

Settings: `settings.json` (dev) or `~/Library/Application Support/Remilia/settings.json` (`.app`).

### Build `.app`

```bash
./build_app.sh
```

Output: `dist/Remilia.app`

No Dock icon (`LSUIElement`). Quit from the right-click menu.

The build script keeps the Python venv under `~/.cache/remilia/` (avoids iCloud sync issues) and defaults to the Tsinghua PyPI mirror.

### Layout

```
.
├── main.py           # App entry
├── start.command     # Launcher
├── build_app.sh      # Build Remilia.app
├── remilia.spec      # PyInstaller spec
├── requirements.txt
├── offsets.json      # GIF position offsets
├── assets/           # gif / pics / icon
└── 蕾米桌宠pc/       # Original Windows build (local only, gitignored)
```

---

## 中文

### 环境要求

- macOS 13+
- 从源码运行需要 Python 3.12+；也可以直接用打包好的 `.app`

### 运行

双击 `start.command`，或：

```bash
./start.command
```

源码运行：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

若已存在打包应用，`start.command` 会优先打开 `dist/Remilia.app`。  
强制用 Python 启动：`REMILIA_USE_PYTHON=1 ./start.command`

### 操作

| 操作 | 效果 |
|------|------|
| 左键拖拽 | 移动 |
| 左键单击 | 随机表情反馈 |
| 左键双击 | 切换表情 |
| 滚轮 | 缩放 |
| 右键 → Draw | 绘画动画，然后弹出随机作品 |
| 右键 → Reset position & size | 重置到右下角，缩放 100% |
| 右键 → Always on top | 置顶，并在所有桌面 Space 显示 |
| 右键 → About | 关于 |
| 右键 → Quit | 保存并退出 |

设置文件：开发模式为 `settings.json`；`.app` 为 `~/Library/Application Support/Remilia/settings.json`。

### 打包 `.app`

```bash
./build_app.sh
```

产物：`dist/Remilia.app`

无 Dock 图标（`LSUIElement`），请从右键菜单退出。

构建脚本会把虚拟环境放在 `~/.cache/remilia/`（避免 iCloud 同步拖慢），默认使用清华 PyPI 镜像。

### 目录结构

```
.
├── main.py           # 程序入口
├── start.command     # 启动脚本
├── build_app.sh      # 打包 Remilia.app
├── remilia.spec      # PyInstaller 配置
├── requirements.txt
├── offsets.json      # GIF 位置偏移
├── assets/           # gif / pics / 图标
└── 蕾米桌宠pc/       # 原 Windows 成品（仅本地，已 gitignore）
```
