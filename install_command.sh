#!/usr/bin/env bash
# Install varianview for the current user (Linux / macOS), once, after building the app:
#   - the terminal command  varianview [folder ...]   (~/.local/bin/varianview), used like mrview:
#         varianview .                        the study you are in
#         varianview epip_ogse_mouse_07.fid   its study, with this scan selected
#   - Linux: an app-menu entry "varianview"
# Usage:  bash install_command.sh          Run it again if you move this folder or the app.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
case "$(uname -s)" in
  Darwin)
    TARGET=""
    for app in "/Applications/varianview.app" "$HOME/Applications/varianview.app" "$ROOT/apps/macos/varianview.app"; do
      if [ -x "$app/Contents/MacOS/varianview" ]; then TARGET="$app/Contents/MacOS/varianview"; break; fi
    done
    [ -n "$TARGET" ] || { echo "varianview.app not found - build it first (build_macos.command)"; exit 1; }
    ;;
  *)
    TARGET="$ROOT/apps/linux/varianview"
    [ -f "$TARGET" ] || { echo "$TARGET not found - build it first (bash build_linux.sh)"; exit 1; }
    chmod +x "$TARGET"
    ;;
esac

BIN="$HOME/.local/bin"
mkdir -p "$BIN"
cat > "$BIN/varianview" <<EOS
#!/bin/sh
# varianview - open Varian study / scan folders:  varianview [folder ...]   (varianview --help)
exec "$TARGET" "\$@"
EOS
chmod +x "$BIN/varianview"
echo "Installed the command:  $BIN/varianview  ->  $TARGET"

if [ "$(uname -s)" != "Darwin" ]; then
  APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  ICONS="${XDG_DATA_HOME:-$HOME/.local/share}/icons"
  mkdir -p "$APPS" "$ICONS"
  cp "$ROOT/source/varianview/icon.png" "$ICONS/varianview.png"
  cat > "$APPS/varianview.desktop" <<EOS
[Desktop Entry]
Type=Application
Name=varianview
Comment=Browse Varian/Agilent VnmrJ MRI data (scans, images, procpar)
Exec="$TARGET" %F
Icon=$ICONS/varianview.png
Terminal=false
Categories=Science;MedicalSoftware;
StartupWMClass=varianview
EOS
  command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" >/dev/null 2>&1 || true
  echo "Installed the app-menu entry:  $APPS/varianview.desktop"
fi

case ":$PATH:" in
  *":$BIN:"*) echo "Try:  varianview --help" ;;
  *)
    RC="$HOME/.zshrc"
    [ "$(basename "${SHELL:-zsh}")" = "bash" ] && RC="$HOME/.bashrc"
    if ! grep -qs '\.local/bin' "$RC"; then
      printf '\n# added by varianview install_command.sh\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "$RC"
      echo "Added ~/.local/bin to your PATH in $RC."
    fi
    echo "Open a new terminal, then try:  varianview --help"
    ;;
esac
