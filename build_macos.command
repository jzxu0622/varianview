#!/bin/bash
# Build the macOS app:  apps/macos/varianview.app
# Double-click this file in Finder (or run:  bash build_macos.command).
# Python: the conda env "varian" if it exists, else a private conda-forge env (if conda is installed),
# else a venv made from Python 3.10+ (https://www.python.org/downloads/).
# The build environment and temporary files go to ~/Library/Caches/varianview-build.
cd "$(dirname "$0")" || exit 1
ROOT="$(pwd)"
WORK="$HOME/Library/Caches/varianview-build"
fail() { echo; echo "$1"; read -r -p "Press Enter to close"; exit 1; }
CONDA_BASES=("$HOME/miniconda3" "$HOME/anaconda3" "$HOME/miniforge3" "/opt/miniconda3" "/opt/anaconda3"
             "/opt/homebrew/Caskroom/miniconda/base" "/opt/homebrew/Caskroom/miniforge/base" "/usr/local/miniconda3")
PY=""
for base in "${CONDA_BASES[@]}"; do
  if [ -x "$base/envs/varian/bin/python" ]; then PY="$base/envs/varian/bin/python"; break; fi
done
[ -z "$PY" ] && [ -x "$WORK/env/bin/python" ] && PY="$WORK/env/bin/python"
[ -z "$PY" ] && [ -x "$WORK/venv/bin/python" ] && PY="$WORK/venv/bin/python"
if [ -z "$PY" ]; then
  CONDA=""
  for base in "${CONDA_BASES[@]}"; do
    if [ -x "$base/bin/conda" ]; then CONDA="$base/bin/conda"; break; fi
  done
  [ -z "$CONDA" ] && CONDA="$(command -v conda)"
  if [ -n "$CONDA" ]; then
    echo "Creating the build environment with conda (first run only) ..."
    "$CONDA" create -y -q -p "$WORK/env" --override-channels -c conda-forge python=3.12 pip || fail "conda failed."
    PY="$WORK/env/bin/python"
  else
    SYS=""
    for c in python3.13 python3.12 python3.11 python3.10 python3; do
      if command -v $c >/dev/null && $c -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then SYS=$c; break; fi
    done
    [ -n "$SYS" ] || fail "Python 3.10 or newer is required. Install it from https://www.python.org/downloads/ and run this again."
    "$SYS" -m venv "$WORK/venv" || fail "Could not create the build environment."
    PY="$WORK/venv/bin/python"
  fi
fi
echo "Using Python:  $PY"
export PYTHONNOUSERSITE=1
unset PYTHONPATH
"$PY" -m pip install --upgrade --quiet pip
"$PY" -m pip install --quiet -r "$ROOT/source/requirements.txt" pyinstaller pillow || fail "pip failed."
"$PY" -m PyInstaller --noconfirm --clean --log-level WARN --distpath "$ROOT/apps/macos" --workpath "$WORK/work" \
  "$ROOT/source/packaging/varianview.spec" || fail "Build failed - see the messages above."
rm -rf "$ROOT/apps/macos/varianview"          # intermediate folder; the app is varianview.app
echo
echo "Done:  $ROOT/apps/macos/varianview.app   (drag it to Applications if you like)"
echo "Optional, once:  bash install_command.sh   (adds the 'varianview' terminal command)"
read -r -p "Press Enter to close" || true
