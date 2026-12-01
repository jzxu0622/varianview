"""Left sidebar: filterable tree of studies and scans."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont
from PyQt6.QtWidgets import QAbstractItemView, QHeaderView, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from ..study import Scan, Study, natural_key

SORT_ROLE = Qt.ItemDataRole.UserRole + 1
SCAN_ROLE = Qt.ItemDataRole.UserRole
COLUMNS = ["Scan", "Comment", "Sequence", "Time", "Images"]


class _Item(QTreeWidgetItem):
    def __lt__(self, other):
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        a, b = self.data(col, SORT_ROLE), other.data(col, SORT_ROLE)
        if a is None or b is None:
            return super().__lt__(other)
        return a < b


class ScanList(QWidget):
    scanSelected = pyqtSignal(object)   # Scan or None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.studies: list[Study] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 0, 4)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter scans (name, comment, sequence)…")
        self.filter.setClearButtonEnabled(True)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(len(COLUMNS))
        self.tree.setHeaderLabels(COLUMNS)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setSortingEnabled(True)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        lay.addWidget(self.filter)
        lay.addWidget(self.tree, 1)
        self.filter.textChanged.connect(self._apply_filter)
        self.tree.currentItemChanged.connect(self._current_changed)

    def set_studies(self, studies: list[Study]):
        self.studies = studies
        self.tree.blockSignals(True)
        self.tree.clear()
        multi = len(studies) > 1
        self.tree.setRootIsDecorated(multi)
        bold = QFont()
        bold.setBold(True)
        for order, st in enumerate(studies):
            parent = self.tree.invisibleRootItem()
            if multi:
                node = _Item([st.name])
                node.setFirstColumnSpanned(True)
                node.setFont(0, bold)
                node.setToolTip(0, str(st.root))
                for c in range(len(COLUMNS)):
                    node.setData(c, SORT_ROLE, (order, ""))
                self.tree.addTopLevelItem(node)
                node.setFirstColumnSpanned(True)
                parent = node
            for idx, scan in enumerate(st.scans):
                parent.addChild(self._make_item(scan, idx))
            if multi:
                node.setExpanded(True)
        self.tree.sortItems(3, Qt.SortOrder.AscendingOrder)
        for c in range(len(COLUMNS)):
            self.tree.resizeColumnToContents(c)
        self.tree.setColumnWidth(0, min(self.tree.columnWidth(0) + 10, 260))
        self.tree.blockSignals(False)
        self._apply_filter(self.filter.text())

    def _make_item(self, scan: Scan, idx: int) -> _Item:
        s = scan.summary
        t = s.time_run.strftime("%H:%M:%S") if s.time_run else ""
        if s.n_fdf:
            imgs = f"{s.n_slices}×{s.n_images}"
        else:
            imgs = "fid only" if scan.fid_dir is not None else "—"
        it = _Item([scan.name, s.comment or s.title, s.seqfil, t, imgs])
        it.setData(0, SCAN_ROLE, scan)
        it.setData(0, SORT_ROLE, natural_key(scan.name))
        it.setData(1, SORT_ROLE, (s.comment or s.title).lower())
        it.setData(2, SORT_ROLE, s.seqfil.lower())
        it.setData(3, SORT_ROLE, (s.time_run.isoformat() if s.time_run else "~", idx))
        it.setData(4, SORT_ROLE, (s.n_slices * s.n_images, s.n_fdf))
        tip = f"{scan.path}\n{s.title}" + (f"\nstarted {s.time_run}" if s.time_run else "")
        if s.error:
            tip += f"\nprocpar: {s.error}"
        for c in range(len(COLUMNS)):
            it.setToolTip(c, tip)
        if not s.n_fdf:
            f = QFont()
            f.setItalic(True)
            for c in range(len(COLUMNS)):
                it.setFont(c, f)
                it.setForeground(c, QBrush(QColor(130, 130, 130)))
        return it

    def _iter_scan_items(self):
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            top = root.child(i)
            if top.data(0, SCAN_ROLE) is not None:
                yield top, None
            for j in range(top.childCount()):
                yield top.child(j), top

    def _apply_filter(self, text: str):
        text = text.strip().lower()
        visible_parents = set()
        for it, parent in self._iter_scan_items():
            hay = " ".join(it.text(c) for c in range(3)).lower()
            ok = all(tok in hay for tok in text.split())
            it.setHidden(not ok)
            if ok and parent is not None:
                visible_parents.add(id(parent))
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            top = root.child(i)
            if top.data(0, SCAN_ROLE) is None:
                top.setHidden(bool(text) and id(top) not in visible_parents)

    def _current_changed(self, cur, _prev):
        scan = cur.data(0, SCAN_ROLE) if cur is not None else None
        if scan is not None:
            self.scanSelected.emit(scan)

    def select_scan(self, scan: Scan):
        for it, _ in self._iter_scan_items():
            if it.data(0, SCAN_ROLE) is scan:
                self.tree.setCurrentItem(it)
                self.tree.scrollToItem(it)
                return

    def select_first(self):
        for it, _ in self._iter_scan_items():
            if not it.isHidden():
                self.tree.setCurrentItem(it)
                return

    def current_scan(self) -> Scan | None:
        it = self.tree.currentItem()
        return it.data(0, SCAN_ROLE) if it is not None else None

    def visible_scans(self) -> list[Scan]:
        return [it.data(0, SCAN_ROLE) for it, _ in self._iter_scan_items() if not it.isHidden()]
