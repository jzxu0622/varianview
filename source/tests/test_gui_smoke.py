"""Offscreen GUI smoke test: open the B16 study, visit every scan, check views and tables."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from conftest import B16, DATA  # noqa: E402


@pytest.fixture(scope="module")
def window(tmp_path_factory):
    import pyqtgraph as pg
    pg.setConfigOptions(imageAxisOrder="row-major")
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QApplication

    from varianview.gui import settings as S
    tmp = tmp_path_factory.mktemp("settings")
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp))
    S.key_params_path = lambda: tmp / "key_params.json"   # keep the user's key-parameter list untouched
    app = QApplication.instance() or QApplication([])
    from varianview.gui.main_window import MainWindow
    w = MainWindow()
    w.show()
    yield app, w
    w.close()


def _wait(app, cond, timeout=15):
    t0 = time.time()
    while not cond() and time.time() - t0 < timeout:
        app.processEvents()
        time.sleep(0.005)
    return cond()


def test_every_scan(window, tmp_path):
    app, w = window
    w.open_path(B16)
    assert len(w.studies) == 1 and len(w.studies[0].scans) == 29
    for sc in w.studies[0].scans:
        w.scan_list.select_scan(sc)
        if sc.img_dir is not None:
            assert _wait(app, lambda: w.image_panel.scan is sc and w.image_panel.stack is not None), sc.name
            assert w.image_panel.displayed_array() is not None
        else:
            app.processEvents()
            assert w.image_panel.pages.currentIndex() == 1, sc.name   # raw fid view
        assert w.param_panel.key.rowCount() > 20
        assert w.param_panel.model.rowCount() > 100
        assert w.param_panel.array.rowCount() >= 1
    w.grab().save(str(tmp_path / "last_scan.png"))


def test_image_and_array_linking(window):
    app, w = window
    w.open_path(B16)
    sc = w.studies[0].scan("epip_ogse_mouse_07")
    w.scan_list.select_scan(sc)
    assert _wait(app, lambda: w.image_panel.scan is sc and w.image_panel.stack is not None)
    w.image_panel.set_image_index(14)
    app.processEvents()
    key = w.param_panel.key
    b = [key.item(r, 2).text() for r in range(key.rowCount()) if key.item(r, 1).text() == "b (current image)"]
    assert b == ["1800.01"]
    assert {i.row() for i in w.param_panel.array.selectedIndexes()} == {15}
    w.param_panel.array.selectRow(1)          # element 2 = fdf image 1
    app.processEvents()
    assert w.image_panel.image_ctl.value() == 0
    for mode in range(3):
        w.image_panel.mode.setCurrentIndex(mode)
        app.processEvents()
        assert w.image_panel.displayed_array() is not None
    w.image_panel.mode.setCurrentIndex(0)


def test_overview_and_multi_study(window):
    app, w = window
    w.open_path(B16)
    w.show_overview()
    app.processEvents()
    assert w.overview.table.rowCount() == 29
    w.overview.close()
    w.open_path(DATA)
    assert w.scan_list.tree.topLevelItemCount() == 4
