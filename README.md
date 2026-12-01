# varianview 1.0.0

varianview is a viewer for Varian/Agilent VnmrJ MRI data. Open a study folder and you get:
- the scan list on the left
- the images at the top right
- the parameters at the bottom right: TR, TE, b-values, ncycles, shapex, OGSE frequency, and more

It runs on Linux, Windows and macOS, and needs no Python or installation to use.

## Download

Get the ready-to-run app for your system from the
**[Releases page](https://github.com/jzxu0622/varianview/releases/latest)**:

| OS | File |
|---|---|
| Linux x86-64 | `varianview-…-linux-x86_64.tar.gz` |
| Windows 10/11 | `varianview-…-windows-x86_64.zip` |
| macOS (Apple Silicon) | `varianview-…-macos-arm64.zip` |

**First start**
- **Linux:** extract it, then double-click `varianview` or run `./varianview`.
- **Windows:** unzip, then double-click `varianview.exe`. If SmartScreen warns, click *More info* → *Run anyway*.
- **macOS:** unzip and move `varianview.app` to Applications. The first time, macOS blocks it: go to System Settings → Privacy & Security → *Open Anyway*.

To build the app yourself (Intel Macs, other Linux systems, or a modified version), use the build scripts below.

## What is in this repository

```
varianview/
  README.md                   this guide
  LICENSE                     MIT
  apps/linux/varianview       Linux app     (made by build_linux.sh)
  apps/windows/varianview.exe Windows app   (made by build_windows.bat)
  apps/macos/varianview.app   macOS app     (made by build_macos.command)
  build_linux.sh              build the app for this OS (once per OS)
  build_windows.bat
  build_macos.command
  install_command.sh          optional: 'varianview' command (+ Linux menu entry), Linux/macOS
  install_command.bat         optional: 'varianview' command + Start-menu entry, Windows
  source/                     source code, tests, developer notes (source/DEVELOPER.md)
```

Download it (green *Code* button → *Download ZIP*, or `git clone https://github.com/jzxu0622/varianview`) or copy this folder anywhere. Everything needed to build and run is inside. If you move it after running `install_command`, run `install_command` again.

To use a downloaded release app with `install_command`, put it into `apps/<your OS>/`.

## 1. Build the app (if you did not download it)

| OS | App | To build it yourself (once per OS) |
|---|---|---|
| Linux (x86-64) | `apps/linux/varianview` | `bash build_linux.sh` |
| Windows 10/11 | `apps\windows\varianview.exe` | double-click `build_windows.bat` |
| macOS | `apps/macos/varianview.app` | double-click `build_macos.command` |

A build needs conda (Miniconda / Anaconda / Miniforge) or Python 3.10+ from [python.org](https://www.python.org/downloads/). On Windows, tick "Add python.exe to PATH" when installing Python. The script downloads everything else, takes a few minutes the first time, and writes the app into `apps/`. An app only runs on the OS it was built on.

## 2. Open data

- **Start the app:**
  - Linux: double-click `apps/linux/varianview` (or right-click → *Run as a Program*).
  - Windows: double-click `varianview.exe`.
  - macOS: double-click `varianview.app`; you can drag it to Applications first. The first time, right-click → *Open* if macOS warns about an unidentified developer.
- **Click "Open Varian folder…"** and choose one of:
  - a study folder, e.g. `B16_m01_invivo_20240503_01`
  - one scan folder, e.g. `epip_ogse_mouse_07.fid`; its study opens with that scan selected
  - a folder that contains several studies
- **Or drag a folder** onto the window (macOS: onto the Dock icon).

## 3. Optional: the `varianview` command

| OS | Run once | What you get |
|---|---|---|
| Linux / macOS | `bash install_command.sh` | the `varianview` command; on Linux also an app-menu entry |
| Windows | double-click `install_command.bat` | the `varianview` command and a Start-menu entry |

Then, in a terminal, use it like `mrview`:

```
varianview                               start, then click "Open Varian folder…"
varianview .                             the study you are in
varianview B16_m01_invivo_20240503_01    a study folder
varianview epip_ogse_mouse_07.fid        its study, with this scan selected
varianview ~/data/*_01                   several studies in one list
varianview . &                           keep the terminal free (Linux/macOS)
varianview --help
```

## Quick tour

**Scan list**
- Shows each scan's name, comment, sequence, time and slices×images.
- Click a header to sort, or type in the box to filter.

**Images**
- **View:** a slice montage (default), an image montage (shows the b-value of each image), or a single frame.
- **Per row:** how many images per row. *Auto* fills the window.
- **Sliders:** slice and image (each image shows its b-value and gradient direction).
- **Window/level:** use the histogram on the right; *Auto W/L* fits the current frame.
- Rotate/flip, colormaps.
- **Keys:** ←/→ image, ↑/↓ slice, Ctrl+↑/↓ previous/next scan.

**Parameter tabs**
- **Key parameters:** the list you choose with Ctrl+K.
- **Arrayed:** one row per array element; click a row to show that image.
- **All procpar:** every parameter, searchable.
- **Files:** the fdf header, text, log and procpar.

**Toolbar and menus**
- **Study overview** (Ctrl+T): all scans side by side; export to CSV.
- **Export NIfTI** (Ctrl+E): writes `.nii.gz`, `.bval`/`.bvec` and a `.json` file. File ▸ Export all scans does a whole study.

**Notes**
- b-values come from procpar. The `bvalue` in VnmrJ `.fdf` headers is shifted by one image.
- The app never changes your data folders.

More detail: `source/DEVELOPER.md`.
