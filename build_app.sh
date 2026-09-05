#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

# Keep venv off iCloud — deleting/syncing .venv there is extremely slow.
VENV="${REMILIA_VENV:-$HOME/.cache/remilia/venv}"
PIP_INDEX="${REMILIA_PIP_INDEX:-https://pypi.tuna.tsinghua.edu.cn/simple}"
LOCAL_BUILD_ROOT="${REMILIA_BUILD_ROOT:-$HOME/.cache/remilia/build}"
WORK_DIR="$LOCAL_BUILD_ROOT/work"
OUTPUT_DIR="$LOCAL_BUILD_ROOT/dist"
SIGNED_APP="$OUTPUT_DIR/Remilia.app"

if [[ ! -x "$VENV/bin/python" ]]; then
  if command -v python3.13 >/dev/null 2>&1; then
    PY=python3.13
  elif [[ -x /opt/anaconda3/bin/python3.12 ]]; then
    PY=/opt/anaconda3/bin/python3.12
  else
    PY=python3
  fi
  "$PY" -m venv "$VENV"
fi
"$VENV/bin/pip" install -i "$PIP_INDEX" --trusted-host pypi.tuna.tsinghua.edu.cn \
  -r requirements-dev.txt

# Build and sign outside iCloud. Finder metadata on an iCloud path can invalidate
# an otherwise correct macOS code signature while codesign is still running.
mkdir -p "$WORK_DIR" "$OUTPUT_DIR" dist
PYINSTALLER_CONFIG_DIR="$LOCAL_BUILD_ROOT/pyinstaller-cache" \
  "$VENV/bin/pyinstaller" --noconfirm --clean \
  --workpath "$WORK_DIR" --distpath "$OUTPUT_DIR" remilia.spec

# iCloud / Finder xattrs can break codesign
xattr -cr "$SIGNED_APP"
SIGN_IDENTITY="${REMILIA_CODESIGN_IDENTITY:--}"
if [[ "$SIGN_IDENTITY" == "-" ]]; then
  codesign --force --deep -s - "$SIGNED_APP"
  echo "Signed locally with an ad-hoc identity."
else
  codesign --force --deep --options runtime --timestamp \
    --sign "$SIGN_IDENTITY" "$SIGNED_APP"
  codesign --verify --deep --strict --verbose=2 "$SIGNED_APP"
  echo "Signed with: $SIGN_IDENTITY"

  if [[ -n "${REMILIA_NOTARY_PROFILE:-}" ]]; then
    ARCHIVE="$OUTPUT_DIR/Remilia-notarization.zip"
    ditto -c -k --keepParent "$SIGNED_APP" "$ARCHIVE"
    xcrun notarytool submit "$ARCHIVE" \
      --keychain-profile "$REMILIA_NOTARY_PROFILE" --wait
    xcrun stapler staple "$SIGNED_APP"
    xcrun stapler validate "$SIGNED_APP"
    echo "Notarization succeeded."
  fi
fi
codesign --verify --deep --strict "$SIGNED_APP"

# Keep the signed app outside iCloud and expose a convenient local symlink.
# The zip is the portable artifact to upload to GitHub Release.
rm -rf "dist/Remilia.app"
rm -f "dist/Remilia-macOS.zip"
ln -s "$SIGNED_APP" "dist/Remilia.app"
ditto -c -k --sequesterRsrc --keepParent "$SIGNED_APP" "dist/Remilia-macOS.zip"

echo ""
echo "Built: $SIGNED_APP"
echo "Local shortcut: $(pwd)/dist/Remilia.app"
echo "Release archive: $(pwd)/dist/Remilia-macOS.zip"
echo "Settings: ~/Library/Application Support/Remilia/settings.json"
