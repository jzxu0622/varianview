import nibabel as nib
import numpy as np
import pytest

from varianview.fdf import load_fdf_dir
from varianview.nifti_export import export_scan
from varianview.params import load_key_params


def test_export_dwi(b16, tmp_path):
    scan = b16.scan("epip_ogse_mouse_07")
    files = export_scan(scan, load_fdf_dir(scan.img_dir), tmp_path, load_key_params())
    names = {f.name for f in files}
    assert {"epip_ogse_mouse_07.nii.gz", "epip_ogse_mouse_07.bval", "epip_ogse_mouse_07.bvec",
            "epip_ogse_mouse_07.json"} <= names
    img = nib.load(tmp_path / "epip_ogse_mouse_07.nii.gz")
    assert img.shape == (32, 64, 5, 15)
    assert img.header.get_zooms()[:3] == pytest.approx((0.625, 0.5, 2.0))
    assert len((tmp_path / "epip_ogse_mouse_07.bval").read_text().split()) == 15
    bvec = np.loadtxt(tmp_path / "epip_ogse_mouse_07.bvec")
    assert bvec.shape == (3, 15) and np.allclose(bvec[:, 0], 0)


def test_export_three_plane_scout(b16, tmp_path):
    scan = b16.scan("scout_01")
    files = export_scan(scan, load_fdf_dir(scan.img_dir), tmp_path)
    assert sum(f.name.endswith(".nii.gz") for f in files) == 3
