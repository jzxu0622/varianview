import os
from pathlib import Path

import pytest

def _find_data() -> Path:
    """Example data: $VARIAN_DATA_DIR, else the nearest folder named 'data' above the tests."""
    if os.environ.get("VARIAN_DATA_DIR"):
        return Path(os.environ["VARIAN_DATA_DIR"])
    for parent in Path(__file__).resolve().parents:
        if (parent / "data" / "B16_m01_invivo_20240503_01").is_dir():
            return parent / "data"
    return Path("data")


DATA = _find_data()
B16 = DATA / "B16_m01_invivo_20240503_01"
NHP = DATA / "NHP_monkey_s_20200827_01"


def pytest_collection_modifyitems(config, items):
    if not B16.is_dir():
        skip = pytest.mark.skip(reason=f"example data not found in {DATA} (set VARIAN_DATA_DIR)")
        for item in items:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def b16():
    from varianview.study import Study
    return Study.open(B16)


@pytest.fixture(scope="session")
def nhp():
    from varianview.study import Study
    return Study.open(NHP)
