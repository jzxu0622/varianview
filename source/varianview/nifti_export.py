"""Export a scan's FDF images to NIfTI (+ bval/bvec and a JSON sidecar).

Geometry: voxel axes are (fdf dim1 = phase encode, fdf dim2 = readout, slice[, image]).
The affine maps voxel centres to the Varian *magnet* frame in mm using the FDF ``orientation``
(rows = magnet-frame directions of dim1, dim2, slice normal) and ``location`` (slice centre in
the logical frame, cm). No subject-position (prone/supine, head/feet first) conversion is made,
so anatomical left/right labels are not guaranteed.

bvec: (dpe, dro, dsl) normalised, i.e. expressed along the voxel axes (dim1, dim2, slice).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .fdf import FdfHeader, FdfStack
from .params import (KeyParamSpec, ParamContext, aligned_bvalues, diffusion_on, element_values, evaluate_spec,
                     real_image_elements)
from .study import Scan


def slice_affine(hdr: FdfHeader, slice_step_cm: float) -> np.ndarray:
    """4x4 affine (mm) for a rank-2 FDF frame; voxel order (dim1, dim2, slice)."""
    o = hdr.orientation
    span = hdr.span
    m = hdr.matrix
    d = [span[0] / m[0], span[1] / m[1]]
    loc = hdr.location
    corner = np.array([loc[0] - span[0] / 2 + d[0] / 2, loc[1] - span[1] / 2 + d[1] / 2, loc[2]])
    aff = np.eye(4)
    aff[:3, 0] = o[0] * d[0] * 10
    aff[:3, 1] = o[1] * d[1] * 10
    aff[:3, 2] = o[2] * slice_step_cm * 10
    aff[:3, 3] = (o.T @ corner) * 10
    return aff


def _volume_groups(stack: FdfStack) -> list[list[int]]:
    """Group image indices that share one geometry (3-plane scouts differ per image)."""
    groups: dict[tuple, list[int]] = {}
    for i in range(stack.n_image):
        h = stack.header(0, i, 0)
        key = tuple(np.round(h.orientation, 4).ravel()) if h is not None else ()
        groups.setdefault(key, []).append(i)
    return list(groups.values())


def export_scan(scan: Scan, stack: FdfStack, out_dir, specs: list[KeyParamSpec] | None = None) -> list[Path]:
    import nibabel as nib

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pp = scan.procpar
    written: list[Path] = []
    groups = _volume_groups(stack)
    multi = len(groups) > 1

    for gi, imgs in enumerate(groups):
        stem = scan.name if not multi else f"{scan.name}_plane{gi + 1}"
        for e in range(stack.n_echo):
            name = stem if stack.n_echo == 1 else f"{stem}_echo{e + 1}"
            # stack frames are [rows=dim2, cols=dim1] -> NIfTI [dim1, dim2, slice, image]
            vol = stack.data[e][imgs]                       # [img, slice, dim2, dim1]
            vol = np.transpose(vol, (3, 2, 1, 0))           # [dim1, dim2, slice, img]
            vol = np.nan_to_num(vol, nan=0.0).astype(np.float32)
            if vol.shape[3] == 1:
                vol = vol[..., 0]
            h0 = stack.header(e, imgs[0], 0)
            nsl = stack.n_slice
            if nsl > 1:
                h_last = stack.header(e, imgs[0], nsl - 1)
                step = (h_last.location[2] - h0.location[2]) / (nsl - 1)
            else:
                step = float(h0.roi[2]) if len(h0.roi) > 2 and h0.roi[2] else 0.1
            aff = slice_affine(h0, step)
            img = nib.Nifti1Image(vol, aff)
            img.header.set_xyzt_units("mm", "sec")
            img.header.set_qform(aff, code=1)
            img.header.set_sform(aff, code=1)
            path = out_dir / f"{name}.nii.gz"
            nib.save(img, path)
            written.append(path)

        if pp is not None and not multi:
            written += _write_bval_bvec(pp, out_dir / stem, stack.n_image)

    if pp is not None:
        side = {"scan": scan.name, "source": str(scan.path),
                "voxel_axes": "dim1 = phase encode, dim2 = readout, slice, image",
                "affine_frame": "Varian magnet frame (mm), no subject-position conversion",
                "bvec_frame": "voxel axes (dpe, dro, dsl), normalised"}
        if specs:
            ctx = ParamContext(scan, pp, stack.first_header, None)
            side["key_parameters"] = {s.label: {"value": evaluate_spec(s, ctx).value, "unit": s.unit}
                                      for s in specs if s.enabled}
        side["procpar"] = {k: (list(p.values) if len(p.values) != 1 else p.values[0]) for k, p in pp.items()}
        path = out_dir / f"{scan.name}.json"
        path.write_text(json.dumps(side, indent=1, default=str), encoding="utf-8")
        written.append(path)
    return written


def _write_bval_bvec(pp, stem: Path, n_images: int) -> list[Path]:
    b, mode = aligned_bvalues(pp)
    if b is None or not diffusion_on(pp):
        return []
    real = real_image_elements(pp)
    if len(real) != n_images:
        return []
    bvals = np.nan_to_num(b[real])
    vecs = []
    for name in ("dpe", "dro", "dsl"):
        v = element_values(pp, name)
        vecs.append(np.zeros(len(b)) if v is None else v.astype(float))
    g = np.stack(vecs, 0)[:, real]
    norm = np.linalg.norm(g, axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        g = np.where(norm > 1e-6, g / norm, 0.0)
    g[:, bvals <= 0] = 0.0
    p_bval, p_bvec = Path(f"{stem}.bval"), Path(f"{stem}.bvec")
    p_bval.write_text(" ".join(f"{x:.6g}" for x in bvals) + "\n")
    p_bvec.write_text("\n".join(" ".join(f"{x:.6f}" for x in row) for row in g) + "\n")
    return [p_bval, p_bvec]
