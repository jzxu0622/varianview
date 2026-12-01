"""Reader for Varian/Agilent VnmrJ ``procpar`` (and ``studypar``) parameter files.

Each parameter is stored as::

    name subtype basictype maxvalue minvalue stepsize Ggroup Dgroup protection active intptr
    N v1 v2 ... vN            (string values may continue on following lines)
    M e1 e2 ... eM            (enumeration of allowed values)

The file is tokenized as a whole (quoted strings or bare words), so multi-line string
arrays and escaped quotes are handled without depending on line breaks.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SUBTYPES = {0: "undefined", 1: "real", 2: "string", 3: "delay", 4: "flag",
            5: "frequency", 6: "pulse", 7: "integer"}
GROUPS = {0: "all", 1: "sample", 2: "acquisition", 3: "processing", 4: "display",
          5: "spectrometer"}

_TOKEN_RE = re.compile(r'"((?:[^"\\]|\\.)*)"|(\S+)', re.S)


@dataclass(frozen=True)
class Param:
    name: str
    subtype: int
    basictype: int
    maxvalue: float
    minvalue: float
    stepsize: float
    ggroup: int
    dgroup: int
    protection: int
    active: int
    intptr: int
    values: tuple
    enums: tuple = ()

    @property
    def is_string(self) -> bool:
        return self.basictype == 2

    @property
    def subtype_name(self) -> str:
        return SUBTYPES.get(self.subtype, str(self.subtype))

    @property
    def group_name(self) -> str:
        return GROUPS.get(self.ggroup, str(self.ggroup))

    def __len__(self) -> int:
        return len(self.values)

    def value(self, i: int = 0, default=None):
        try:
            return self.values[i]
        except IndexError:
            return default

    def as_array(self) -> np.ndarray:
        if self.is_string:
            return np.array(self.values, dtype=object)
        return np.asarray(self.values, dtype=float)

    def format(self, max_items: int = 12) -> str:
        vals = [format_value(v) for v in self.values[:max_items]]
        s = ", ".join(vals) if not self.is_string or len(vals) > 1 else (vals[0] if vals else "")
        if len(self.values) > max_items:
            s += f", … ({len(self.values)} values)"
        return s


def format_value(v) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    return f"{v:.6g}"


def _unescape(s: str) -> str:
    return s.replace('\\"', '"').replace("\\\\", "\\")


class Procpar(Mapping):
    """Mapping name -> Param with convenience accessors."""

    def __init__(self, params: dict[str, Param], path: Path | None = None):
        self._params = params
        self.path = path

    def __getitem__(self, name: str) -> Param:
        return self._params[name]

    def __iter__(self):
        return iter(self._params)

    def __len__(self) -> int:
        return len(self._params)

    def get(self, name: str, default=None, index: int = 0):
        """Value ``index`` of parameter ``name`` (not the Param object), or ``default``."""
        p = self._params.get(name)
        if p is None:
            return default
        return p.value(index, default)

    def param(self, name: str) -> Param | None:
        return self._params.get(name)

    def arr(self, name: str) -> np.ndarray | None:
        p = self._params.get(name)
        return None if p is None else p.as_array()

    def str(self, name: str, default: str = "") -> str:
        v = self.get(name)
        return v if isinstance(v, str) else default

    def num(self, name: str, default: float | None = None) -> float | None:
        v = self.get(name)
        return v if isinstance(v, float) else default


def parse_procpar_text(text: str, path: Path | None = None) -> Procpar:
    tokens = [(m.group(1) is not None, m.group(1) if m.group(1) is not None else m.group(2))
              for m in _TOKEN_RE.finditer(text)]
    params: dict[str, Param] = {}
    i, n = 0, len(tokens)

    def take_value(tok):
        quoted, s = tok
        if quoted:
            return _unescape(s)
        try:
            return float(s)
        except ValueError:
            return s

    while i + 11 < n:
        try:
            name = tokens[i][1]
            hdr = [float(t[1]) for t in tokens[i + 1:i + 11]]
            i += 11
            nvals = int(tokens[i][1]); i += 1
            vals = tuple(take_value(t) for t in tokens[i:i + nvals]); i += nvals
            nenum = int(tokens[i][1]); i += 1
            enums = tuple(take_value(t) for t in tokens[i:i + nenum]); i += nenum
        except (ValueError, IndexError):
            break  # truncated / malformed tail: keep what was parsed
        subtype, basictype = int(hdr[0]), int(hdr[1])
        if basictype == 2:
            vals = tuple(v if isinstance(v, str) else format_value(v) for v in vals)
        params[name] = Param(name, subtype, basictype, hdr[2], hdr[3], hdr[4],
                             int(hdr[5]), int(hdr[6]), int(hdr[7]), int(hdr[8]), int(hdr[9]),
                             vals, enums)
    return Procpar(params, path)


def read_procpar(path) -> Procpar:
    path = Path(path)
    return parse_procpar_text(path.read_text(encoding="latin-1"), path)


def parse_array_spec(spec: str) -> list[list[str]]:
    """Parse the ``array`` parameter.

    ``"(image,dro,dpe,dsl)"`` -> ``[['image','dro','dpe','dsl']]`` (jointly arrayed),
    ``"a,b"`` -> ``[['a'], ['b']]`` (nested, first varies slowest), ``""`` -> ``[]``.
    """
    spec = (spec or "").strip()
    groups: list[list[str]] = []
    for m in re.finditer(r"\(([^)]*)\)|([^,()\s]+)", spec):
        if m.group(1) is not None:
            names = [s.strip() for s in m.group(1).split(",") if s.strip()]
            if names:
                groups.append(names)
        elif m.group(2):
            groups.append([m.group(2)])
    return groups
