#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

# Keep venv off iCloud — deleting/syncing .venv there is extremely slow.
VENV="${REMILIA_VENV:-$HOME/.cache/remilia/venv}"
PIP_INDEX="${REMILIA_PIP_INDEX:-https://pypi.tuna.tsinghua.edu.cn/simple}"

if [[ ! -x "$VENV/bin/python" ]]; then
  if command -v python3.13 >/dev/null 2>&1; then
    PY=python3.13
  elif [[ -x /opt/anaconda3/bin/python3.12 ]]; then
    PY=/opt/anaconda3/bin/python3.12
  else
    PY=python3
  fi
  "$PY" -m venv "$VENV"
  "$VENV/bin/pip" install -i "$PIP_INDEX" --trusted-host pypi.tuna.tsinghua.edu.cn \
    -r requirements.txt
fi
"$VENV/bin/pip" install -q -i "$PIP_INDEX" --trusted-host pypi.tuna.tsinghua.edu.cn pyinstaller

rm -rf build dist
"$VENV/bin/pyinstaller" --noconfirm --clean remilia.spec

# iCloud / Finder xattrs can break codesign
xattr -cr "dist/Remilia.app"
codesign --force --deep -s - "dist/Remilia.app"

echo ""
echo "Built: $(pwd)/dist/Remilia.app"
echo "Drag to /Applications or double-click to run."
echo "Settings: ~/Library/Application Support/Remilia/settings.json"
