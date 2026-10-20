#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

# Use the active interpreter (a conda env). Do not create a private venv.
PY="${REMILIA_PYTHON:-python3}"
PIP_INDEX="${REMILIA_PIP_INDEX:-https://pypi.tuna.tsinghua.edu.cn/simple}"
WORK_DIR="${REMILIA_BUILD_ROOT:-$PWD/build}"
OUTPUT_DIR="${REMILIA_DIST_ROOT:-$PWD/dist}"
SIGNED_APP="$OUTPUT_DIR/Remilia.app"

if ! "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)'; then
  echo "Python 3.12+ is required. Activate the conda env, or set REMILIA_PYTHON." >&2
  exit 1
fi
pip_args=(-m pip install -i "$PIP_INDEX" -r requirements-dev.txt)
case "$PIP_INDEX" in
  *pypi.tuna.tsinghua.edu.cn*)
    pip_args+=(--trusted-host pypi.tuna.tsinghua.edu.cn)
    ;;
esac
"$PY" "${pip_args[@]}"

mkdir -p "$WORK_DIR" "$OUTPUT_DIR"
PYINSTALLER_CONFIG_DIR="$WORK_DIR/pyinstaller-cache" \
  "$PY" -m PyInstaller --noconfirm --clean \
  --workpath "$WORK_DIR" --distpath "$OUTPUT_DIR" remilia.spec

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

# The zip is the portable artifact to upload to GitHub Release.
rm -f "$OUTPUT_DIR/Remilia-macOS.zip"
ditto -c -k --sequesterRsrc --keepParent "$SIGNED_APP" "$OUTPUT_DIR/Remilia-macOS.zip"

echo ""
echo "Built: $SIGNED_APP"
echo "Release archive: $OUTPUT_DIR/Remilia-macOS.zip"
echo "Settings: ~/Library/Application Support/Remilia/settings.json"
