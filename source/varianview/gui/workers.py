"""Background loading of FDF stacks with a small LRU cache."""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from ..fdf import FdfStack, load_fdf_dir

CACHE_BYTES = 1 << 30   # ~1 GB


class StackCache:
    def __init__(self, max_bytes: int = CACHE_BYTES):
        self.max_bytes = max_bytes
        self._d: OrderedDict[Path, FdfStack] = OrderedDict()

    def get(self, key: Path) -> FdfStack | None:
        st = self._d.get(key)
        if st is not None:
            self._d.move_to_end(key)
        return st

    def put(self, key: Path, st: FdfStack) -> None:
        self._d[key] = st
        self._d.move_to_end(key)
        while len(self._d) > 1 and sum(s.nbytes for s in self._d.values()) > self.max_bytes:
            self._d.popitem(last=False)

    def clear(self) -> None:
        self._d.clear()


class _LoadThread(QThread):
    progress = pyqtSignal(int, int, int)      # token, done, total
    loaded = pyqtSignal(int, object, object)  # token, path, FdfStack
    failed = pyqtSignal(int, object, str)     # token, path, message

    def __init__(self, token: int, path: Path, parent=None):
        super().__init__(parent)
        self.token, self.path = token, path

    def run(self):
        try:
            st = load_fdf_dir(self.path,
                              progress=lambda d, t: self.progress.emit(self.token, d, t),
                              cancel=self.isInterruptionRequested)
        except InterruptedError:
            return
        except Exception as exc:  # noqa: BLE001 - reported in the GUI
            self.failed.emit(self.token, self.path, f"{type(exc).__name__}: {exc}")
            return
        self.loaded.emit(self.token, self.path, st)


class StackLoader(QObject):
    """Loads one stack at a time; results of superseded requests are dropped."""
    progress = pyqtSignal(int, int)
    loaded = pyqtSignal(object, object)   # path, FdfStack
    failed = pyqtSignal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cache = StackCache()
        self._token = 0
        self._threads: set[_LoadThread] = set()

    def request(self, path: Path) -> FdfStack | None:
        """Return the cached stack immediately, or start loading and return None."""
        self._token += 1
        for t in self._threads:
            t.requestInterruption()
        st = self.cache.get(path)
        if st is not None:
            return st
        t = _LoadThread(self._token, path)
        t.progress.connect(self._on_progress)
        t.loaded.connect(self._on_loaded)
        t.failed.connect(self._on_failed)
        t.finished.connect(lambda t=t: self._threads.discard(t))
        self._threads.add(t)
        t.start()
        return None

    def cancel(self):
        self._token += 1
        for t in self._threads:
            t.requestInterruption()

    def _on_progress(self, token, done, total):
        if token == self._token:
            self.progress.emit(done, total)

    def _on_loaded(self, token, path, st):
        self.cache.put(path, st)
        if token == self._token:
            self.loaded.emit(path, st)

    def _on_failed(self, token, path, msg):
        if token == self._token:
            self.failed.emit(path, msg)

    def shutdown(self):
        for t in list(self._threads):
            t.requestInterruption()
            t.wait(2000)
