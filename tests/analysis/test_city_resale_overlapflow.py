import pytest

from scripts.analysis.city_resale_overlapflow import reconcile, split


def section(events, b, f):
    return {
        "audit": {"events": events},
        "pairs": {"D-N": {"net": 3}, "B-N": {"net": 3 + b}, "F-N": {"net": 3 + f}},
    }


def test_shadow_disagreement():
    row = split(-2, 1, -1, 1)
    assert row["B"] == row["J"] == 1
    assert row["O"] == row["L"] == -2
    assert split(-2, 1, 0, 0)["B"] == -2


def test_matched():
    common = ["2023-02", "成都", 1, 1, -1, 1]
    extra = ["2023-04", "长沙", 1, -1, 1, -1]
    a = section([common], -1, -1)
    b = section([common, extra], -1, 0)
    z = reconcile(a, b)
    assert z["both"]["gain"] == -1
    assert z["market"]["gain"] == z["market"]["caught_up"] == 1
    with pytest.raises(ValueError):
        reconcile(a, section([common, extra], -1, -1))
    with pytest.raises(ValueError):
        reconcile(a, section([common, common], -1, -1))
    with pytest.raises(ValueError):
        reconcile(a, section([[*common[:-1], -1]], 1, 1))
    with pytest.raises(ValueError):
        reconcile(a, section([], 0, 0))
