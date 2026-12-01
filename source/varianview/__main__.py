"""Entry point: ``varianview [folder ...]`` or ``python -m varianview [folder ...]``."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__

# harmless Qt platform chatter that would otherwise clutter the terminal
_QUIET = ("propagateSizeHints", "does not support raise()", "Failed to register with host portal",
          "Could not register app ID")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="varianview", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Browse Varian/Agilent VnmrJ MRI data. Each FOLDER can be a study folder, a scan folder\n"
                    "(.fid / .img) or a folder containing several studies.",
        epilog="examples:\n"
               "  varianview                           start empty, then click 'Open Varian folder...'\n"
               "  varianview .                         the study you are in\n"
               "  varianview B16_m01_invivo_20240503_01\n"
               "  varianview epip_ogse_mouse_07.fid    its study, with this scan selected\n"
               "  varianview ~/data/*_01               several studies in one list\n"
               "  varianview . &                       keep using the terminal")
    parser.add_argument("folders", nargs="*", metavar="FOLDER", help="folder(s) to open")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--screenshot", help=argparse.SUPPRESS)   # self-test: save a window grab and quit
    args, qt_args = parser.parse_known_args(argv)
    missing = [f for f in args.folders if not Path(f).expanduser().exists()]
    for f in missing:
        print(f"varianview: no such folder: {f}", file=sys.stderr)
    args.folders = [f for f in args.folders if f not in missing]
    if missing and not args.folders:
        return 1

    import pyqtgraph as pg
    pg.setConfigOptions(imageAxisOrder="row-major", antialias=True)
    from PyQt6.QtCore import QEvent, QObject, QTimer, qInstallMessageHandler
    from PyQt6.QtGui import QIcon
    from PyQt6.QtWidgets import QApplication

    from .gui.main_window import MainWindow

    def message_handler(_mode, _ctx, msg):
        if not any(q in msg for q in _QUIET):
            sys.stderr.write(msg + "\n")
    qInstallMessageHandler(message_handler)

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("varianview")
    app.setApplicationDisplayName("varianview")
    app.setDesktopFileName("varianview")
    here = Path(__file__).parent
    app.setWindowIcon(QIcon(str(here / "icon.png" if (here / "icon.png").is_file() else here / "icon.svg")))
    win = MainWindow()

    class FileOpenFilter(QObject):
        """macOS: folders dropped on the Dock icon or passed with `open -a` arrive as FileOpen events."""
        def eventFilter(self, obj, ev):
            if ev.type() == QEvent.Type.FileOpen:
                path = ev.file() or ev.url().toLocalFile()
                if path:
                    win.open_path(path)
                return True
            return False
    file_filter = FileOpenFilter(app)
    app.installEventFilter(file_filter)

    win.show()
    win.raise_()
    win.activateWindow()
    if args.folders:
        # open after the window is up, so it appears immediately
        QTimer.singleShot(0, lambda: win.open_paths(args.folders))
    if args.screenshot:
        def grab():
            modal = QApplication.activeModalWidget()
            if modal is not None:
                print(f"dialog: {modal.windowTitle()}: {getattr(modal, 'text', lambda: '')()}", flush=True)
                modal.done(0)
            ok = win.grab().save(args.screenshot)
            print(f"screenshot {'saved' if ok else 'FAILED'}: {args.screenshot}", flush=True)
            print(f"opened: {[st.name for st in win.studies]}  selected: {win.scan.name if win.scan else None}",
                  flush=True)
            app.quit()
        QTimer.singleShot(5000, grab)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
