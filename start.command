#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

# Prefer the packaged app. REMILIA_USE_PYTHON=1 runs the active conda env instead.
if [[ -d "dist/Remilia.app" && "${REMILIA_USE_PYTHON:-}" != "1" ]]; then
  exec open "$PWD/dist/Remilia.app"
fi

PY="${REMILIA_PYTHON:-python3}"
if ! "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)'; then
  echo "Python 3.12+ is required. Activate the conda env, or set REMILIA_PYTHON." >&2
  exit 1
fi
exec "$PY" main.py
