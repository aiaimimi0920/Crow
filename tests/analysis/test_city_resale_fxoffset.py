from itertools import product

import numpy as np
import pytest

from scripts.analysis.city_resale_fxoffset import bound, bucket, flags, replay


def test_domestic_confirmation_and_controls():
    assert flags(-1, True, True, 1, 1) == "PABCD"
    assert flags(-1, True, True, 1, 0) == "PCD"
    assert flags(1, True, True, 0, -1) == "AD"
    assert flags(1, True, False, -1, -1) == "C"
    assert flags(1, False, True, -1, -1) == ""
    assert flags(0, True, True, 0, 0) == ""


def test_all_bins_and_exact_deletion():
    assert {
        bucket(side, {"s": s, "c": c})
        for side, c, s in product((-1, 1), range(-1, 2), range(-1, 2))
    } == set(range(18))
    blocks = {str(j): np.zeros((3, 18), dtype=int) for j in range(4)}
    for j, x in enumerate(blocks.values()):
        x[j % 3, j] = 1
    b = bound(blocks, ["x", "y", "z"])
    assert b == {"best": 4, "floor": 0, "omitted": ["1", "2"], "city": "x"}


def test_dropping_negative_contribution_allows_reselecting_cells():
    a = np.zeros((2, 18), dtype=int)
    a[0, 0] = 2
    a[1, 0] = -1
    assert bound({"a": a}, ["x", "y"])["best"] == 1


def test_reject_different_report_month(monkeypatch):
    seq = [{"plans": {"month": "2020-01"}, "cities": {}, "issued_on": "2020-02-15"}]
    monkeypatch.setattr(
        "scripts.analysis.city_resale_fxoffset.evidence",
        lambda *_: {"month": "2019-12"},
    )
    with pytest.raises(ValueError, match="mismatched publication"):
        replay(seq * 20, [None, None])
