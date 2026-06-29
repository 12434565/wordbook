#!/bin/zsh
set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_PATH="$PROJECT_DIR/单词本.app"

if [[ ! -d "$APP_PATH" ]]; then
  echo "找不到 $APP_PATH"
  exit 1
fi

TMP_PLIST="${TMPDIR:-/tmp}/vocabbook-dock.$$.plist"
if ! /usr/bin/defaults export com.apple.dock "$TMP_PLIST" >/dev/null 2>&1; then
  cat > "$TMP_PLIST" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>persistent-apps</key>
  <array/>
</dict>
</plist>
PLIST
fi

/usr/bin/python3 - "$APP_PATH" "$TMP_PLIST" <<'PY'
from __future__ import annotations

import plistlib
import sys
from pathlib import Path

app_path = Path(sys.argv[1]).resolve()
plist_path = Path(sys.argv[2])

with plist_path.open("rb") as handle:
    dock = plistlib.load(handle)

persistent_apps = dock.setdefault("persistent-apps", [])

def item_path(item: dict) -> str:
    file_data = item.get("tile-data", {}).get("file-data", {})
    raw = file_data.get("_CFURLString", "")
    if raw.startswith("file://"):
        return raw.removeprefix("file://")
    return raw

already_added = any(Path(item_path(item)).expanduser() == app_path for item in persistent_apps)
if not already_added:
    persistent_apps.append(
        {
            "tile-data": {
                "file-data": {
                    "_CFURLString": str(app_path),
                    "_CFURLStringType": 0,
                },
                "file-label": "单词本",
            },
            "tile-type": "file-tile",
        }
    )

with plist_path.open("wb") as handle:
    plistlib.dump(dock, handle, fmt=plistlib.FMT_XML, sort_keys=False)

print("already" if already_added else "added")
PY

/usr/bin/defaults import com.apple.dock "$TMP_PLIST"
/bin/rm -f "$TMP_PLIST"
/usr/bin/killall Dock >/dev/null 2>&1 || true

echo "单词本已经在程序坞里。"
