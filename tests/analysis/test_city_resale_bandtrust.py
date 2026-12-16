from collections import Counter

import pytest

from scripts.analysis.city_resale_bandtrust import feature, match, predict, update


def test_strict_majority_excludes_target_and_adjacent_ties():
    p = feature(1, [(1, 0)] + [(1, 1)] * 3, Counter({1: 2, -1: 1}), 3)
    assert p == (
        2,
        {"B": True, "C": True, "D": False, "G": True, "M": False, "H": False},
        False,
    )
    assert feature(0, [(1, 2)] * 4, Counter(), 3) is None
    assert feature(-1, [(1, 1)] * 4, Counter(), 3)[-1]


def test_prediction_shrinks_toward_magnitude_and_uses_equal_months():
    p = feature(1, [(1, 1)] * 4, Counter({1: 2}), 2)
    h = {(2, "C"): (35, 17)}
    assert predict(p, h) is None
    ids = {"甲": "test", "乙": "train", "丙": "train"}
    update(h, {k: {"feature": p, "hit": int(k == "丙")} for k in ids}, ids, {"train"})
    assert h[2, "B"] == (1, 0.5)
    result = predict(p, h)
    assert result["C"] == 18.5 / 38
    assert result["B"] == pytest.approx((0.5 + 12 * result["C"]) / 13)


def test_same_month_matching_excludes_opposing_and_unavailable():
    def cell(yes, y, band=0, oppose=False):
        return {
            "side": 1,
            "hit": y,
            "feature": (band, {"B": yes, "D": False, "G": True}, oppose),
            "error": 1 - y,
        }

    a = {
        "a": cell(True, 1),
        "b": cell(False, 0),
        "c": cell(False, 1, oppose=True),
        "d": cell(True, 1),
    }
    b = {"e": cell(True, 0), "f": cell(False, 1), "g": cell(False, 0, 1)}
    rows = [
        {"origin": "2018-02-12", "cities": a},
        {"origin": "2019-03-12", "cities": b},
    ]
    scores = match(rows, "size")
    assert scores["monthly_hit_pp"] == 0 and scores["hit_pp"] == pytest.approx(100 / 3)
    assert scores["omit_best_year_pp"] == -100
    assert match(rows, "D")["monthly_hit_pp"] is None
    assert match(rows, "plain")["monthly_hit_pp"] == 25
