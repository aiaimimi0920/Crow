from datetime import date

import pytest

from scripts.analysis.city_resale_splitcycle import ARMS, controls, dated, signal
from src.analysis.six_month.contracts import add_months


def test_opposite_acceleration_and_rounding():
    r = [1005] * 3 + [999] * 3 + [1040, 1038]
    n = [1000] * 3 + [1001] * 3 + [1010, 1012]
    assert set(ARMS).isdisjoint("LBNJKU")
    assert signal(r, n) == "PDYSTFV"
    n[-1] -= 1
    assert signal(r, n) == "DSTF"
    r[-1] = 1000
    with pytest.raises(ValueError):
        signal(r, n)


def test_new_faster_not_necessarily_rising():
    r = [1005] * 3 + [995] * 3 + [1050, 1042]
    n = [1000] * 3 + [999] * 3 + [1010, 1015]
    assert signal(r, n) == "YST"
    assert signal(r[:3] + [1002] * 3 + r[-2:], n[:3] + [1003] * 3 + n[-2:]) == "YSF"


def test_same_month_and_permutation():
    base = {"origin": "x", "baseline": 2, "pct": 1}
    rows = [
        {**base, "flags": "PS", "truth": -1, "pct": -1, "offsets": [0, 2]},
        {**base, "flags": "S", "truth": 1, "offsets": [1]},
        {**base, "flags": "Y", "truth": 1, "offsets": []},
    ]
    v = controls(rows, 3, 6)
    assert v["net"] == [1, -1, 1]
    assert v["blind"] == 0 and v["contested_months"] == 1
    assert v["mae_delta_pp"] == [-0.5, 1 / 6, -0.5]


def test_require_both_sources():
    m = date(2018, 12, 1)
    r = {
        add_months(m, -j): {"public_by_day": "2019-01-15", "ticks": j} for j in range(6)
    }
    w = {"reference_month": "2018-12", "issued_on": "2019-01-15"}
    assert dated((r, r), w)[1] == [5, 4, 3, 2, 1, 0]
    with pytest.raises(ValueError):
        dated((r, {**r, m: {"public_by_day": "2019-01-16"}}), w)
