"""Study overview: one row per scan, one column per key parameter."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..params import KeyParamSpec, overview_rows
from ..study import Study, natural_key
from .param_panel import _install_copy, rows_to_csv, table_to_rows

SCAN_ROLE = Qt.ItemDataRole.UserRole


class _SortItem(QTableWidgetItem):
    def __lt__(self, other):
        a, b = self.text(), other.text()
        try:
            return float(a.split()[0].rstrip(",")) < float(b.split()[0].rstrip(","))
        except (ValueError, IndexError):
            return natural_key(a) < natural_key(b)


class OverviewWindow(QWidget):
    scanActivated = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle("Study overview")
        self.resize(1300, 650)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter rows…")
        self.filter.setClearButtonEnabled(True)
        self.info = QLabel("")
        b_csv = QPushButton("Export CSV…")
        b_copy = QPushButton("Copy table")
        top.addWidget(self.filter, 1)
        top.addWidget(self.info)
        top.addWidget(b_copy)
        top.addWidget(b_csv)
        lay.addLayout(top)
        self.table = QTableWidget(0, 0)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(22)
        self.table.setWordWrap(False)
        _install_copy(self.table)
        lay.addWidget(self.table, 1)
        lay.addWidget(QLabel("Double-click a row to show that scan. Columns follow View ▸ Key parameters…; "
                             "click a header to sort."))
        self.table.itemDoubleClicked.connect(self._activated)
        self.filter.textChanged.connect(self._apply_filter)
        b_csv.clicked.connect(self.export_csv)
        b_copy.clicked.connect(lambda: QApplication.clipboard().setText(rows_to_csv(table_to_rows(self.table), "\t")))

    def set_data(self, studies: list[Study], specs: list[KeyParamSpec]):
        specs = [s for s in specs if s.enabled and s.derived != "b_current"]
        multi = len(studies) > 1
        headers = (["Study"] if multi else []) + [s.label + (f" ({s.unit})" if s.unit else "") for s in specs]
        t = self.table
        t.setSortingEnabled(False)
        t.clear()
        t.setColumnCount(len(headers))
        t.setHorizontalHeaderLabels(headers)
        all_rows = []
        for st in studies:
            for scan, row in zip(st.scans, overview_rows(st.scans, specs)):
                all_rows.append((st, scan, row))
        t.setRowCount(len(all_rows))
        for r, (st, scan, row) in enumerate(all_rows):
            vals = ([st.name] if multi else []) + row
            for c, v in enumerate(vals):
                it = _SortItem(v)
                it.setData(SCAN_ROLE, scan)
                t.setItem(r, c, it)
        t.resizeColumnsToContents()
        for c in range(t.columnCount()):
            t.setColumnWidth(c, min(t.columnWidth(c), 320))
        t.setSortingEnabled(True)
        names = ", ".join(s.name for s in studies)
        self.setWindowTitle(f"Study overview — {names}")
        self.info.setText(f"{len(all_rows)} scans")
        self._apply_filter(self.filter.text())

    def _apply_filter(self, text):
        toks = text.lower().split()
        t = self.table
        for r in range(t.rowCount()):
            hay = " ".join((t.item(r, c).text() if t.item(r, c) else "") for c in range(t.columnCount())).lower()
            t.setRowHidden(r, not all(k in hay for k in toks))

    def _activated(self, item):
        scan = item.data(SCAN_ROLE)
        if scan is not None:
            self.scanActivated.emit(scan)

    def export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export overview", "study_overview.csv", "CSV (*.csv)")
        if path:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(rows_to_csv(table_to_rows(self.table)))
