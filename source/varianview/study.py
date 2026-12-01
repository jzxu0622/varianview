"""Discovery of scans in a VnmrJ study folder.

A study folder holds ``<scan>.fid`` (raw data + procpar) and ``<scan>.img`` (reconstructed FDF
images) folders, either directly or in a ``data/`` subfolder. ``study.xml`` maps scans to
protocol titles.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .fdf import FDF_NAME_RE, list_fdf_files
from .procpar import Procpar, read_procpar

SCAN_SUFFIXES = (".fid", ".img")


@dataclass
class QueueEntry:
    node_id: str
    title: str
    status: str
    data: str
    exp: str


@dataclass
class ScanSummary:
    seqfil: str = ""
    pslabel: str = ""
    comment: str = ""
    title: str = ""
    time_run: datetime | None = None
    arraydim: int = 1
    ns: int = 1
    n_fdf: int = 0
    n_images: int = 0
    n_slices: int = 0
    error: str = ""


def parse_vnmr_time(s: str) -> datetime | None:
    s = (s or "").strip()
    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def _log_time(log_path: Path) -> datetime | None:
    try:
        first = log_path.read_text(encoding="latin-1").splitlines()[0]
        return datetime.strptime(first.split(": ")[0].strip(), "%a %b %d %H:%M:%S %Y")
    except (OSError, IndexError, ValueError):
        return None


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


@dataclass(eq=False)
class Scan:
    name: str
    fid_dir: Path | None = None
    img_dir: Path | None = None
    study: "Study | None" = field(default=None, repr=False)
    _procpar: Procpar | None = field(default=None, repr=False)
    _procpar_error: str = field(default="", repr=False)
    _summary: ScanSummary | None = field(default=None, repr=False)

    @property
    def has_images(self) -> bool:
        return self.img_dir is not None and any(p.suffix.lower() == ".fdf" for p in self.img_dir.iterdir())

    @property
    def has_fid(self) -> bool:
        return self.fid_dir is not None and (self.fid_dir / "fid").is_file()

    @property
    def path(self) -> Path:
        return self.fid_dir or self.img_dir

    @property
    def procpar_path(self) -> Path | None:
        for d in (self.fid_dir, self.img_dir):
            if d is not None and (d / "procpar").is_file():
                return d / "procpar"
        return None

    @property
    def procpar(self) -> Procpar | None:
        if self._procpar is None and not self._procpar_error:
            p = self.procpar_path
            if p is None:
                self._procpar_error = "no procpar file"
            else:
                try:
                    self._procpar = read_procpar(p)
                except Exception as exc:  # noqa: BLE001 - shown to the user
                    self._procpar_error = f"{type(exc).__name__}: {exc}"
        return self._procpar

    @property
    def procpar_error(self) -> str:
        return self._procpar_error

    def fdf_files(self) -> list[Path]:
        return list_fdf_files(self.img_dir) if self.img_dir is not None else []

    def read_text_file(self, name: str) -> str:
        for d in (self.fid_dir, self.img_dir):
            if d is not None and (d / name).is_file():
                return (d / name).read_text(encoding="latin-1", errors="replace")
        return ""

    @property
    def summary(self) -> ScanSummary:
        if self._summary is None:
            s = ScanSummary()
            pp = self.procpar
            if pp is not None:
                s.seqfil = pp.str("seqfil")
                s.pslabel = pp.str("pslabel")
                s.comment = pp.str("comment")
                s.time_run = parse_vnmr_time(pp.str("time_run"))
                s.arraydim = int(pp.num("arraydim", 1) or 1)
                s.ns = int(pp.num("ns", 1) or 1)
            else:
                s.error = self._procpar_error
            if s.time_run is None and self.fid_dir is not None:
                s.time_run = _log_time(self.fid_dir / "log")
            if self.study is not None:
                q = self.study.queue_entry(self.name)
                if q is not None:
                    s.title = q.title
            if self.img_dir is not None:
                imgs, slices = set(), set()
                for f in self.fdf_files():
                    m = FDF_NAME_RE.search(f.name)
                    if m:
                        slices.add(int(m.group(1)))
                        imgs.add(int(m.group(2)))
                    s.n_fdf += 1
                s.n_images, s.n_slices = len(imgs), len(slices)
            self._summary = s
        return self._summary

    @property
    def label(self) -> str:
        return self.summary.comment or self.summary.title


def discover_scans(root: Path) -> list[Scan]:
    root = Path(root)
    found: dict[str, Scan] = {}
    for base in (root, root / "data"):
        if not base.is_dir():
            continue
        for p in base.iterdir():
            if p.is_dir() and p.suffix.lower() in SCAN_SUFFIXES:
                scan = found.setdefault(p.stem, Scan(p.stem))
                if p.suffix.lower() == ".fid":
                    scan.fid_dir = p
                else:
                    scan.img_dir = p
    return list(found.values())


def parse_study_xml(path: Path) -> list[QueueEntry]:
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError):
        return []
    out = []
    for el in tree.iter("action"):
        data = el.get("data", "") or ""
        if data in ("", "null"):
            continue
        out.append(QueueEntry(el.get("id", ""), el.get("title", ""), el.get("status", ""),
                              data, el.get("exp", "")))
    return out


def is_study_dir(p: Path) -> bool:
    p = Path(p)
    if not p.is_dir() or p.suffix.lower() in SCAN_SUFFIXES:
        return False
    if (p / "study.xml").is_file() or (p / "studypar").is_file():
        return True
    for base in (p, p / "data"):
        if base.is_dir() and any(c.is_dir() and c.suffix.lower() in SCAN_SUFFIXES for c in base.iterdir()):
            return True
    return False


@dataclass(eq=False)
class Study:
    root: Path
    scans: list[Scan] = field(default_factory=list)
    queue: list[QueueEntry] = field(default_factory=list)
    studypar: Procpar | None = None

    @property
    def name(self) -> str:
        return self.root.name

    def queue_entry(self, scan_name: str) -> QueueEntry | None:
        for q in self.queue:
            if Path(q.data).name == scan_name:
                return q
        return None

    def scan(self, name: str) -> Scan | None:
        return next((s for s in self.scans if s.name == name), None)

    @classmethod
    def open(cls, path) -> "Study":
        root = Path(path).resolve()
        study = cls(root)
        study.queue = parse_study_xml(root / "study.xml")
        if (root / "studypar").is_file():
            try:
                study.studypar = read_procpar(root / "studypar")
            except Exception:  # noqa: BLE001
                study.studypar = None
        study.scans = discover_scans(root)
        for s in study.scans:
            s.study = study
        study.scans = sort_scans(study.scans)
        return study


def sort_scans(scans: list[Scan]) -> list[Scan]:
    def key(s: Scan):
        t = s.summary.time_run
        return (t is None, t or datetime.min, natural_key(s.name))
    return sorted(scans, key=key)


def study_root_of_scan(scan_dir: Path) -> Path:
    """Study folder that holds ``scan_dir`` (``<study>/x.fid`` or ``<study>/data/x.fid``)."""
    parent = Path(scan_dir).parent
    if parent.name == "data" and ((parent.parent / "study.xml").is_file() or (parent.parent / "studypar").is_file()):
        return parent.parent
    return parent


def find_studies(path, max_depth: int = 3) -> list[Study]:
    """Open ``path`` as a study, or every study folder found below it (up to ``max_depth``)."""
    path = Path(path).expanduser().resolve()
    if path.is_file():
        path = path.parent
    if path.suffix.lower() in SCAN_SUFFIXES:          # a single scan folder: open its study
        path = study_root_of_scan(path)
    if is_study_dir(path):
        return [Study.open(path)]
    studies: list[Study] = []

    def walk(p: Path, depth: int):
        if depth > max_depth:
            return
        try:
            children = sorted((c for c in p.iterdir() if c.is_dir()), key=lambda c: natural_key(c.name))
        except OSError:
            return
        for c in children:
            if c.suffix.lower() in SCAN_SUFFIXES:
                continue
            if is_study_dir(c):
                studies.append(Study.open(c))
            else:
                walk(c, depth + 1)

    walk(path, 1)
    return studies
