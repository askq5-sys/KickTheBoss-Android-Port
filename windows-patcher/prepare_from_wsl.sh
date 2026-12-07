#!/usr/bin/env bash
set -euo pipefail

# Run this from any directory. Original owned game APK is not copied here.
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST="$SCRIPT_DIR/payload"
SRC="${KTB_PAYLOAD_SOURCE:-$HOME/ktb-patcher-work}"
SHELL_TEMPLATE="${KTB_SHELL_TEMPLATE:-$(dirname "$(dirname "$SCRIPT_DIR")")/KTB-shell-template.apk}"

for f in "$SRC/01_compatibility.delta.zip" "$SRC/02_localization.delta.zip" "$SRC/03_offline_store.delta.zip" "$SHELL_TEMPLATE"; do
  if [[ ! -f "$f" ]]; then
    echo "Missing: $f" >&2
    exit 1
  fi
done
mkdir -p "$DEST"
cp "$SRC/01_compatibility.delta.zip" "$DEST/"
cp "$SRC/02_localization.delta.zip" "$DEST/"
cp "$SRC/03_offline_store.delta.zip" "$DEST/"
cp "$SHELL_TEMPLATE" "$DEST/template.apk"

python3 "$SCRIPT_DIR/release_preflight.py" --payload "$DEST"

echo 'Done. Payload contents:'
ls -lh "$DEST"/*.zip "$DEST"/*.apk
echo 'Do not upload the payload to a public GitHub repository without verifying redistribution rights.'
