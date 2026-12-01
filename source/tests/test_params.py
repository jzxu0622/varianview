import numpy as np
import pytest

from varianview.fdf import load_fdf_dir
from varianview.params import (ParamContext, aligned_bvalues, build_array_table, key_parameters,
                                   load_key_params, ogse_frequency, parse_shapex, real_image_elements)


def _b_by_image(pp):
    b, _ = aligned_bvalues(pp)
    return b[real_image_elements(pp)]


def test_bvalues_per_real_image(b16):
    pp = b16.scan("epip_ogse_mouse_07").procpar
    b = _b_by_image(pp)
    assert len(b) == 15 and b[0] == 0 and b[-1] == pytest.approx(1800.005, abs=1e-2)
    assert aligned_bvalues(pp)[1] == "per real image"


def test_bvalues_per_element(b16):
    pp = b16.scan("epip_ogse_mouse_19").procpar
    assert aligned_bvalues(pp)[1] == "per element"
    assert _b_by_image(pp)[:2] == pytest.approx([0, 375], abs=0.1)


def test_interleaved_references(nhp):
    pp = nhp.scan("epip_ogse_04").procpar
    real = real_image_elements(pp)
    assert len(real) == 69 and real[0] == 3
    assert _b_by_image(pp)[:2] == pytest.approx([0, 199.864], abs=1e-2)


def test_ogse(b16):
    assert ogse_frequency(b16.scan("epip_ogse_mouse_05").procpar) == pytest.approx(50)
    assert ogse_frequency(b16.scan("epip_ogse_mouse_21").procpar) == pytest.approx(150)
    assert parse_shapex("diff1")["kind"] == "PGSE"
    assert parse_shapex("tcos_delta40_n2") == {"kind": "OGSE", "waveform": "trapezoid-cosine", "n": 2, "delta_ms": 40}


def test_key_parameters(b16):
    scan = b16.scan("epip_ogse_mouse_07")
    st = load_fdf_dir(scan.img_dir)
    rows = {r.label: r for r in key_parameters(load_key_params(), ParamContext(scan, scan.procpar, st.first_header, 15))}
    assert rows["TR"].value == "800" and rows["TR"].unit == "ms"
    assert rows["TE"].value == "103"
    assert rows["OGSE frequency"].value == "25"
    assert rows["b (current image)"].value == "1800.01"
    assert rows["Matrix"].value.startswith("64 × 32")
    assert rows["Voxel"].value == "0.5 × 0.625 × 2"
    # diffusion-only values are blank when diff = 'n'
    s1 = b16.scan("epip_ogse_mouse_01")
    rows1 = {r.label: r for r in key_parameters(load_key_params(), ParamContext(s1, s1.procpar))}
    assert rows1["OGSE frequency"].value == ""


def test_array_table(b16):
    pp = b16.scan("epip_ogse_mouse_07").procpar
    at = build_array_table(pp, 15)
    assert len(at.rows) == 16 and at.is_real[0] is False and at.fdf_to_elem[0] == 1
    assert at.columns[:4] == ["element", "fdf image", "b", "image"]
    assert not at.warnings
    at = build_array_table(b16.scan("prescan_power").procpar)
    assert at.columns == ["element", "fdf image", "tpwr1f", "tpwr2f"] and len(at.rows) == 22
