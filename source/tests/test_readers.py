import os

import numpy as np
import pytest

from varianview.fdf import load_fdf_dir, read_fdf
from varianview.fid import FidFile, read_fid_header
from varianview.procpar import parse_array_spec, parse_procpar_text, read_procpar
from varianview.study import find_studies

from conftest import B16, DATA, NHP


def test_procpar_values():
    pp = read_procpar(B16 / "epip_ogse_mouse_07.fid" / "procpar")
    assert pp.get("tr") == pytest.approx(0.8)
    assert pp.get("te") == pytest.approx(0.103)
    assert pp.get("arraydim") == 16
    assert len(pp["image"]) == 16 and len(pp["bvalue"]) == 15
    assert pp.str("comment") == "65mTm_tsin_n1"
    assert pp.str("shapex") == "tsin_delta40_n1"
    assert pp.str("array") == "(image,dro,dpe,dsl)"
    assert len(pp["dg2"]) == 6                       # multi-line string array
    pre = read_procpar(B16 / "prescan_power.fid" / "procpar")
    assert len(pre["tpwr1f"]) == 22


def test_procpar_multiline_and_escapes():
    text = ('name 2 2 8 0 0 2 1 0 1 64\n3 "a b"\n"c \\"q\\""\n""\n0 \n'
            'x 1 1 10 -10 0 2 1 0 1 64\n2 1.5 -2 \n0 \n')
    pp = parse_procpar_text(text)
    assert pp["name"].values == ("a b", 'c "q"', "")
    assert pp["x"].values == (1.5, -2.0)


def test_studypar():
    sp = read_procpar(B16 / "studypar")
    assert sp["birthday"].values == ("", "", "", "")


def test_array_spec():
    assert parse_array_spec("(image,dro,dpe,dsl)") == [["image", "dro", "dpe", "dsl"]]
    assert parse_array_spec("a,b") == [["a"], ["b"]]
    assert parse_array_spec("") == []


def test_fdf_frame():
    hdr, img = read_fdf(B16 / "epip_ogse_mouse_07.img" / "slice001image002echo001.fdf")
    assert hdr.matrix == [32, 64] and img.shape == (64, 32) and img.dtype == np.float32
    assert hdr.pixel_mm == pytest.approx([0.625, 0.5])
    assert hdr.array_index == 2 and hdr.slice_no == 1


@pytest.mark.parametrize("path,shape", [
    (B16 / "epip_ogse_mouse_07.img", (1, 15, 5, 64, 32)),
    (B16 / "scout_01.img", (1, 3, 7, 128, 128)),
    (NHP / "data" / "epip_ogse_04.img", (1, 69, 16, 64, 64)),
])
def test_fdf_stack(path, shape):
    st = load_fdf_dir(path)
    assert st.data.shape == shape
    assert st.present.all() and not st.warnings


def test_fid_sizes():
    fids = list(DATA.rglob("fid"))
    assert len(fids) >= 100
    for f in fids:
        if f.parent.suffix == ".fid":
            assert os.path.getsize(f) == read_fid_header(f).expected_size, f


def test_fid_blocks():
    ff = FidFile(B16 / "epip_ogse_mouse_07.fid" / "fid")
    assert ff.n_blocks_present == 16 and ff.block(0).shape == (5, 4352)
    assert FidFile(B16 / "prescan_power.fid" / "fid").block(0).shape == (1, 260)


def test_study_discovery(b16):
    counts = {st.name: (sum(s.fid_dir is not None for s in st.scans), sum(s.img_dir is not None for s in st.scans))
              for st in find_studies(DATA)}
    assert counts["B16_m01_invivo_20240503_01"] == (29, 28)
    assert counts["MC38_m03_exvivo_20240710_01"] == (28, 27)
    assert counts["NHP_monkey_s_20200827_01"] == (13, 12)
    assert counts["NHP_protocol_design_s_20210319_01"] == (32, 31)
    assert b16.scans[0].name == "scout_01"           # acquisition order
    assert b16.scan("epip_ogse_mouse_07").summary.title == "epip_ogse_mouse 65mTm_tsin_n1"


def test_open_scan_folder_finds_its_study():
    st = find_studies(B16 / "epip_ogse_mouse_07.fid")
    assert len(st) == 1 and st[0].root == B16.resolve()
    st = find_studies(NHP / "data" / "epip_ogse_04.img")      # scans inside <study>/data/
    assert len(st) == 1 and st[0].root == NHP.resolve() and st[0].scan("epip_ogse_04") is not None


def test_open_scan_folder_by_relative_path(monkeypatch):
    monkeypatch.chdir(NHP / "data")
    st = find_studies("epip_ogse_04.img")
    assert len(st) == 1 and st[0].root == NHP.resolve()
