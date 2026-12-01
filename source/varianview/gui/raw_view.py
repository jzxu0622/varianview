"""Raw fid view: log-magnitude of k-space traces per block, or a 1-D plot for single-trace blocks."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget

from ..fid import FidFile


class RawView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.fid: FidFile | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.spin = QSpinBox()
        self.info = QLabel("")
        row.addWidget(QLabel("Block"))
        row.addWidget(self.slider, 1)
        row.addWidget(self.spin)
        row.addWidget(self.info, 2)
        lay.addLayout(row)
        self.pages = QStackedWidget()
        self.glw = pg.GraphicsLayoutWidget()
        self.glw.setBackground("k")
        self.vb = self.glw.addViewBox(row=0, col=0, invertY=True, enableMenu=False)
        self.img = pg.ImageItem()
        self.vb.addItem(self.img)
        self.hist = pg.HistogramLUTItem()
        self.hist.setImageItem(self.img)
        self.glw.addItem(self.hist, row=0, col=1)
        self.plot = pg.PlotWidget()
        self.plot.setLabel("bottom", "complex point")
        self.plot.setLabel("left", "|S|")
        self.plot.addLegend()
        self.pages.addWidget(self.glw)
        self.pages.addWidget(self.plot)
        lay.addWidget(self.pages, 1)
        self.slider.valueChanged.connect(lambda v: self.spin.setValue(v + 1))
        self.spin.valueChanged.connect(lambda v: self.slider.setValue(v - 1))
        self.slider.valueChanged.connect(self._show_block)

    def set_fid(self, path, procpar=None):
        self.fid = FidFile(path)
        n = self.fid.n_blocks_present
        h = self.fid.header
        for w, lo in ((self.slider, 0), (self.spin, 1)):
            w.blockSignals(True)
            w.setRange(lo, max(n - 1, 0) + lo)
            w.setValue(lo)
            w.blockSignals(False)
        trunc = "  (truncated file)" if self.fid.truncated else ""
        self.base_info = (f"{h.nblocks} blocks × {h.ntraces} traces × {h.np // 2} complex points, "
                          f"{h.dtype.name}{trunc}")
        self._show_block(0)

    def _show_block(self, i: int):
        if self.fid is None or self.fid.n_blocks_present == 0:
            self.info.setText("empty fid")
            return
        d = self.fid.block(i)
        mag = np.abs(d)
        self.info.setText(f"{self.base_info}   | block {i + 1}: max |S| = {mag.max():.4g}")
        if d.shape[0] == 1:
            self.pages.setCurrentIndex(1)
            self.plot.clear()
            self.plot.plot(mag[0], pen=pg.mkPen("y", width=1.5), name="|S|")
            self.plot.plot(d[0].real, pen=pg.mkPen((90, 160, 255), width=1), name="real")
            self.plot.plot(d[0].imag, pen=pg.mkPen((255, 110, 110), width=1), name="imag")
        else:
            self.pages.setCurrentIndex(0)
            img = np.log10(mag + max(float(mag.max()) * 1e-6, 1e-12))
            self.img.setImage(img, autoLevels=True)
            # stretch so that the trace axis is not squashed for EPI (few traces × many points)
            h, w = img.shape
            self.img.setRect(0, 0, w, max(h, w * 0.6))
            self.vb.autoRange(padding=0.01)
