#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -d .venv ]]; then
  /opt/homebrew/bin/python3.13 -m venv .venv
  .venv/bin/pip install -r requirements.txt
fi
.venv/bin/pip install -q pyinstaller

rm -rf build dist
.venv/bin/pyinstaller --noconfirm --clean remilia.spec

# iCloud / Finder xattrs can break codesign
xattr -cr "dist/Remilia.app"
codesign --force --deep -s - "dist/Remilia.app"

echo ""
echo "Built: $(pwd)/dist/Remilia.app"
echo "Drag to /Applications or double-click to run."
echo "Settings: ~/Library/Application Support/Remilia/settings.json"
