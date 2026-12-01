"""Key-parameter definitions, unit conversion, derived values and arrayed-parameter tables.

Notes on Varian conventions used here (verified on the example data):

* ``image`` array: 1 = real image, 0/-1/-2 = EPI reference scans. FDF ``array_index`` k is the
  k-th element with ``image == 1``. Without an arrayed ``image`` every element is a real image.
* ``bvalue`` may have 1 value, one value per real image, or one per array element. The ``bvalue``
  written into FDF headers is shifted by one element and must not be used.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from .procpar import Procpar, format_value, parse_array_spec
from .study import Scan, parse_vnmr_time

DEFAULT_KEY_PARAMS_FILE = Path(__file__).with_name("default_key_params.json")
B_ARRAY_PARAMS = ("bvalrr", "bvalpp", "bvalss", "bvalrp", "bvalrs", "bvalsp")


# --------------------------------------------------------------------------- key parameter specs
@dataclass
class KeyParamSpec:
    label: str
    group: str = ""
    param: str = ""        # procpar parameter name, or ...
    derived: str = ""      # ... name of a built-in derived value (see DERIVED)
    unit: str = ""
    scale: float = 1.0
    enabled: bool = True

    @property
    def key(self) -> str:
        return f"derived:{self.derived}" if self.derived else self.param

    def to_dict(self) -> dict:
        d = asdict(self)
        return {k: v for k, v in d.items() if v not in ("", None) or k == "label"}

    @classmethod
    def from_dict(cls, d: dict) -> "KeyParamSpec":
        names = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in names})


def load_key_params(path: Path | None = None) -> list[KeyParamSpec]:
    p = Path(path) if path else DEFAULT_KEY_PARAMS_FILE
    data = json.loads(p.read_text(encoding="utf-8"))
    return [KeyParamSpec.from_dict(d) for d in data]


def save_key_params(specs: list[KeyParamSpec], path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([s.to_dict() for s in specs], indent=1), encoding="utf-8")


# --------------------------------------------------------------------------- array helpers
def arraydim(pp: Procpar) -> int:
    return max(1, int(pp.num("arraydim", 1) or 1))


def real_image_elements(pp: Procpar) -> np.ndarray:
    """Array-element indices (0-based) that produce real images (FDF array_index order)."""
    n = arraydim(pp)
    img = pp.arr("image")
    if img is not None and len(img) == n and n > 1:
        return np.flatnonzero(img == 1)
    return np.arange(n)


def aligned_bvalues(pp: Procpar) -> tuple[np.ndarray | None, str]:
    """b-value (s/mm^2) per array element (NaN for reference scans), and the alignment mode."""
    b = pp.arr("bvalue")
    if b is None or pp.param("bvalue").is_string:
        return None, "none"
    n = arraydim(pp)
    real = real_image_elements(pp)
    out = np.full(n, np.nan)
    if len(b) == 1:
        out[real] = b[0]
        return out, "single"
    if len(b) == n:
        out[:] = b
        return out, "per element"
    if len(b) == len(real):
        out[real] = b
        return out, "per real image"
    return None, f"unaligned ({len(b)} values, arraydim {n}, {len(real)} real images)"


def diffusion_on(pp: Procpar) -> bool:
    """diff='y', or (no diff flag) an arrayed bvalue with non-zero entries."""
    d = pp.str("diff")
    if d:
        return d == "y"
    b = pp.arr("bvalue")
    return b is not None and not pp.param("bvalue").is_string and len(b) > 1 and float(np.max(b)) > 0


def element_values(pp: Procpar, name: str) -> np.ndarray | None:
    """Values of ``name`` per array element, honouring joint/nested arrays; None if not per-element."""
    p = pp.param(name)
    if p is None:
        return None
    n = arraydim(pp)
    vals = p.as_array()
    groups = parse_array_spec(pp.str("array"))
    sizes = []
    gi_of = None
    for gi, g in enumerate(groups):
        lens = [len(pp.param(x)) for x in g if pp.param(x) is not None]
        sizes.append(max(lens) if lens else 1)
        if name in g:
            gi_of = gi
    if gi_of is not None and len(groups) > 1 and int(np.prod(sizes)) == n:
        # nested arrays: first listed varies slowest (unverified convention)
        idx = np.unravel_index(np.arange(n), sizes)[gi_of]
        return np.array([vals[i] if i < len(vals) else vals[-1] for i in idx], dtype=vals.dtype)
    if len(vals) == n:
        return vals
    if len(vals) == 1:
        return np.repeat(vals, n)
    return None


@dataclass
class ArrayTable:
    columns: list[str]
    units: list[str]
    rows: list[list]                 # display values
    is_real: list[bool]
    elem_to_fdf: dict = field(default_factory=dict)   # 0-based element -> 0-based fdf image
    fdf_to_elem: dict = field(default_factory=dict)
    b_mode: str = ""
    warnings: list = field(default_factory=list)


def build_array_table(pp: Procpar, n_fdf_images: int | None = None) -> ArrayTable:
    n = arraydim(pp)
    real = real_image_elements(pp)
    elem_to_fdf = {int(e): k for k, e in enumerate(real)}
    fdf_to_elem = {k: int(e) for k, e in enumerate(real)}
    warnings = []
    if n_fdf_images is not None and n_fdf_images != len(real):
        warnings.append(f"{len(real)} real images expected from procpar, {n_fdf_images} found in .img")

    names: list[str] = []
    groups = parse_array_spec(pp.str("array"))
    if len(groups) > 1:
        warnings.append("nested arrays: element order assumes the first listed parameter varies slowest")
    for g in groups:
        for x in g:
            if x not in names:
                names.append(x)
    for extra in ("dro", "dpe", "dsl"):
        v = pp.arr(extra)
        if extra not in names and v is not None and len(v) == n and n > 1:
            names.append(extra)

    columns, units, cols_data = ["element", "fdf image"], ["", ""], []
    b, b_mode = aligned_bvalues(pp)
    if b is not None and diffusion_on(pp):
        columns.append("b")
        units.append("s/mm²")
        cols_data.append(b)
    elif b_mode.startswith("unaligned"):
        warnings.append(f"bvalue {b_mode}: raw list shown in Key parameters")
    for x in names:
        v = element_values(pp, x)
        if v is None:
            continue
        columns.append(x)
        units.append("")
        cols_data.append(v)
    for x in B_ARRAY_PARAMS:
        v = pp.arr(x)
        if v is not None and len(v) == n and n > 1 and np.any(v != v[0]):
            columns.append(x)
            units.append("")
            cols_data.append(v)

    rows, is_real = [], []
    for e in range(n):
        k = elem_to_fdf.get(e)
        row = [e + 1, "" if k is None else k + 1]
        for v in cols_data:
            x = v[e]
            row.append("" if isinstance(x, float) and np.isnan(x) else format_value(x if isinstance(x, str) else float(x)))
        rows.append(row)
        is_real.append(k is not None)
    return ArrayTable(columns, units, rows, is_real, elem_to_fdf, fdf_to_elem, b_mode, warnings)


# --------------------------------------------------------------------------- shapex / OGSE
_SHAPEX_RE = re.compile(r"^(t?)(cos|sin)_delta(\d+)_n(\d+)$", re.I)


def parse_shapex(s: str) -> dict:
    """``tcos_delta40_n2`` -> {'kind': 'OGSE', 'waveform': 'trapezoid-cosine', 'n': 2, 'delta_ms': 40}."""
    s = (s or "").strip()
    m = _SHAPEX_RE.match(s)
    if m:
        trap, fn, delta, n = m.groups()
        return {"kind": "OGSE", "waveform": ("trapezoid-" if trap else "") + ("cosine" if fn.lower() == "cos" else "sine"),
                "n": int(n), "delta_ms": float(delta)}
    if re.match(r"^diff\d*$", s, re.I):
        return {"kind": "PGSE", "waveform": "pulsed (PGSE)", "n": None, "delta_ms": None}
    return {"kind": "", "waveform": s, "n": None, "delta_ms": None}


def ogse_frequency(pp: Procpar) -> float | None:
    info = parse_shapex(pp.str("shapex"))
    if info["kind"] != "OGSE":
        return None
    n = pp.num("ncycles") or info["n"]
    tdelta = pp.num("tdelta")
    if not n or not tdelta:
        return None
    return n / tdelta


# --------------------------------------------------------------------------- derived values
@dataclass
class ParamContext:
    scan: Scan
    pp: Procpar
    fdf_header: object | None = None     # FdfHeader of the displayed image (or first image)
    current_elem: int | None = None      # 0-based array element of the displayed image


def _fmt(v, scale=1.0, digits=6) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    return format_value(float(v) * scale) if digits == 6 else f"{float(v) * scale:.{digits}f}"


def _fmt_list(vals, scale=1.0, max_items=10) -> str:
    vals = list(vals)
    s = ", ".join(_fmt(v, scale) for v in vals[:max_items])
    if len(vals) > max_items:
        s += f", … ({len(vals)})"
    return s


def _d_scan_name(c: ParamContext):
    return c.scan.name


def _d_title(c: ParamContext):
    return c.scan.summary.title


def _d_time_run(c: ParamContext):
    t = parse_vnmr_time(c.pp.str("time_run")) or c.scan.summary.time_run
    return t.strftime("%Y-%m-%d %H:%M:%S") if t else ""


def _d_duration(c: ParamContext):
    t0, t1 = parse_vnmr_time(c.pp.str("time_run")), parse_vnmr_time(c.pp.str("time_complete"))
    if not (t0 and t1):
        return ""
    sec = int((t1 - t0).total_seconds())
    return f"{sec // 60}:{sec % 60:02d}"


def _d_orientation(c: ParamContext):
    o = c.pp.str("orient")
    ang = [c.pp.num(x) for x in ("psi", "phi", "theta")]
    if all(a is not None for a in ang):
        o += f"  (psi {format_value(ang[0])}, phi {format_value(ang[1])}, theta {format_value(ang[2])})"
    return o


def _d_fov(c: ParamContext):
    lro, lpe = c.pp.num("lro"), c.pp.num("lpe")
    if lro is None or lpe is None:
        return ""
    s = f"{_fmt(lro, 10)} × {_fmt(lpe, 10)}"
    lpe2 = c.pp.num("lpe2")
    if lpe2:
        s += f" × {_fmt(lpe2, 10)}"
    return s


def _d_matrix(c: ParamContext):
    h = c.fdf_header
    if h is not None and len(getattr(h, "matrix", [])) >= 2:
        m = h.matrix   # Varian 2D fdf: dim1 = phase encode, dim2 = readout
        return f"{m[1]} × {m[0]}" + (f" × {m[2]}" if len(m) > 2 else "") + "  (ro × pe)"
    pp = c.pp
    nro = pp.num("nread") or (pp.num("np") or 0) / 2
    npe = pp.num("nphase") or pp.num("nv") or 0
    return f"{_fmt(nro)} × {_fmt(npe)}  (ro × pe)" if nro and npe else ""


def _d_voxel(c: ParamContext):
    h = c.fdf_header
    thk = c.pp.num("thk")
    if h is not None and getattr(h, "pixel_mm", None):
        pm = h.pixel_mm
        px = [f"{pm[1]:.3g}", f"{pm[0]:.3g}"] if len(pm) >= 2 else [f"{p:.3g}" for p in pm]
        if thk:
            px.append(f"{thk:.3g}")
        return " × ".join(px)
    return ""


def _d_slice_gap(c: ParamContext):
    pss = c.pp.arr("pss")
    if pss is None or len(pss) < 2:
        return ""
    d = np.diff(np.sort(pss)) * 10
    return _fmt(float(np.median(d))) if np.allclose(d, d[0], atol=1e-4) else _fmt_list(d)


def _d_pss(c: ParamContext):
    pss = c.pp.arr("pss")
    return "" if pss is None else _fmt_list(pss, 10, 8)


def _d_waveform(c: ParamContext):
    s = c.pp.str("shapex")
    if not s or not diffusion_on(c.pp):
        return ""
    return parse_shapex(s)["waveform"]


def _d_ogse_freq(c: ParamContext):
    if not diffusion_on(c.pp):
        return ""
    info = parse_shapex(c.pp.str("shapex"))
    if info["kind"] == "PGSE":
        return "PGSE"
    f = ogse_frequency(c.pp)
    return "" if f is None else _fmt(round(f, 3))


def _d_gdiff(c: ParamContext):
    g = c.pp.num("gdiff")
    if g is None:
        return ""
    return f"{g:.4g} G/cm = {g * 10:.4g} mT/m"


def _d_b_current(c: ParamContext):
    b, _ = aligned_bvalues(c.pp)
    if b is None or c.current_elem is None or c.current_elem >= len(b):
        return ""
    v = b[c.current_elem]
    return "" if np.isnan(v) else _fmt(round(float(v), 3))


def _d_bvalues(c: ParamContext):
    if not diffusion_on(c.pp):
        return ""
    b, mode = aligned_bvalues(c.pp)
    if b is None:
        raw = c.pp.arr("bvalue")
        return "" if raw is None else f"{_fmt_list(raw)}  [{mode}]"
    real = b[real_image_elements(c.pp)]
    real = real[~np.isnan(real)]
    if real.size == 0:
        return ""
    u = np.unique(np.round(real, 1))
    return _fmt_list(u)


def _d_ndirs(c: ParamContext):
    pp = c.pp
    if not diffusion_on(pp):
        return ""
    vecs = [pp.arr(x) for x in ("dro", "dpe", "dsl")]
    if any(v is None for v in vecs):
        return ""
    n = arraydim(pp)
    vecs = [v if len(v) == n else np.repeat(v[:1], n) for v in vecs]
    g = np.stack(vecs, 1)[real_image_elements(pp)]
    norm = np.linalg.norm(g, axis=1)
    g = g[norm > 1e-6] / norm[norm > 1e-6, None]
    if g.size == 0:
        return "0"
    # directions up to sign
    sign = np.sign(g[np.arange(len(g)), np.argmax(np.abs(g) > 1e-6, axis=1)])
    u = np.unique(np.round(g * sign[:, None], 3), axis=0)
    return str(len(u))


def _d_n_images(c: ParamContext):
    return str(len(real_image_elements(c.pp)))


def _d_b0(c: ParamContext):
    b0 = c.pp.num("B0")
    return "" if not b0 else f"{b0 / 1e4:.3f}"


def _d_image_files(c: ParamContext):
    s = c.scan.summary
    if not s.n_fdf:
        return "none (raw fid only)"
    return f"{s.n_fdf} fdf ({s.n_slices} slices × {s.n_images} images)"


DERIVED: dict[str, tuple[str, Callable[[ParamContext], str]]] = {
    "scan_name": ("Scan folder name", _d_scan_name),
    "title": ("Protocol title from study.xml", _d_title),
    "time_run": ("Acquisition start (time_run)", _d_time_run),
    "duration": ("time_complete − time_run (min:s)", _d_duration),
    "orientation": ("orient and psi/phi/theta", _d_orientation),
    "fov": ("lro × lpe (× lpe2) in mm", _d_fov),
    "matrix": ("Image matrix from the fdf header", _d_matrix),
    "voxel": ("Pixel size from fdf span/matrix, and thk", _d_voxel),
    "slice_spacing": ("Spacing between slice centres (pss)", _d_slice_gap),
    "pss_mm": ("Slice positions pss in mm", _d_pss),
    "waveform": ("Diffusion waveform from shapex", _d_waveform),
    "ogse_freq": ("OGSE frequency = ncycles / tdelta", _d_ogse_freq),
    "gdiff": ("Diffusion gradient amplitude", _d_gdiff),
    "b_current": ("b-value of the displayed image (procpar bvalue, aligned)", _d_b_current),
    "bvalues": ("Distinct b-values of the real images", _d_bvalues),
    "n_directions": ("Distinct diffusion directions (dro/dpe/dsl, up to sign)", _d_ndirs),
    "n_images": ("Number of real (non-reference) images", _d_n_images),
    "b0_tesla": ("Field strength B0", _d_b0),
    "image_files": ("Reconstructed image files", _d_image_files),
}


@dataclass
class KeyParamRow:
    group: str
    label: str
    value: str
    unit: str
    source: str
    tooltip: str = ""


def evaluate_spec(spec: KeyParamSpec, ctx: ParamContext) -> KeyParamRow:
    if spec.derived:
        desc, fn = DERIVED.get(spec.derived, (f"unknown derived value '{spec.derived}'", lambda c: "?"))
        try:
            value = fn(ctx)
        except Exception as exc:  # noqa: BLE001
            value = f"error: {exc}"
        return KeyParamRow(spec.group, spec.label, value, spec.unit, f"derived:{spec.derived}", desc)
    p = ctx.pp.param(spec.param)
    if p is None:
        return KeyParamRow(spec.group, spec.label, "", spec.unit, spec.param, "not in procpar")
    if p.is_string:
        value = p.format(8)
    else:
        value = _fmt_list(p.values, spec.scale, 10)
    tip = f"procpar {spec.param} = {p.format(30)}  ({p.subtype_name})"
    if spec.scale != 1:
        tip += f"; shown ×{format_value(float(spec.scale))}"
    return KeyParamRow(spec.group, spec.label, value, spec.unit, spec.param, tip)


def key_parameters(specs: list[KeyParamSpec], ctx: ParamContext) -> list[KeyParamRow]:
    return [evaluate_spec(s, ctx) for s in specs if s.enabled]


def overview_rows(scans: list[Scan], specs: list[KeyParamSpec]) -> list[list[str]]:
    rows = []
    for scan in scans:
        pp = scan.procpar
        if pp is None:
            rows.append(["" for _ in specs])
            continue
        hdr = None
        files = scan.fdf_files()
        if files:
            from .fdf import read_fdf_header
            try:
                hdr = read_fdf_header(files[0])
            except Exception:  # noqa: BLE001
                hdr = None
        ctx = ParamContext(scan, pp, hdr, None)
        rows.append([evaluate_spec(s, ctx).value for s in specs])
    return rows
