# PyInstaller recipe for varianview.
#   Linux:   one self-contained file   apps/linux/varianview
#   Windows: one self-contained file   apps\windows\varianview.exe
#   macOS:   an application bundle     apps/macos/varianview.app
# Build with the script for your OS in the top folder (build_linux.sh, build_windows.bat, build_macos.command).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

ROOT = Path(SPECPATH).parent                        # the source/ folder
NAME = "varianview"
ICON = str(ROOT / "packaging" / "icon_1024.png")   # converted to .ico / .icns by PyInstaller (needs Pillow)
sys.path.insert(0, str(ROOT))
from varianview import __version__  # noqa: E402

# If PyQt6 cannot be imported here, PyInstaller silently leaves out Qt and the app cannot start, so stop instead.
try:
    from PyQt6 import QtWidgets  # noqa: E402,F401
except ImportError as err:
    hint = ("Missing system libraries? Ubuntu/Debian: sudo apt install libegl1 libgl1 libxkbcommon0 libxcb-cursor0"
            if sys.platform.startswith("linux") else
            "Build with a clean environment (see the comments in build_windows.bat).")
    raise SystemExit(f"PyQt6 cannot be imported by {sys.executable}: {err}\nThe app would not start. {hint}")

datas = collect_data_files("varianview")
for pkg in ("nibabel", "numpy", "pyqtgraph"):
    datas += copy_metadata(pkg)

binaries = []
if sys.platform.startswith("linux"):
    # conda's pyexpat needs conda's libexpat (newer than some system copies); PyInstaller does not bundle it
    lib = Path(sys.base_prefix) / "lib" / "libexpat.so.1"
    if lib.exists():
        binaries.append((str(lib), "."))

a = Analysis(
    [str(ROOT / "packaging" / "varianview_app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=["nibabel", "varianview.nifti_export"],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest", "PyQt5", "PySide2", "PySide6",
              "pyqtgraph.opengl", "pyqtgraph.examples", "pyqtgraph.jupyter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

if sys.platform == "darwin":
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=NAME, console=False, icon=ICON)
    coll = COLLECT(exe, a.binaries, a.datas, name=NAME)
    app = BUNDLE(coll, name=f"{NAME}.app", icon=ICON, bundle_identifier="io.github.jzxu0622.varianview",
                 info_plist={"CFBundleName": NAME,
                             "CFBundleDisplayName": NAME,
                             "CFBundleShortVersionString": __version__,
                             "NSHighResolutionCapable": True,
                             # accept folders dropped on the Dock icon / "Open With" / `open -a varianview folder`
                             "CFBundleDocumentTypes": [{"CFBundleTypeName": "Folder",
                                                        "CFBundleTypeRole": "Viewer",
                                                        "LSItemContentTypes": ["public.folder"],
                                                        "LSHandlerRank": "Alternate"}]})
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name=NAME, console=False, icon=ICON, upx=False)
