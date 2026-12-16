from datetime import date

import pytest

from scripts.analysis.city_resale_pacegap import decide, history


def test_progress_beyond_both_versions_not_same_as_rising():
    tests = decide(1, [999, 999, 999], [(-2, -3)] * 3)
    assert tests["B"] and not tests["P"] and tests["R"]
    tests = decide(-1, [1001] * 3, [(3, 2)] * 3)
    assert tests["B"] and not tests["P"]
    tests = decide(1, [1001] * 3, [(2, 0)] * 3)
    assert not tests["B"] and tests["C"] and not tests["H"] and tests["P"]


def test_nominal_increase_may_not_clear_rounding():
    tests = decide(1, [1000, 1000, 1001], [(0, 0)] * 3)
    assert tests["A"] and tests["Y"] and not tests["B"]
    assert not decide(-1, [1000] * 3, [(0, 0)] * 3)["A"]
    with pytest.raises(ValueError, match="incomplete"):
        decide(-1, [999] * 2, [(1, 1)] * 3)


def test_one_prediction_per_realized_month_and_no_same_day():
    seq = {"initial": {}, "revision": {}}
    keys = [f"2025-0{j}-12" for j in (2, 3, 4)]
    for j, key in enumerate(keys, 1):
        seq["initial"][key] = {"issued_on": key}
        seq["revision"][key] = {
            "issued_on": key[:8] + "17",
            "reference_month": f"2025-0{j}",
        }
    m = date(2025, 5, 1)
    assert history(seq, "2025-06-17", m, keys[0]) == keys
    assert history(seq, "2025-06-17", m, keys[1]) == []
    with pytest.raises(ValueError, match="order"):
        history(seq, "2025-04-17", m, keys[0])
