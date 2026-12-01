"""Main window: scan list on the left, images (top) and parameters (bottom) on the right."""
from __future__ import annotations

import traceback
from pathlib import Path

from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (QApplication, QFileDialog, QLabel, QMainWindow, QMessageBox, QProgressBar, QSplitter,
                             QToolBar)

from .. import __version__
from ..params import ParamContext, key_parameters
from ..study import SCAN_SUFFIXES, Scan, Study, find_studies
from . import settings as S
from .image_panel import ImagePanel
from .key_param_dialog import KeyParamDialog
from .overview_window import OverviewWindow
from .param_panel import ParamPanel, rows_to_csv
from .scan_list import ScanList
from .workers import StackLoader


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("varianview")
        self.resize(1500, 950)
        self.setAcceptDrops(True)
        self.studies: list[Study] = []
        self.scan: Scan | None = None
        self.specs = S.load_specs()
        self.overview: OverviewWindow | None = None

        self.scan_list = ScanList()
        self.scan_list.setMinimumWidth(240)
        self.image_panel = ImagePanel()
        self.param_panel = ParamPanel()
        self.right = QSplitter(Qt.Orientation.Vertical)
        self.right.addWidget(self.image_panel)
        self.right.addWidget(self.param_panel)
        self.right.setStretchFactor(0, 3)
        self.right.setStretchFactor(1, 2)
        self.main = QSplitter(Qt.Orientation.Horizontal)
        self.main.addWidget(self.scan_list)
        self.main.addWidget(self.right)
        self.main.setStretchFactor(0, 0)
        self.main.setStretchFactor(1, 1)
        self.main.setSizes([430, 1070])
        self.right.setSizes([560, 390])
        self.setCentralWidget(self.main)

        self.status_label = QLabel("")
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(200)
        self.progress.setVisible(False)
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.progress)

        self.loader = StackLoader(self)
        self.loader.loaded.connect(self._stack_loaded)
        self.loader.failed.connect(self._stack_failed)
        self.loader.progress.connect(self._load_progress)

        self.scan_list.scanSelected.connect(self.show_scan)
        self.image_panel.imageChanged.connect(self._image_changed)
        self.image_panel.frameChanged.connect(self._frame_changed)
        self.param_panel.elementSelected.connect(self.image_panel.set_image_index)
        self.param_panel.addKeyParamRequested.connect(self._add_key_param)
        self.image_panel.open_btn.clicked.connect(self.open_dialog)

        self._build_menus()
        self._restore_state()

    # ------------------------------------------------------------------ menus
    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        self._act(m, "&Open Study…", self.open_dialog, QKeySequence.StandardKey.Open)
        self.recent_menu = m.addMenu("Open &Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        self._act(m, "Re&load", self.reload, QKeySequence.StandardKey.Refresh)
        m.addSeparator()
        self._act(m, "Export scan to &NIfTI…", self.export_nifti, "Ctrl+E")
        self._act(m, "Export &all scans to NIfTI…", self.export_all_nifti)
        self._act(m, "Export image as &PNG…", self.export_png)
        self._act(m, "Export current &table as CSV…", self.export_table_csv)
        m.addSeparator()
        self._act(m, "&Quit", self.close, QKeySequence.StandardKey.Quit)

        v = mb.addMenu("&View")
        self._act(v, "Study &overview", self.show_overview, "Ctrl+T")
        self._act(v, "&Key parameters…", self.edit_key_params, "Ctrl+K")
        v.addSeparator()
        self._act(v, "Next scan", lambda: self._step_scan(1), "Ctrl+Down")
        self._act(v, "Previous scan", lambda: self._step_scan(-1), "Ctrl+Up")

        h = mb.addMenu("&Help")
        self._act(h, "&About", self.about)

        tb = QToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        for text, slot, tip in (("Open folder…", self.open_dialog, "Open a Varian study / scan folder (Ctrl+O)"),
                                ("Reload", self.reload, "Re-read the current study from disk (F5)"),
                                ("Study overview", self.show_overview, "All scans with key parameters (Ctrl+T)"),
                                ("Key parameters…", self.edit_key_params, "Choose the parameters shown (Ctrl+K)"),
                                ("Export NIfTI…", self.export_nifti, "Export the current scan to NIfTI (Ctrl+E)")):
            a = tb.addAction(text, slot)
            a.setToolTip(tip)
        self.addToolBar(tb)

    def _act(self, menu, text, slot, shortcut=None):
        a = QAction(text, self)
        if shortcut is not None:
            a.setShortcut(QKeySequence(shortcut) if isinstance(shortcut, str) else shortcut)
        a.triggered.connect(slot)
        menu.addAction(a)
        return a

    def _fill_recent(self):
        self.recent_menu.clear()
        for p in S.recent_studies():
            self.recent_menu.addAction(p, lambda p=p: self.open_path(p))
        if not self.recent_menu.actions():
            self.recent_menu.addAction("(none)").setEnabled(False)

    # ------------------------------------------------------------------ opening
    def open_dialog(self):
        start = S.settings().value("last_dir", str(Path.home()))
        d = QFileDialog.getExistingDirectory(self, "Open a Varian study folder, a scan folder, or a folder of studies",
                                             start)
        if d:
            self.open_path(d)

    def open_path(self, path):
        self.open_paths([path])

    def open_paths(self, paths):
        """Open one or more folders: studies, scan folders (.fid/.img) or folders containing studies."""
        paths = [Path(p).expanduser() for p in paths]
        paths = [p.parent if p.is_file() else p for p in paths]
        missing = [str(p) for p in paths if not p.is_dir()]
        paths = [p for p in paths if p.is_dir()]
        if missing:
            QMessageBox.warning(self, "Open", "Folder not found:\n" + "\n".join(missing[:10]))
        if not paths:
            return
        want_scan = next((p.name[:-4] for p in paths if p.suffix.lower() in SCAN_SUFFIXES), None)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        studies, seen = [], set()
        try:
            for p in paths:
                for st in find_studies(p):
                    if st.root not in seen:
                        seen.add(st.root)
                        studies.append(st)
            for st in studies:
                for sc in st.scans:
                    _ = sc.summary   # parse procpars now so the list is complete
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            traceback.print_exc()
            QMessageBox.critical(self, "Open study", f"Cannot open {paths[0]}:\n{type(exc).__name__}: {exc}")
            return
        QApplication.restoreOverrideCursor()
        if not studies:
            QMessageBox.warning(self, "Open study",
                                "No Varian scans (*.fid / *.img folders) found in\n" + "\n".join(map(str, paths[:10])) +
                                "\n\nChoose a study folder (it contains scan folders such as epip_xxx_01.fid), "
                                "a scan folder, or a folder that contains studies.")
            return
        self.studies = studies
        self.loader.cancel()
        self.loader.cache.clear()
        S.add_recent(str(paths[0] if len(studies) > 1 or want_scan is None else studies[0].root))
        S.settings().setValue("last_dir", str(paths[0].resolve().parent))
        title = studies[0].name if len(studies) == 1 else f"{len(studies)} studies"
        self.setWindowTitle(f"varianview — {title}")
        self.scan_list.set_studies(studies)
        n = sum(len(s.scans) for s in studies)
        where = studies[0].root if len(studies) == 1 else paths[0]
        self.status_label.setText(f"{where}   ·   {len(studies)} stud{'y' if len(studies) == 1 else 'ies'}, {n} scans")
        target = next((sc for st in studies for sc in st.scans if sc.name == want_scan), None) if want_scan else None
        if target is not None:
            self.scan_list.select_scan(target)
        else:
            self.scan_list.select_first()
        if self.overview is not None and self.overview.isVisible():
            self.overview.set_data(self.studies, self.specs)

    def reload(self):
        if self.studies:
            cur = self.scan.name if self.scan else None
            self.open_paths([st.root for st in self.studies])
            if cur:
                for st in self.studies:
                    sc = st.scan(cur)
                    if sc:
                        self.scan_list.select_scan(sc)
                        break

    # ------------------------------------------------------------------ scan display
    def show_scan(self, scan: Scan):
        self.scan = scan
        self.image_panel.set_scan(scan)
        n_img = scan.summary.n_images if scan.img_dir is not None else None
        self.param_panel.set_scan(scan, n_img)
        self._update_key_params()
        self.param_panel.set_fdf_header_text("")
        if scan.img_dir is not None:
            st = self.loader.request(scan.img_dir)
            if st is not None:
                self._stack_loaded(scan.img_dir, st)
            else:
                self.progress.setVisible(True)
                self.progress.setValue(0)

    def _stack_loaded(self, path, stack):
        self.progress.setVisible(False)
        if self.scan is None or self.scan.img_dir != path:
            return
        self.image_panel.set_stack(stack)
        self.param_panel.set_scan(self.scan, stack.n_image)
        self._update_key_params()
        self._frame_changed()
        self.param_panel.highlight_image(self.image_panel.image_ctl.value())

    def _stack_failed(self, path, msg):
        self.progress.setVisible(False)
        if self.scan is not None and self.scan.img_dir == path:
            self.image_panel.show_message(f"Could not load images from {path}:\n{msg}")

    def _load_progress(self, done, total):
        self.progress.setMaximum(total)
        self.progress.setValue(done)

    def _image_changed(self, i):
        self.param_panel.highlight_image(i)
        self._update_key_params()

    def _frame_changed(self):
        h = self.image_panel.current_header()
        self.param_panel.set_fdf_header_text(h.raw if h is not None else "")

    def _update_key_params(self):
        if self.scan is None or self.scan.procpar is None:
            self.param_panel.set_key_rows([])
            return
        hdr = self.image_panel.current_header()
        if hdr is None and self.scan.img_dir is not None:
            files = self.scan.fdf_files()
            if files:
                from ..fdf import read_fdf_header
                hdr = read_fdf_header(files[0])
        ctx = ParamContext(self.scan, self.scan.procpar, hdr, self.image_panel.current_element()
                           if self.image_panel.stack is not None else None)
        self.param_panel.set_key_rows(key_parameters(self.specs, ctx))

    def _step_scan(self, d: int):
        scans = self.scan_list.visible_scans()
        if not scans:
            return
        i = scans.index(self.scan) if self.scan in scans else -1
        self.scan_list.select_scan(scans[max(0, min(len(scans) - 1, i + d))])

    # ------------------------------------------------------------------ views / dialogs
    def show_overview(self):
        if not self.studies:
            return
        if self.overview is None:
            self.overview = OverviewWindow(self)
            self.overview.scanActivated.connect(self._overview_activated)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.overview.set_data(self.studies, self.specs)
        finally:
            QApplication.restoreOverrideCursor()
        self.overview.show()
        self.overview.raise_()
        self.overview.activateWindow()

    def _overview_activated(self, scan):
        self.scan_list.select_scan(scan)
        self.raise_()
        self.activateWindow()

    def edit_key_params(self, add_name: str | None = None):
        names = list(self.scan.procpar.keys()) if self.scan and self.scan.procpar else []
        dlg = KeyParamDialog(self.specs, names, self)
        if add_name:
            dlg.add_param_direct(add_name)
        if dlg.exec():
            self.specs = dlg.specs()
            S.save_specs(self.specs)
            self._update_key_params()
            if self.overview is not None and self.overview.isVisible():
                self.overview.set_data(self.studies, self.specs)

    def _add_key_param(self, name: str):
        self.edit_key_params(add_name=name)

    # ------------------------------------------------------------------ export
    def _export_dir(self, title) -> Path | None:
        start = S.settings().value("export_dir", str(Path.home()))
        d = QFileDialog.getExistingDirectory(self, title, start)
        if not d:
            return None
        S.settings().setValue("export_dir", d)
        return Path(d)

    def export_nifti(self):
        st = self.image_panel.stack
        if self.scan is None or st is None:
            QMessageBox.information(self, "Export NIfTI", "Select a scan with images first.")
            return
        out = self._export_dir(f"Export {self.scan.name} to folder")
        if out is None:
            return
        from ..nifti_export import export_scan
        try:
            files = export_scan(self.scan, st, out, self.specs)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Export NIfTI", f"Export failed:\n{exc}")
            return
        self.status_label.setText(f"Exported {len(files)} files to {out}")

    def export_all_nifti(self):
        if not self.studies:
            return
        out = self._export_dir("Export all scans to folder")
        if out is None:
            return
        from ..fdf import load_fdf_dir
        from ..nifti_export import export_scan
        scans = [(st, sc) for st in self.studies for sc in st.scans if sc.img_dir is not None]
        self.progress.setVisible(True)
        self.progress.setMaximum(len(scans))
        errors, n = [], 0
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for k, (st, sc) in enumerate(scans):
                self.progress.setValue(k)
                QApplication.processEvents()
                try:
                    stack = self.loader.cache.get(sc.img_dir) or load_fdf_dir(sc.img_dir)
                    dest = out / st.name if len(self.studies) > 1 else out
                    n += len(export_scan(sc, stack, dest, self.specs))
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{sc.name}: {exc}")
        finally:
            QApplication.restoreOverrideCursor()
            self.progress.setVisible(False)
        msg = f"Wrote {n} files for {len(scans)} scans to {out}."
        if errors:
            msg += "\n\nErrors:\n" + "\n".join(errors[:20])
        QMessageBox.information(self, "Export NIfTI", msg)

    def export_png(self):
        if self.image_panel.stack is None:
            return
        name = f"{self.scan.name}.png" if self.scan else "image.png"
        path, _ = QFileDialog.getSaveFileName(self, "Export image", str(Path(S.settings().value("export_dir", str(Path.home()))) / name),
                                              "PNG (*.png)")
        if path:
            self.image_panel.export_png(path)

    def export_table_csv(self):
        rows = self.param_panel.current_table_rows()
        if not rows:
            QMessageBox.information(self, "Export table", "Select the Key parameters, Arrayed or All procpar tab.")
            return
        tab = self.param_panel.tabText(self.param_panel.currentIndex()).replace(" ", "_").lower()
        name = f"{self.scan.name}_{tab}.csv" if self.scan else f"{tab}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Export table", str(Path(S.settings().value("export_dir", str(Path.home()))) / name),
                                              "CSV (*.csv)")
        if path:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(rows_to_csv(rows))

    def about(self):
        QMessageBox.about(self, "About varianview",
                          f"<b>varianview</b> {__version__}<br>"
                          "Browse Varian/Agilent VnmrJ MRI studies: scans, FDF images and procpar parameters.<br><br>"
                          "Keys (image view focused): ←/→ image, ↑/↓ slice. Ctrl+↑/↓ previous/next scan.")

    # ------------------------------------------------------------------ drag & drop, state
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.open_paths(paths)

    def _restore_state(self):
        s = S.settings()
        for key, fn in (("geometry", self.restoreGeometry), ("main_split", self.main.restoreState),
                        ("right_split", self.right.restoreState)):
            v = s.value(key)
            if isinstance(v, QByteArray):
                fn(v)

    def closeEvent(self, e):
        s = S.settings()
        s.setValue("geometry", self.saveGeometry())
        s.setValue("main_split", self.main.saveState())
        s.setValue("right_split", self.right.saveState())
        self.loader.shutdown()
        if self.overview is not None:
            self.overview.close()
        super().closeEvent(e)
