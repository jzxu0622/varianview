"""Image display: single frame or montage, window/level, rotate/flip, slice/image/echo sliders."""
from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox,
                             QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from ..fdf import FdfStack
from ..params import aligned_bvalues, arraydim, diffusion_on, element_values, real_image_elements
from ..procpar import format_value
from ..study import Scan
from . import settings as S
from .raw_view import RawView

MODES = ("Single", "Slice montage", "Image montage")
COLORMAPS = ("gray", "viridis", "inferno", "magma", "plasma", "cividis", "turbo")


def _colormap(name: str) -> pg.ColorMap:
    if name == "gray":
        return pg.ColorMap([0.0, 1.0], [(0, 0, 0), (255, 255, 255)])
    try:
        return pg.colormap.get(name)
    except Exception:  # noqa: BLE001
        return pg.ColorMap([0.0, 1.0], [(0, 0, 0), (255, 255, 255)])


def _robust_levels(a: np.ndarray) -> tuple[float, float]:
    a = a[np.isfinite(a)]
    if a.size == 0:
        return 0.0, 1.0
    lo, hi = np.percentile(a, [0.5, 99.5])
    if hi <= lo:
        lo, hi = float(a.min()), float(a.max())
        if hi <= lo:
            hi = lo + 1.0
    return float(lo), float(hi)


class _IndexControl(QWidget):
    """Label + slider + spin box (1-based) + info text."""
    valueChanged = pyqtSignal(int)   # 0-based

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(name)
        self.label.setMinimumWidth(42)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.spin = QSpinBox()
        self.total = QLabel("/ 1")
        self.total.setMinimumWidth(40)
        self.info = QLabel("")
        self.info.setMinimumWidth(260)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.label)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.spin)
        lay.addWidget(self.total)
        lay.addWidget(self.info, 1)
        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self.set_count(1)

    def set_count(self, n: int, keep: int = 0):
        n = max(1, n)
        for w in (self.slider, self.spin):
            w.blockSignals(True)
        self.slider.setRange(0, n - 1)
        self.spin.setRange(1, n)
        v = min(max(keep, 0), n - 1)
        self.slider.setValue(v)
        self.spin.setValue(v + 1)
        for w in (self.slider, self.spin):
            w.blockSignals(False)
        self.total.setText(f"/ {n}")

    def value(self) -> int:
        return self.slider.value()

    def setValue(self, v: int):
        self.slider.setValue(v)

    def step(self, d: int):
        self.slider.setValue(min(max(self.slider.value() + d, 0), self.slider.maximum()))

    def _from_slider(self, v):
        self.spin.blockSignals(True)
        self.spin.setValue(v + 1)
        self.spin.blockSignals(False)
        self.valueChanged.emit(v)

    def _from_spin(self, v):
        self.slider.setValue(v - 1)


class ImagePanel(QWidget):
    imageChanged = pyqtSignal(int)          # 0-based fdf image index
    frameChanged = pyqtSignal()             # slice/image/echo changed (for header display)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scan: Scan | None = None
        self.stack: FdfStack | None = None
        self.levels: tuple[float, float] | None = None
        self.rot, self.flip_h, self.flip_v = 0, False, False
        self._tile = (1, 1, 1, 1)           # ncols, tile_h, tile_w, n_tiles
        self._labels: list[pg.TextItem] = []
        self._disp: np.ndarray | None = None
        self._prev_n_slice = -1
        self._build()

    # ------------------------------------------------------------------ UI
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(3)

        bar = QHBoxLayout()
        self.source = QComboBox()
        self.source.addItems(["Images (fdf)", "Raw data (fid)"])
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        self.mode.setCurrentIndex(1)             # default: slice montage
        self.cols = QSpinBox()
        self.cols.setRange(0, 64)
        self.cols.setSpecialValueText("Auto")
        self.cols.setToolTip("Images per row in montage views.\nAuto picks the number that makes the images "
                             "largest for the current window size.")
        try:
            self.cols.setValue(int(S.settings().value("montage_columns", 0)))
        except (TypeError, ValueError):
            pass
        self.cols_label = QLabel("Per row")
        self.cmap = QComboBox()
        self.cmap.addItems(COLORMAPS)

        def tb(text, tip, slot):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            bar_btns.append(b)
            return b

        bar_btns: list[QToolButton] = []
        tb("⟲", "Rotate 90° counter-clockwise", lambda: self._rotate(1))
        tb("⟳", "Rotate 90° clockwise", lambda: self._rotate(-1))
        tb("⇆", "Flip left-right", lambda: self._flip(h=True))
        tb("⇅", "Flip up-down", lambda: self._flip(v=True))
        tb("Reset", "Reset orientation, zoom and window/level", self._reset_view)
        tb("Auto W/L", "Window/level from the current frame (0.5–99.5 percentile)", self.auto_levels)
        self.lock = QCheckBox("Lock W/L")
        self.lock.setToolTip("Keep the window/level when switching scans")

        bar.addWidget(QLabel("Source"))
        bar.addWidget(self.source)
        bar.addWidget(QLabel("View"))
        bar.addWidget(self.mode)
        bar.addWidget(self.cols_label)
        bar.addWidget(self.cols)
        for b in bar_btns:
            bar.addWidget(b)
        bar.addWidget(self.lock)
        bar.addWidget(QLabel("Colormap"))
        bar.addWidget(self.cmap)
        bar.addStretch(1)
        lay.addLayout(bar)

        self.slice_ctl = _IndexControl("Slice")
        self.image_ctl = _IndexControl("Image")
        self.echo_ctl = _IndexControl("Echo")
        for c in (self.slice_ctl, self.image_ctl, self.echo_ctl):
            lay.addWidget(c)

        self.pages = QStackedWidget()
        # page 0: image canvas
        self.glw = pg.GraphicsLayoutWidget()
        self.glw.setBackground("k")
        self.vb = self.glw.addViewBox(row=0, col=0, lockAspect=True, invertY=True, enableMenu=False)
        self.img = pg.ImageItem()
        self.vb.addItem(self.img)
        self.hist = pg.HistogramLUTItem()
        self.hist.setImageItem(self.img)
        self.glw.addItem(self.hist, row=0, col=1)
        self.pages.addWidget(self.glw)
        # page 1: raw fid view
        self.raw = RawView()
        self.pages.addWidget(self.raw)
        # page 2: message (with an Open button on the start screen)
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.addStretch(1)
        self.msg = QLabel("")
        self.msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.msg.setWordWrap(True)
        self.open_btn = QPushButton("  Open Varian folder…  ")
        self.open_btn.setMinimumHeight(44)
        f = self.open_btn.font()
        f.setPointSizeF(f.pointSizeF() * 1.3)
        self.open_btn.setFont(f)
        pl.addWidget(self.msg)
        pl.addSpacing(12)
        pl.addWidget(self.open_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        pl.addStretch(1)
        self.pages.addWidget(page)
        self.show_message("Open a study folder, a scan folder (.fid / .img), or a folder containing several "
                          "studies.\nYou can also drag a folder onto this window.", show_open=True)
        lay.addWidget(self.pages, 1)

        self.hover = QLabel(" ")
        self.hover.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.hover)

        self.source.currentIndexChanged.connect(self._source_changed)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.cols.valueChanged.connect(self._cols_changed)
        self._relayout = QTimer(self)
        self._relayout.setSingleShot(True)
        self._relayout.setInterval(120)
        self._relayout.timeout.connect(self._relayout_if_needed)
        self.vb.sigResized.connect(lambda *_: self._relayout.start())
        self.cmap.currentTextChanged.connect(lambda n: self.hist.gradient.setColorMap(_colormap(n)))
        self.slice_ctl.valueChanged.connect(lambda _: self.update_display())
        self.image_ctl.valueChanged.connect(self._image_changed)
        self.echo_ctl.valueChanged.connect(lambda _: self.update_display())
        self.glw.scene().sigMouseMoved.connect(self._mouse_moved)

        for keys, fn in ((("Right", "D"), lambda: self.image_ctl.step(1)),
                         (("Left", "A"), lambda: self.image_ctl.step(-1)),
                         (("Up", "W", "PgUp"), lambda: self.slice_ctl.step(1)),
                         (("Down", "S", "PgDown"), lambda: self.slice_ctl.step(-1))):
            for k in keys:
                sc = QShortcut(QKeySequence(k), self.glw)
                sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                sc.activated.connect(fn)
        self.hist.gradient.setColorMap(_colormap("gray"))
        self._update_controls_visibility()

    # ------------------------------------------------------------------ public API
    def show_message(self, text: str, show_open: bool = False):
        self.msg.setText(text)
        self.open_btn.setVisible(show_open)
        self.pages.setCurrentIndex(2)

    def set_scan(self, scan: Scan | None):
        """Select a scan; the stack arrives later via set_stack (or raw view is shown)."""
        self.scan = scan
        self.stack = None
        self.source.blockSignals(True)
        self.source.setCurrentIndex(0 if (scan is not None and scan.img_dir is not None) else 1)
        self.source.model().item(0).setEnabled(scan is not None and scan.img_dir is not None)
        self.source.model().item(1).setEnabled(scan is not None and scan.has_fid)
        self.source.blockSignals(False)
        if scan is None:
            self.show_message("Select a scan.")
        elif scan.img_dir is None:
            self._show_raw()
        else:
            self.show_message(f"Loading {scan.name} …")
        self._update_controls_visibility()

    def set_stack(self, stack: FdfStack):
        self.stack = stack
        pp = self.scan.procpar if self.scan else None
        self.rot, self.flip_h, self.flip_v = S.load_display_transform(
            pp.str("seqfil") if pp else "", pp.str("orient") if pp else "")
        self.echo_ctl.set_count(stack.n_echo, self.echo_ctl.value())
        self.image_ctl.set_count(stack.n_image, self.image_ctl.value())
        # keep the slice when browsing scans with the same slice count, else start in the middle
        prev_n = self._prev_n_slice
        keep = self.slice_ctl.value() if prev_n == stack.n_slice else stack.n_slice // 2
        self.slice_ctl.set_count(stack.n_slice, keep)
        self._prev_n_slice = stack.n_slice
        if not (self.lock.isChecked() and self.levels is not None):
            self.levels = _robust_levels(stack.data[0, 0])
        self._update_controls_visibility()
        if self.source.currentIndex() == 0:
            self.pages.setCurrentIndex(0)
            self.update_display(reset_view=True)
        self.imageChanged.emit(self.image_ctl.value())

    def current_indices(self) -> tuple[int, int, int]:
        return self.echo_ctl.value(), self.image_ctl.value(), self.slice_ctl.value()

    def current_header(self):
        if self.stack is None:
            return None
        return self.stack.header(*self.current_indices())

    def current_element(self) -> int | None:
        if self.scan is None or self.scan.procpar is None:
            return None
        real = real_image_elements(self.scan.procpar)
        i = self.image_ctl.value()
        return int(real[i]) if i < len(real) else None

    def set_image_index(self, i: int):
        if self.stack is not None and 0 <= i < self.stack.n_image:
            self.image_ctl.setValue(i)

    def displayed_array(self) -> np.ndarray | None:
        return self._disp

    def export_png(self, path: str):
        from pyqtgraph.exporters import ImageExporter
        ImageExporter(self.vb).export(path)

    # ------------------------------------------------------------------ internals
    def _update_controls_visibility(self):
        st = self.stack
        raw = self.source.currentIndex() == 1
        self.echo_ctl.setVisible(bool(st) and st.n_echo > 1 and not raw)
        self.slice_ctl.setVisible(bool(st) and not raw)
        self.image_ctl.setVisible(bool(st) and not raw)
        self.mode.setEnabled(not raw)
        montage = self.mode.currentIndex() != 0 and not raw
        self.cols.setVisible(montage)
        self.cols_label.setVisible(montage)

    def _source_changed(self, idx):
        if idx == 1:
            self._show_raw()
        elif self.stack is not None:
            self.pages.setCurrentIndex(0)
            self.update_display(reset_view=True)
        self._update_controls_visibility()

    def _show_raw(self):
        if self.scan is None or not self.scan.has_fid:
            self.show_message("No raw fid data for this scan.")
            return
        try:
            self.raw.set_fid(self.scan.fid_dir / "fid", self.scan.procpar)
            self.pages.setCurrentIndex(1)
        except Exception as exc:  # noqa: BLE001
            self.show_message(f"Cannot read fid: {exc}")
        self._update_controls_visibility()

    def _image_changed(self, i):
        self.update_display()
        self.imageChanged.emit(i)

    def _transform(self, frame: np.ndarray) -> np.ndarray:
        f = np.rot90(frame, self.rot)
        if self.flip_h:
            f = f[:, ::-1]
        if self.flip_v:
            f = f[::-1, :]
        return f

    def _pixel_size(self) -> tuple[float, float]:
        """(width, height) of a displayed pixel in mm."""
        h = self.stack.first_header if self.stack else None
        pm = h.pixel_mm if h is not None and len(h.pixel_mm) >= 2 else [1.0, 1.0]
        w, hgt = pm[0], pm[1]          # cols = dim1, rows = dim2
        return (hgt, w) if self.rot % 2 else (w, hgt)

    def _frames(self) -> tuple[list[np.ndarray], list[str]]:
        e, i, s = self.current_indices()
        st = self.stack
        mode = self.mode.currentIndex()
        if mode == 1:
            frames = [st.data[e, i, k] for k in range(st.n_slice)]
            labels = [f"s{k + 1}" for k in range(st.n_slice)]
        elif mode == 2:
            frames = [st.data[e, k, s] for k in range(st.n_image)]
            b = self._bvals_by_image()
            labels = [f"i{k + 1}" + (f" b{b[k]:.0f}" if b is not None and np.isfinite(b[k]) else "")
                      for k in range(st.n_image)]
        else:
            frames, labels = [st.data[e, i, s]], []
        return [self._transform(f) for f in frames], labels

    def _bvals_by_image(self) -> np.ndarray | None:
        pp = self.scan.procpar if self.scan else None
        if pp is None or not diffusion_on(pp):
            return None
        b, _ = aligned_bvalues(pp)
        if b is None:
            return None
        real = real_image_elements(pp)
        out = np.full(self.stack.n_image, np.nan)
        n = min(len(real), len(out))
        out[:n] = b[real[:n]]
        return out

    def update_display(self, reset_view: bool = False):
        if self.stack is None or self.source.currentIndex() != 0:
            return
        frames, labels = self._frames()
        th, tw = frames[0].shape
        n = len(frames)
        pw, ph = self._pixel_size()
        if n == 1:
            disp = frames[0]
            ncols = 1
        else:
            ncols = self._columns(n, tw * pw, th * ph)
            nrows = math.ceil(n / ncols)
            gap = 1
            disp = np.full((nrows * (th + gap) - gap, ncols * (tw + gap) - gap), np.nan, np.float32)
            for k, f in enumerate(frames):
                r, c = divmod(k, ncols)
                disp[r * (th + gap):r * (th + gap) + th, c * (tw + gap):c * (tw + gap) + tw] = f
        self._tile = (ncols, th, tw, n)
        self._disp = disp
        levels = self.levels or _robust_levels(disp)
        self.img.setImage(disp, autoLevels=False, levels=levels)
        self.hist.setLevels(*levels)
        self.img.setRect(QRectF(0, 0, disp.shape[1] * pw, disp.shape[0] * ph))
        for t in self._labels:
            self.vb.removeItem(t)
        self._labels = []
        if labels and n <= 400:
            for k, text in enumerate(labels):
                r, c = divmod(k, ncols)
                t = pg.TextItem(text, color=(255, 220, 0), anchor=(0, 0))
                t.setPos(c * (tw + 1) * pw, r * (th + 1) * ph)
                self.vb.addItem(t)
                self._labels.append(t)
        if reset_view:
            self.vb.autoRange(padding=0.02)
        self._update_info()
        self.frameChanged.emit()

    def _columns(self, n: int, tile_w: float, tile_h: float) -> int:
        """Images per row: the user's choice, or (Auto) the count that makes tiles largest in the view."""
        if self.cols.value() > 0:
            return max(1, min(n, self.cols.value()))
        vw, vh = float(self.vb.width()), float(self.vb.height())
        if vw < 10 or vh < 10:
            vw, vh = 4.0, 3.0
        best, best_scale = 1, -1.0
        for c in range(1, n + 1):
            r = math.ceil(n / c)
            scale = min(vw / (c * tile_w), vh / (r * tile_h))
            if scale > best_scale * (1 + 1e-9):
                best, best_scale = c, scale
        return best

    def _mode_changed(self, _):
        self._update_controls_visibility()
        self.update_display(reset_view=True)

    def _cols_changed(self, v: int):
        S.settings().setValue("montage_columns", v)
        self.update_display(reset_view=True)

    def _relayout_if_needed(self):
        """After a resize in Auto mode, re-tile when a different column count fits better."""
        if self._disp is None or self.mode.currentIndex() == 0 or self.cols.value() > 0:
            return
        ncols, th, tw, n = self._tile
        pw, ph = self._pixel_size()
        if n > 1 and self._columns(n, tw * pw, th * ph) != ncols:
            self.update_display(reset_view=True)

    def _update_info(self):
        st = self.stack
        e, i, s = self.current_indices()
        h = st.header(e, i, s)
        if h is not None:
            self.slice_ctl.info.setText(f"location {h.location[2] * 10:.2f} mm")
        pp = self.scan.procpar if self.scan else None
        txt = ""
        if pp is not None:
            elem = self.current_element()
            if elem is not None:
                txt = f"element {elem + 1}/{arraydim(pp)}"
                b, _ = aligned_bvalues(pp) if diffusion_on(pp) else (None, "")
                if b is not None and elem < len(b) and np.isfinite(b[elem]):
                    txt += f"   b = {b[elem]:.1f} s/mm²"
                g = [element_values(pp, x) for x in ("dro", "dpe", "dsl")]
                if all(v is not None for v in g) and any(abs(float(v[elem])) > 0 for v in g):
                    txt += "   dro/dpe/dsl = " + " / ".join(format_value(float(v[elem])) for v in g)
                for grp in (pp.str("array") or "").strip("()").split(","):
                    name = grp.strip("() ")
                    if name and name not in ("image", "dro", "dpe", "dsl"):
                        v = element_values(pp, name)
                        if v is not None:
                            txt += f"   {name} = {format_value(v[elem] if isinstance(v[elem], str) else float(v[elem]))}"
        self.image_ctl.info.setText(txt)
        if st.warnings:
            self.hover.setText("⚠ " + "; ".join(st.warnings))

    def auto_levels(self):
        if self._disp is not None:
            self.levels = _robust_levels(self._disp)
            self.img.setLevels(self.levels)
            self.hist.setLevels(*self.levels)

    def _rotate(self, d: int):
        self.rot = (self.rot + d) % 4
        self._save_transform()
        self.update_display(reset_view=True)

    def _flip(self, h=False, v=False):
        self.flip_h ^= h
        self.flip_v ^= v
        self._save_transform()
        self.update_display(reset_view=True)

    def _save_transform(self):
        pp = self.scan.procpar if self.scan else None
        if pp is not None:
            S.save_display_transform(pp.str("seqfil"), pp.str("orient"), self.rot, self.flip_h, self.flip_v)

    def _reset_view(self):
        self.rot, self.flip_h, self.flip_v = 0, False, False
        self._save_transform()
        if self.stack is not None:
            self.levels = _robust_levels(self.stack.data[0, 0])
        self.update_display(reset_view=True)

    def _mouse_moved(self, pos):
        if self._disp is None or self.pages.currentIndex() != 0:
            return
        # keep levels in sync with manual histogram edits
        lv = self.hist.getLevels()
        if lv is not None and self.levels is not None and tuple(lv) != tuple(self.levels):
            self.levels = (float(lv[0]), float(lv[1]))
        p = self.img.mapFromScene(pos)
        x, y = int(math.floor(p.x())), int(math.floor(p.y()))
        hgt, wid = self._disp.shape
        if not (0 <= x < wid and 0 <= y < hgt):
            self.hover.setText(" ")
            return
        v = self._disp[y, x]
        ncols, th, tw, n = self._tile
        tile = ""
        if n > 1:
            r, c = divmod(y, th + 1), divmod(x, tw + 1)
            k = r[0] * ncols + c[0]
            if k >= n or r[1] >= th or c[1] >= tw:
                self.hover.setText(" ")
                return
            tile = f"tile {k + 1}   "
            x, y = c[1], r[1]
        val = "—" if not np.isfinite(v) else f"{v:.6g}"
        self.hover.setText(f"{tile}x = {x}  y = {y}   value = {val}")
