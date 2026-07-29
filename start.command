#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

# Recommended: packaged app (avoids iCloud path + Qt plugin issues)
if [[ -d "dist/Remilia.app" && "${REMILIA_USE_PYTHON:-}" != "1" ]]; then
  exec open "$PWD/dist/Remilia.app"
fi

# Keep venv off iCloud — same location as build_app.sh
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

exec "$VENV/bin/python" main.py
