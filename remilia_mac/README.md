# Remilia Desktop Pet (macOS)

macOS port of the original Windows Remilia pet (author: bilibili ZanyZebra).

## Run

```bash
cd remilia_mac
./start.command
```

Or:

```bash
cd remilia_mac
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

## Controls

| Action | Effect |
|--------|--------|
| Left drag | Move |
| Left click | Reaction |
| Left double-click | Switch expression |
| Scroll wheel | Scale |
| Right-click → Draw | Drawing animation, then random artwork |
| Right-click → Reset | Bottom-right, scale 100% |
| Right-click → Always on top | Pin above windows on every desktop Space |
| Right-click → About | Credits |
| Right-click → Quit | Save and exit |

Settings are saved to `settings.json` (dev) or `~/Library/Application Support/Remilia/settings.json` (app).

## Build .app

```bash
cd remilia_mac
./build_app.sh
```

Output: `dist/Remilia.app`

No Dock icon (LSUIElement). Quit from the right-click menu.
