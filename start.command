#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

# Recommended: packaged app (avoids iCloud path + Qt plugin issues)
if [[ -d "dist/Remilia.app" && "${REMILIA_USE_PYTHON:-}" != "1" ]]; then
  exec open "$PWD/dist/Remilia.app"
fi

if [[ ! -d .venv ]]; then
  /opt/homebrew/bin/python3.13 -m venv .venv
  .venv/bin/pip install -r requirements.txt
fi

exec .venv/bin/python main.py
