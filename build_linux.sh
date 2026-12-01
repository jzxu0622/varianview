#!/usr/bin/env bash
# Build the Linux app:  apps/linux/varianview   (one self-contained file; double-click or run it)
# Usage:  bash build_linux.sh
# Python: the conda env "varian" if it exists, else a private conda-forge env (if conda is installed),
# else a venv made from python3 (Ubuntu: sudo apt install python3-venv). The build environment and
# temporary files go to ~/.cache/varianview-build.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="${XDG_CACHE_HOME:-$HOME/.cache}/varianview-build"
CONDA_BASES=("${CONDA_EXE:+${CONDA_EXE%/bin/conda}}" "$HOME/miniconda3" "$HOME/anaconda3" "$HOME/miniforge3"
             "/opt/miniconda3" "/opt/anaconda3" "/opt/conda")
PY=""
for base in "${CONDA_BASES[@]}"; do
  if [ -n "$base" ] && [ -x "$base/envs/varian/bin/python" ]; then PY="$base/envs/varian/bin/python"; break; fi
done
[ -z "$PY" ] && [ -x "$WORK/env/bin/python" ] && PY="$WORK/env/bin/python"
[ -z "$PY" ] && [ -x "$WORK/venv/bin/python" ] && PY="$WORK/venv/bin/python"
if [ -z "$PY" ]; then
  CONDA=""
  for base in "${CONDA_BASES[@]}"; do
    if [ -n "$base" ] && [ -x "$base/bin/conda" ]; then CONDA="$base/bin/conda"; break; fi
  done
  [ -z "$CONDA" ] && CONDA="$(command -v conda || true)"
  if [ -n "$CONDA" ]; then
    echo "Creating the build environment with conda (first run only) ..."
    "$CONDA" create -y -q -p "$WORK/env" --override-channels -c conda-forge python=3.12 pip
    PY="$WORK/env/bin/python"
  else
    python3 -m venv "$WORK/venv" || { echo "Could not create a Python venv (Ubuntu: sudo apt install python3-venv)."; exit 1; }
    PY="$WORK/venv/bin/python"
  fi
fi
echo "Using Python:  $PY"
export PYTHONNOUSERSITE=1
unset PYTHONPATH
"$PY" -m pip install --quiet --upgrade pip
"$PY" -m pip install --quiet -r "$ROOT/source/requirements.txt" pyinstaller pillow
"$PY" -m PyInstaller --noconfirm --clean --log-level WARN --distpath "$ROOT/apps/linux" --workpath "$WORK/work" \
  "$ROOT/source/packaging/varianview.spec"
chmod +x "$ROOT/apps/linux/varianview"
echo
echo "Done:  $ROOT/apps/linux/varianview"
echo "Optional, once:  bash install_command.sh   (adds the 'varianview' terminal command and an app-menu entry)"
