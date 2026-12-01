"""Bottom panel: key parameters, arrayed-parameter table, all procpar, and text files."""
from __future__ import annotations

import csv
import io

from PyQt6.QtCore import QSortFilterProxyModel, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QBrush, QColor, QFont, QFontDatabase, QKeySequence, QStandardItem, QStandardItemModel
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QHBoxLayout, QHeaderView, QLabel,
                             QLineEdit, QMenu, QPlainTextEdit, QTableView, QTableWidget, QTableWidgetItem,
                             QTabWidget, QVBoxLayout, QWidget)

from ..params import ArrayTable, KeyParamRow, build_array_table
from ..procpar import Procpar
from ..study import Scan


def table_to_rows(view) -> list[list[str]]:
    """All visible rows (with header) of a QTableWidget or QTableView."""
    model = view.model()
    cols = [c for c in range(model.columnCount()) if not view.isColumnHidden(c)]
    rows = [[str(model.headerData(c, Qt.Orientation.Horizontal) or "") for c in cols]]
    for r in range(model.rowCount()):
        if view.isRowHidden(r):
            continue
        rows.append([str(model.index(r, c).data() or "") for c in cols])
    return rows


def rows_to_csv(rows: list[list[str]], delimiter=",") -> str:
    buf = io.StringIO()
    csv.writer(buf, delimiter=delimiter, lineterminator="\n").writerows(rows)
    return buf.getvalue()


def copy_selection(view):
    sel = view.selectionModel().selectedIndexes() if view.selectionModel() else []
    if not sel:
        rows = table_to_rows(view)
    else:
        rmin, rmax = min(i.row() for i in sel), max(i.row() for i in sel)
        cmin, cmax = min(i.column() for i in sel), max(i.column() for i in sel)
        chosen = {(i.row(), i.column()) for i in sel}
        m = view.model()
        rows = [[str(m.index(r, c).data() or "") if (r, c) in chosen else "" for c in range(cmin, cmax + 1)]
                for r in range(rmin, rmax + 1)]
    QApplication.clipboard().setText(rows_to_csv(rows, "\t"))


def _install_copy(view):
    act = QAction("Copy", view)
    act.setShortcut(QKeySequence.StandardKey.Copy)
    act.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
    act.triggered.connect(lambda: copy_selection(view))
    view.addAction(act)


class ParamPanel(QTabWidget):
    elementSelected = pyqtSignal(int)        # 0-based fdf image index
    addKeyParamRequested = pyqtSignal(str)   # procpar name

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scan: Scan | None = None
        self.array_table: ArrayTable | None = None
        self._fdf_header_text = ""
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)

        # --- key parameters
        self.key = QTableWidget(0, 4)
        self.key.setHorizontalHeaderLabels(["Group", "Parameter", "Value", "Unit"])
        self._setup_table(self.key)
        self.key.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.addTab(self.key, "Key parameters")

        # --- arrayed
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        self.array_note = QLabel("")
        self.array_note.setWordWrap(True)
        self.array = QTableWidget(0, 0)
        self._setup_table(self.array)
        self.array.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.array.itemSelectionChanged.connect(self._array_row_selected)
        lay.addWidget(self.array_note)
        lay.addWidget(self.array, 1)
        self.addTab(w, "Arrayed")

        # --- all procpar
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter parameters by name or value (e.g. bval, ogse, tr)…")
        self.filter.setClearButtonEnabled(True)
        self.count = QLabel("")
        top.addWidget(self.filter, 1)
        top.addWidget(self.count)
        lay.addLayout(top)
        self.model = QStandardItemModel(0, 6)
        self.model.setHorizontalHeaderLabels(["Name", "Value", "N", "Type", "Group", "Active"])
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.all = QTableView()
        self.all.setModel(self.proxy)
        self._setup_table(self.all)
        self.all.setSortingEnabled(True)
        self.all.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.all.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.all.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.all.customContextMenuRequested.connect(self._all_menu)
        self.filter.textChanged.connect(self._filter_changed)
        lay.addWidget(self.all, 1)
        self.addTab(w, "All procpar")

        # --- files
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        self.file_choice = QComboBox()
        self.file_choice.addItems(["FDF header (current image)", "text", "log", "procpar (raw)", "study.xml entry"])
        self.file_text = QPlainTextEdit()
        self.file_text.setReadOnly(True)
        self.file_text.setFont(mono)
        self.file_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.file_choice.currentIndexChanged.connect(self._show_file)
        lay.addWidget(self.file_choice)
        lay.addWidget(self.file_text, 1)
        self.addTab(w, "Files")

    def _setup_table(self, t):
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setAlternatingRowColors(True)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(22)
        t.horizontalHeader().setHighlightSections(False)
        t.setWordWrap(False)
        _install_copy(t)

    # ------------------------------------------------------------------ data
    def set_scan(self, scan: Scan | None, n_fdf_images: int | None = None):
        self.scan = scan
        pp = scan.procpar if scan else None
        self._fill_all(pp)
        self._fill_array(pp, n_fdf_images)
        self._show_file()

    def set_key_rows(self, rows: list[KeyParamRow]):
        t = self.key
        t.setRowCount(len(rows))
        bold = QFont()
        bold.setBold(True)
        prev = None
        for r, row in enumerate(rows):
            g = QTableWidgetItem(row.group if row.group != prev else "")
            g.setFont(bold)
            prev = row.group
            items = [g, QTableWidgetItem(row.label), QTableWidgetItem(row.value), QTableWidgetItem(row.unit)]
            for c, it in enumerate(items):
                it.setToolTip(row.tooltip or row.source)
                t.setItem(r, c, it)
        t.resizeColumnToContents(0)
        t.resizeColumnToContents(1)
        t.resizeColumnToContents(3)

    def _fill_all(self, pp: Procpar | None):
        self.model.removeRows(0, self.model.rowCount())
        if pp is None:
            self.count.setText(self.scan.procpar_error if self.scan else "")
            return
        self.all.setSortingEnabled(False)
        for name, p in pp.items():
            items = [QStandardItem(name), QStandardItem(p.format(40)), QStandardItem(str(len(p))),
                     QStandardItem(p.subtype_name), QStandardItem(p.group_name),
                     QStandardItem("yes" if p.active else "no")]
            items[2].setData(len(p), Qt.ItemDataRole.DisplayRole)
            items[1].setToolTip(p.format(200))
            if not p.active:
                for it in items:
                    it.setForeground(QBrush(QColor(140, 140, 140)))
            self.model.appendRow(items)
        self.all.setSortingEnabled(True)
        self.all.resizeColumnToContents(0)
        self._filter_changed(self.filter.text())

    def _filter_changed(self, text):
        self.proxy.setFilterFixedString(text)
        self.count.setText(f"{self.proxy.rowCount()} / {self.model.rowCount()}")

    def _fill_array(self, pp: Procpar | None, n_fdf_images: int | None):
        t = self.array
        t.blockSignals(True)
        t.clear()
        self.array_table = None
        if pp is None:
            t.setRowCount(0)
            t.setColumnCount(0)
            self.array_note.setText("")
            t.blockSignals(False)
            return
        at = build_array_table(pp, n_fdf_images)
        self.array_table = at
        t.setColumnCount(len(at.columns))
        t.setHorizontalHeaderLabels([c + (f" ({u})" if u else "") for c, u in zip(at.columns, at.units)])
        t.setRowCount(len(at.rows))
        grey = QBrush(QColor(150, 150, 150))
        for r, (row, real) in enumerate(zip(at.rows, at.is_real)):
            for c, v in enumerate(row):
                it = QTableWidgetItem(str(v))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if not real:
                    it.setForeground(grey)
                    it.setToolTip("reference scan (no fdf image)")
                t.setItem(r, c, it)
        t.resizeColumnsToContents()
        note = f"array = {pp.str('array') or '(none)'}   arraydim = {len(at.rows)}   real images = {len(at.fdf_to_elem)}"
        if at.b_mode not in ("none", ""):
            note += f"   b-values: {at.b_mode}"
        note += "   · grey rows = EPI reference scans · select a row to show that image"
        if at.warnings:
            note += "\n⚠ " + "; ".join(at.warnings)
        self.array_note.setText(note)
        t.blockSignals(False)

    def highlight_image(self, fdf_index: int):
        at = self.array_table
        if at is None:
            return
        elem = at.fdf_to_elem.get(fdf_index)
        if elem is None:
            return
        self.array.blockSignals(True)
        self.array.selectRow(elem)
        self.array.scrollToItem(self.array.item(elem, 0), QAbstractItemView.ScrollHint.EnsureVisible)
        self.array.blockSignals(False)

    def _array_row_selected(self):
        at = self.array_table
        rows = {i.row() for i in self.array.selectedIndexes()}
        if at is None or len(rows) != 1:
            return
        k = at.elem_to_fdf.get(rows.pop())
        if k is not None:
            self.elementSelected.emit(k)

    def _all_menu(self, pos):
        idx = self.all.indexAt(pos)
        if not idx.isValid():
            return
        name = self.proxy.index(idx.row(), 0).data()
        m = QMenu(self)
        m.addAction(f"Add '{name}' to key parameters", lambda: self.addKeyParamRequested.emit(name))
        m.addAction("Copy", lambda: copy_selection(self.all))
        m.exec(self.all.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ files
    def set_fdf_header_text(self, text: str):
        self._fdf_header_text = text
        if self.file_choice.currentIndex() == 0:
            self._show_file()

    def _show_file(self):
        s = self.scan
        i = self.file_choice.currentIndex()
        if s is None:
            self.file_text.setPlainText("")
            return
        if i == 0:
            txt = self._fdf_header_text or "(no fdf image)"
            if "bvalue" in txt:
                txt += ("\n\n# NOTE: the 'bvalue' written in FDF headers by VnmrJ recon can be shifted by one "
                        "array element; the browser uses procpar bvalue aligned to the real images instead.")
        elif i == 1:
            txt = s.read_text_file("text")
        elif i == 2:
            txt = s.read_text_file("log")
        elif i == 3:
            p = s.procpar_path
            txt = p.read_text(encoding="latin-1", errors="replace") if p else ""
        else:
            q = s.study.queue_entry(s.name) if s.study else None
            txt = "" if q is None else "\n".join(f"{k}: {v}" for k, v in vars(q).items())
        self.file_text.setPlainText(txt)

    # ------------------------------------------------------------------ export
    def current_table_rows(self) -> list[list[str]]:
        i = self.currentIndex()
        view = {0: self.key, 1: self.array, 2: self.all}.get(i)
        return table_to_rows(view) if view is not None else []
