"""Reader for Varian/Agilent FDF image files (the ``.img`` folders written by VnmrJ recon).

An FDF file is a C-like ASCII header (``float matrix[] = {32, 64};`` ...) terminated by a NUL
byte, followed by the binary pixel data, which occupies the last ``prod(matrix)*bits/8`` bytes.
The first matrix dimension varies fastest, so a rank-2 frame is ``reshape(matrix[1], matrix[0])``
(rows = dim2, columns = dim1).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

FDF_NAME_RE = re.compile(r"(?:slice|slab)(\d+)image(\d+)echo(\d+)\.fdf$", re.I)
_LINE_RE = re.compile(r"^\s*(float|int|char)\s*(\*?)\s*(\w+)\s*(\[\])?\s*=\s*(.*?);", re.M)
_ITEM_RE = re.compile(r'"((?:[^"\\]|\\.)*)"|([^,\s{}]+)')


def _convert(token_quoted: str | None, token_bare: str | None, ctype: str):
    if token_quoted is not None:
        return token_quoted
    try:
        v = float(token_bare)
    except (TypeError, ValueError):
        return token_bare
    return int(v) if ctype == "int" and v.is_integer() else v


def parse_fdf_header(text: str) -> dict:
    fields: dict = {}
    for m in _LINE_RE.finditer(text):
        ctype, _ptr, name, is_arr, rhs = m.groups()
        items = [_convert(a.group(1), a.group(2), ctype) for a in _ITEM_RE.finditer(rhs)]
        if is_arr:
            fields[name] = items
        else:
            fields[name] = items[0] if items else None
    return fields


@dataclass
class FdfHeader:
    fields: dict
    raw: str = ""

    def get(self, key, default=None):
        return self.fields.get(key, default)

    @property
    def rank(self) -> int:
        return int(self.fields.get("rank", len(self.matrix)))

    @property
    def matrix(self) -> list[int]:
        return [int(round(v)) for v in self.fields.get("matrix", [])]

    @property
    def span(self) -> list[float]:
        """Field of view per matrix dimension (cm for spatial axes)."""
        return [float(v) for v in self.fields.get("span", [])]

    @property
    def pixel_mm(self) -> list[float]:
        """Pixel size per matrix dimension in mm (dim1, dim2[, dim3])."""
        return [10.0 * s / m for s, m in zip(self.span, self.matrix) if m]

    @property
    def slice_no(self) -> int:
        return int(self.fields.get("slice_no", 1))

    @property
    def slices(self) -> int:
        return int(self.fields.get("slices", 1))

    @property
    def array_index(self) -> int:
        return int(self.fields.get("array_index", 1))

    @property
    def array_dim(self) -> int:
        return int(round(float(self.fields.get("array_dim", 1))))

    @property
    def echo_no(self) -> int:
        return int(self.fields.get("echo_no", 1))

    @property
    def echoes(self) -> int:
        return int(self.fields.get("echoes", 1))

    @property
    def location(self) -> np.ndarray:
        """Slice centre in the image's logical frame (cm)."""
        return np.asarray(self.fields.get("location", [0, 0, 0]), dtype=float)

    @property
    def orientation(self) -> np.ndarray:
        """3x3; rows = magnet-frame directions of dim1, dim2 and the slice normal."""
        o = self.fields.get("orientation")
        if not o or len(o) != 9:
            return np.eye(3)
        return np.asarray(o, dtype=float).reshape(3, 3)

    @property
    def roi(self) -> np.ndarray:
        return np.asarray(self.fields.get("roi", self.span + [0.0]), dtype=float)

    def dtype(self) -> np.dtype:
        return fdf_dtype(self.fields.get("storage", "float"), int(self.fields.get("bits", 32)),
                         int(self.fields.get("bigendian", 1)))


def fdf_dtype(storage: str, bits: int, bigendian: int) -> np.dtype:
    order = ">" if bigendian else "<"
    if str(storage).lower().startswith("float"):
        code = {32: "f4", 64: "f8"}.get(bits, "f4")
    else:
        code = {8: "u1", 16: "i2", 32: "i4"}.get(bits, "i4")
    return np.dtype(order + code)


def read_fdf_header(path) -> FdfHeader:
    with open(path, "rb") as f:
        head = f.read(8192)
    end = head.find(b"\x00")
    raw = head[:end if end >= 0 else len(head)].decode("latin-1")
    return FdfHeader(parse_fdf_header(raw), raw)


def read_fdf(path) -> tuple[FdfHeader, np.ndarray]:
    """Return (header, image). Image shape is ``matrix[::-1]`` (rank 2: rows=dim2, cols=dim1)."""
    buf = Path(path).read_bytes()
    end = buf.find(b"\x00")
    raw = buf[:end if end >= 0 else 0].decode("latin-1")
    hdr = FdfHeader(parse_fdf_header(raw), raw)
    dt = hdr.dtype()
    shape = hdr.matrix[::-1]
    count = int(np.prod(shape))
    nbytes = count * dt.itemsize
    if nbytes > len(buf) - (end + 1 if end >= 0 else 0):
        raise ValueError(f"{path}: file shorter than matrix {hdr.matrix} implies")
    data = np.frombuffer(buf, dtype=dt, count=count, offset=len(buf) - nbytes)
    return hdr, data.reshape(shape).astype(np.float32)


@dataclass
class FdfStack:
    """All frames of one ``.img`` folder.

    ``data[echo, image, slice, rows, cols]`` (float32, NaN where a file is missing).
    ``image`` is the fdf ``array_index`` - 1 (real images only, reference scans excluded).
    """
    data: np.ndarray
    headers: dict = field(default_factory=dict)   # (e, i, s) -> FdfHeader
    present: np.ndarray | None = None
    rank: int = 2
    warnings: list = field(default_factory=list)

    @property
    def n_echo(self) -> int:
        return self.data.shape[0]

    @property
    def n_image(self) -> int:
        return self.data.shape[1]

    @property
    def n_slice(self) -> int:
        return self.data.shape[2]

    def frame(self, e: int, i: int, s: int) -> np.ndarray:
        return self.data[e, i, s]

    def header(self, e: int, i: int, s: int) -> FdfHeader | None:
        h = self.headers.get((e, i, s))
        if h is None and self.headers:
            # fall back to any header from the same image, then any at all
            for (ee, ii, ss), hh in self.headers.items():
                if ii == i:
                    return hh
            return next(iter(self.headers.values()))
        return h

    @property
    def first_header(self) -> FdfHeader | None:
        return self.headers[min(self.headers)] if self.headers else None

    @property
    def nbytes(self) -> int:
        return int(self.data.nbytes)


def list_fdf_files(img_dir) -> list[Path]:
    return sorted(p for p in Path(img_dir).iterdir() if p.suffix.lower() == ".fdf")


def load_fdf_dir(img_dir, progress: Callable[[int, int], None] | None = None,
                 cancel: Callable[[], bool] | None = None) -> FdfStack:
    files = list_fdf_files(img_dir)
    if not files:
        raise FileNotFoundError(f"No .fdf files in {img_dir}")
    entries = []
    for n, path in enumerate(files):
        if cancel is not None and cancel():
            raise InterruptedError("cancelled")
        hdr, img = read_fdf(path)
        m = FDF_NAME_RE.search(path.name)
        s_no = int(hdr.fields.get("slice_no", m.group(1) if m else 1))
        a_no = int(hdr.fields.get("array_index", m.group(2) if m else 1))
        e_no = int(hdr.fields.get("echo_no", m.group(3) if m else 1))
        entries.append((e_no, a_no, s_no, hdr, img))
        if progress is not None and (n % 16 == 0 or n == len(files) - 1):
            progress(n + 1, len(files))

    warnings: list[str] = []
    rank = entries[0][3].rank
    shapes = {img.shape for *_, img in entries}
    if len(shapes) > 1:
        raise ValueError(f"{img_dir}: frames have different shapes {sorted(shapes)}")
    shape = entries[0][4].shape

    if rank >= 3 and len(shape) == 3:
        # 3D slabs: put the third dimension on the slice axis, slabs concatenated
        nz = shape[0]
        n_e = max(e for e, *_ in entries)
        n_i = max(a for _, a, *_ in entries)
        n_slab = max(s for _, _, s, *_ in entries)
        data = np.full((n_e, n_i, n_slab * nz, shape[1], shape[2]), np.nan, np.float32)
        present = np.zeros(data.shape[:3], bool)
        headers = {}
        for e, a, s, hdr, img in entries:
            z0 = (s - 1) * nz
            data[e - 1, a - 1, z0:z0 + nz] = img
            present[e - 1, a - 1, z0:z0 + nz] = True
            for z in range(nz):
                headers[(e - 1, a - 1, z0 + z)] = hdr
        return FdfStack(data, headers, present, rank, warnings)

    n_e = max(e for e, *_ in entries)
    n_i = max(a for _, a, *_ in entries)
    n_s = max(s for _, _, s, *_ in entries)
    data = np.full((n_e, n_i, n_s) + shape, np.nan, np.float32)
    present = np.zeros((n_e, n_i, n_s), bool)
    headers = {}
    for e, a, s, hdr, img in entries:
        data[e - 1, a - 1, s - 1] = img
        present[e - 1, a - 1, s - 1] = True
        headers[(e - 1, a - 1, s - 1)] = hdr
    missing = int((~present).sum())
    if missing:
        warnings.append(f"{missing} of {present.size} frames missing (shown blank)")
    return FdfStack(data, headers, present, rank, warnings)
