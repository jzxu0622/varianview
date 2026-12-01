"""Dialog to edit which parameters appear in the Key parameters table and the study overview."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QInputDialog,
                             QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..params import DERIVED, KeyParamSpec, load_key_params

COLS = ["Show", "Group", "Label", "Source", "Unit", "Scale"]


class KeyParamDialog(QDialog):
    def __init__(self, specs: list[KeyParamSpec], procpar_names: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Key parameters")
        self.resize(820, 640)
        self.procpar_names = sorted(procpar_names, key=str.lower)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(
            "Choose the parameters shown in the Key parameters tab and the Study overview.\n"
            "Source is a procpar name or a built-in derived value (derived:…). "
            "Scale multiplies numeric procpar values (e.g. 1000 for s → ms). Double-click a cell to edit."))
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table, 1)

        row = QHBoxLayout()
        for text, slot in (("Add procpar parameter…", self._add_param), ("Add derived value…", self._add_derived),
                           ("Remove", self._remove), ("Move up", lambda: self._move(-1)),
                           ("Move down", lambda: self._move(1)), ("Reset to defaults", self._reset)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._fill(specs)

    def _fill(self, specs: list[KeyParamSpec]):
        self.table.setRowCount(0)
        for s in specs:
            self._append(s)

    def _append(self, s: KeyParamSpec, at: int | None = None):
        t = self.table
        r = t.rowCount() if at is None else at
        t.insertRow(r)
        chk = QTableWidgetItem()
        chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        chk.setCheckState(Qt.CheckState.Checked if s.enabled else Qt.CheckState.Unchecked)
        t.setItem(r, 0, chk)
        t.setItem(r, 1, QTableWidgetItem(s.group))
        t.setItem(r, 2, QTableWidgetItem(s.label))
        src = QTableWidgetItem(s.key)
        if s.derived:
            src.setToolTip(DERIVED.get(s.derived, ("unknown",))[0])
        t.setItem(r, 3, src)
        t.setItem(r, 4, QTableWidgetItem(s.unit))
        t.setItem(r, 5, QTableWidgetItem("" if s.scale == 1 else f"{s.scale:g}"))
        return r

    def specs(self) -> list[KeyParamSpec]:
        out = []
        t = self.table
        for r in range(t.rowCount()):
            def txt(c):
                it = t.item(r, c)
                return it.text().strip() if it else ""
            src = txt(3)
            try:
                scale = float(txt(5)) if txt(5) else 1.0
            except ValueError:
                scale = 1.0
            spec = KeyParamSpec(label=txt(2) or src, group=txt(1), unit=txt(4), scale=scale,
                                enabled=t.item(r, 0).checkState() == Qt.CheckState.Checked)
            if src.startswith("derived:"):
                spec.derived = src.split(":", 1)[1]
            else:
                spec.param = src
            if spec.param or spec.derived:
                out.append(spec)
        return out

    def _insert_row(self) -> int | None:
        r = self.table.currentRow()
        return r + 1 if r >= 0 else None

    def _add_param(self, name: str | None = None):
        if not name:
            name, ok = QInputDialog.getItem(self, "Add procpar parameter", "Parameter name:",
                                            self.procpar_names or [""], 0, True)
            if not ok or not name.strip():
                return
        name = name.strip()
        r = self._append(KeyParamSpec(label=name, group="Custom", param=name), self._insert_row())
        self.table.selectRow(r)

    def add_param_direct(self, name: str):
        self._add_param(name)

    def _add_derived(self):
        items = [f"{k} — {v[0]}" for k, v in DERIVED.items()]
        choice, ok = QInputDialog.getItem(self, "Add derived value", "Derived value:", items, 0, False)
        if ok and choice:
            key = choice.split(" — ")[0]
            r = self._append(KeyParamSpec(label=DERIVED[key][0], group="Custom", derived=key), self._insert_row())
            self.table.selectRow(r)

    def _remove(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)

    def _move(self, d: int):
        r = self.table.currentRow()
        if r < 0 or not (0 <= r + d < self.table.rowCount()):
            return
        specs = self.specs()
        specs[r], specs[r + d] = specs[r + d], specs[r]
        self._fill(specs)
        self.table.selectRow(r + d)

    def _reset(self):
        self._fill(load_key_params())
