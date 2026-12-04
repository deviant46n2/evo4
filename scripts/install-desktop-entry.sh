#!/usr/bin/env bash
# Install a desktop entry whose paths match this checkout.
set -euo pipefail

SOURCE="${BASH_SOURCE[0]}"
while [[ -L "$SOURCE" ]]; do
    SOURCE_DIR="$(cd -P "$(dirname "$SOURCE")" >/dev/null 2>&1 && pwd)"
    SOURCE="$(readlink "$SOURCE")"
    [[ "$SOURCE" != /* ]] && SOURCE="$SOURCE_DIR/$SOURCE"
done
SCRIPT_DIR="$(cd -P "$(dirname "$SOURCE")" >/dev/null 2>&1 && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." >/dev/null 2>&1 && pwd -P)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APPLICATIONS_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/256x256/apps"
TEMPLATE="$PROJECT_ROOT/desktop/evo.desktop.in"
LAUNCHER="$PROJECT_ROOT/scripts/evo-launch.sh"
DESTINATION="$APPLICATIONS_DIR/evo.desktop"

[[ -f "$TEMPLATE" ]] || { printf 'Desktop template not found: %s\n' "$TEMPLATE" >&2; exit 1; }
[[ -x "$LAUNCHER" ]] || { printf 'Launcher is not executable: %s\n' "$LAUNCHER" >&2; exit 1; }

mkdir -p "$APPLICATIONS_DIR" "$ICON_DIR"
python3 - "$TEMPLATE" "$DESTINATION" "$LAUNCHER" <<'PY'
from pathlib import Path
import sys

template, destination, launcher = map(Path, sys.argv[1:])
text = template.read_text(encoding="utf-8")
exec_path = str(launcher).replace("\\", "\\\\").replace('"', '\\"')
text = text.replace("@EVO_LAUNCHER@", f'"{exec_path}"')
if "@EVO_LAUNCHER@" in text:
    raise SystemExit("desktop entry template contains an unresolved placeholder")
destination.write_text(text, encoding="utf-8")
PY
install -m 644 "$PROJECT_ROOT/desktop/evo-icon.svg" "$ICON_DIR/evo.svg"

if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$DESTINATION"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPLICATIONS_DIR"
fi

printf 'Installed Evo desktop entry: %s\n' "$DESTINATION"
printf 'Launcher: %s\n' "$LAUNCHER"
