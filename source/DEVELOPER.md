# varianview — developer notes

The user guide is `../README.md`. This file covers features in detail, the data conventions, the code and the packaging.

## Features

### Scan list
- Lists every scan with its folder name, comment (or the study.xml title), sequence, start time and `slices×images`.
- Click a column header to sort; the default is acquisition order.
- The filter box matches the name, comment and sequence.
- Scans without reconstructed images (such as `prescan_power`) are shown in grey and open in the raw-data view.

### Image view
- **View:** a montage of all slices (default), a montage of all images (labelled with b-value), or a single frame.
- **Per row:** images per row in montages. *Auto* picks the number that makes the images largest for the current window size, and re-tiles when you resize the window.
- Pixels are shown at their physical aspect ratio (EPI pixels are not square).
- The histogram on the right sets window/level. **Auto W/L** fits the current frame; **Lock W/L** keeps the setting when switching scans.
- Colormaps, rotate and flip. Rotate/flip is remembered per sequence and orientation.
- Hovering shows the pixel value.
- Sliders for slice (with its location), image (with array element, b-value and dro/dpe/dsl) and echo.
- Keyboard: ←/→ changes image, ↑/↓ changes slice (with the image focused). Ctrl+↑/↓ moves to the previous/next scan.

### Raw data (fid)
- Shows the log-magnitude of the k-space traces per block.
- When a block has a single trace (prescan), shows a plot of |S|, real and imaginary instead.

### Parameter tabs
- **Key parameters:** a curated, editable list (see below). Values are converted to convenient units (TR/TE in ms, FOV in mm, …).
  - Derived values include OGSE frequency = ncycles / tdelta, waveform type, matrix, voxel size, slice spacing, distinct b-values, number of directions, and the b-value of the displayed image.
- **Arrayed:** one row per array element, with b, image, dro/dpe/dsl, the other arrayed parameters and the b-matrix.
  - Grey rows are EPI reference scans.
  - Selecting a row shows that image, and the image slider highlights its row.
- **All procpar:** every parameter, searchable (by name or value). Right-click a parameter to add it to the key parameters.
- **Files:** the current image's FDF header, plus the scan's `text`, `log`, raw procpar and study.xml entry.

### Other features
- **Study overview** (View ▸ Study overview, Ctrl+T): one row per scan, one column per key parameter. It is sortable and filterable; double-click a row to open that scan. You can export it to CSV or copy it.
- **Key parameters…** (View menu, Ctrl+K): add, remove, reorder and relabel the parameters shown in the Key parameters tab and the overview. Each entry is either a procpar name with an optional unit and scale factor, or a built-in derived value. The list is saved per user (`key_params.json` next to the settings file, see below); **Reset to defaults** restores the shipped list (`varianview/default_key_params.json`).
- **Export:**
  - File ▸ Export scan to NIfTI (Ctrl+E), or Export all scans.
  - The current image as PNG.
  - The current table as CSV. Ctrl+C copies selected table cells.

## Notes on the data conventions used

- **Real images and reference scans.** The `image` array marks real images with 1. The values 0, −1 and −2 are EPI reference scans and can be interleaved, for example `0 -2 -1 1 -1 1 …`. The k-th FDF image (`array_index` k) is the k-th element with `image == 1`.
- **b-values come from procpar, not the FDF headers.** The `bvalue` written into FDF headers by VnmrJ recon is shifted by one element. For example, in `epip_ogse_mouse_07`, image 1 has dro = dpe = dsl = 0 but a header b of 250. The browser uses procpar `bvalue` and lines it up by its length:
  - one value: the same b for every image
  - one value per real image
  - one value per array element
- **OGSE.** `shapex` gives the waveform: `tcos_delta40_n2` is trapezoid-cosine, 40 ms, 2 cycles; `tsin_…` is trapezoid-sine; `diff1` is PGSE. The OGSE frequency is `ncycles / tdelta`. Diffusion-only values are left blank when `diff = 'n'`.
- **FDF image axes.** Matrix dimension 1 is phase encode and dimension 2 is readout. Images are shown as stored (dimension 1 across the screen); use rotate/flip to match the VnmrJ display.
- **NIfTI export.**
  - Voxel axes are (phase encode, readout, slice[, image]).
  - The affine is in the Varian magnet frame (mm), from the FDF `orientation`/`location`, with no subject-position conversion. Slice positions and voxel sizes are correct, but anatomical left/right labels are not verified.
  - `.bvec` holds (dpe, dro, dsl) normalised, along the voxel axes.
  - A `.json` sidecar stores the key parameters and the full procpar.
  - 3-plane scouts are written as one file per plane.
- The app never writes into the data folders.

## Settings

Settings are stored in one INI file per user, with `key_params.json` beside it:

| OS | Location |
|---|---|
| Linux, macOS | `~/.config/varianview/varianview.ini` |
| Windows | `%APPDATA%\varianview\varianview.ini` |

The INI file holds recent folders, window layout, rotate/flip per sequence and the montage "Per row" choice.

## Development

```bash
conda env create -f environment.yml      # once (env "varian"); run in this source/ folder
conda activate varian
python -m varianview [folder ...]        # run from source
pytest -q                                # 24 tests; needs the example data (see below); GUI test runs offscreen
```

The tests look for the example data in `$VARIAN_DATA_DIR`, or in the nearest folder named `data` above `tests/` that contains `B16_m01_invivo_20240503_01`. Without it they are skipped.

| Path | Purpose |
|---|---|
| `varianview/procpar.py` | procpar/studypar reader, `parse_array_spec` |
| `varianview/fdf.py` | FDF header and image reader; `load_fdf_dir` builds `[echo, image, slice, rows, cols]` stacks |
| `varianview/fid.py` | memory-mapped fid reader |
| `varianview/study.py` | scan discovery (study root or `data/`), study.xml, sorting, opening a scan folder |
| `varianview/params.py` | key-parameter specs, derived values, b-value alignment, arrayed table |
| `varianview/nifti_export.py` | NIfTI, bval/bvec and JSON export |
| `varianview/gui/` | PyQt6 user interface |
| `varianview/default_key_params.json` | shipped key-parameter list |
| `requirements.txt` | runtime dependencies (used by the build scripts) |
| `packaging/varianview.spec` | PyInstaller recipe: one file on Linux/Windows, `varianview.app` on macOS |
| `packaging/varianview_app.py` | entry script for PyInstaller |
| `packaging/icon_1024.png` | app icon (PyInstaller converts it to .ico / .icns) |

## Packaging

The build scripts in the top folder each create a build environment and run PyInstaller. They write to `apps/<os>/`:

| Script | Build environment and temporary files |
|---|---|
| `build_linux.sh` | `~/.cache/varianview-build` |
| `build_windows.bat` | `%LOCALAPPDATA%\varianview-build` |
| `build_macos.command` | `~/Library/Caches/varianview-build` |

Each script picks its Python in this order:
1. a conda env named `varian`
2. a private conda-forge env
3. a venv made from python.org Python

A venv made from Anaconda's own Python is avoided on purpose. On Windows it picks up Anaconda's Qt DLLs, PyQt6 then fails to load, and PyInstaller produces an app without Qt. The spec stops with an error if PyQt6 cannot be imported.

Linux note: conda's `pyexpat` needs conda's `libexpat`, which PyInstaller does not bundle by itself, so the spec adds it. Without it, reading `study.xml` fails in the built app.

To check a build without clicking, run:

```bash
apps/linux/varianview <folder> --screenshot out.png
```

It opens the folder, prints any error dialog, saves a picture of the window, and quits. Set `QT_QPA_PLATFORM=offscreen` to run it without a display.

### GitHub releases

`.github/workflows/build.yml` runs the same build scripts on GitHub's Linux (Ubuntu 22.04), Windows and macOS (Apple Silicon) machines and checks that each app starts. For a version tag it then publishes the apps as a GitHub Release, using `.github/release_notes.md` as the release text.

To release a new version:
1. Bump `__version__` in `varianview/__init__.py` and `version` in `pyproject.toml`.
2. Commit, then `git tag v1.0.1 && git push origin main v1.0.1`.
3. The workflow builds the three apps and creates the release.

You can also test the builds without a release: Actions tab → *Build apps* → *Run workflow*. The apps are then attached to the run as artifacts.
