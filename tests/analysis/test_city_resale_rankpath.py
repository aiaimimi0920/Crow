from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_rankpath import (
    SIGNALS,
    Rolling,
    audit,
    decide,
    design,
    rank,
)
from src.analysis.six_month.contracts import add_months


def history():
    months = [add_months(date(2011, 6, 1), i) for i in range(32)]
    cal = {
        m: (add_months(m, 1).replace(day=18), {"a": 1000 + i % 3, "b": 1001, "c": 999})
        for i, m in enumerate(months)
    }
    return months, cal


def test_exact_ordering_beyond_float_precision():
    assert rank([10**18 + 1, 10**18, 10**18]).tolist() == [1, -0.5, -0.5]
    with pytest.raises(ValueError, match="cross section"):
        rank([1])


@pytest.mark.parametrize("lag", [1, 2])
def test_training_gap_and_future_poison(lag):
    ms, cal = history()
    f = Rolling(cal, cal, "ab", lag)
    i = 5 + lag + 6 + 12
    assert f.advance(ms[i - 1], cal[ms[i - 1]][0]) is None
    b = f.advance(ms[i], cal[ms[i]][0])
    assert f.n == 12 and b.shape == (9,)
    for m in ms[i:]:
        cal[m][1]["a"] = 950
    np.testing.assert_array_equal(
        Rolling(cal, cal, "ab", lag).advance(ms[i], cal[ms[i]][0]), b
    )


def test_feature_and_label_availability_and_no_target_overlap():
    ms, cal = history()
    f = Rolling(cal, cal, "ab", 2)
    with pytest.raises(ValueError, match="overlaps"):
        f.estimate({}, ms[29], "ac")
    with pytest.raises(ValueError, match="immature"):
        f.advance(ms[14], cal[ms[13]][0])
    with pytest.raises(ValueError, match="future feature"):
        design(cal, cal, ms[5], "ab", ms[5])


def row(y, x, threshold):
    c = {
        "forecast_pct": {"N": 1, "L": 1, "J": 1, "A": -0.5},
        "forecast_sign": {"J": 1, "A": -1},
        "observed_sign": y,
        "observed_pct": y,
    }
    return decide(
        c,
        dict.fromkeys(SIGNALS, x),
        {"median": dict.fromkeys("PBCD", threshold) if threshold is not None else {}},
    )


def test_no_bears_or_exact_tie_is_not_permission():
    assert row(-1, -10, None)["forecast_sign"]["P"] == 1
    assert row(1, 1, 1)["forecast_sign"]["P"] == 1
    assert row(1, 0, 0.5)["forecast_sign"]["P"] == -1


def test_equal_month_not_equal_pair_and_random_expectation():
    a = {"cities": {"a": row(-1, 1, 2), "b": row(1, 3, 2), "c": row(1, 2, 2)}}
    b = {"cities": {"a": row(-1, 1, 1), "b": row(1, 1, 1)}}
    z = audit([a, b])
    assert z["pairs"] == 3 and z["mixed"] == 2
    assert z["order"]["P"] == 0.75
    assert z["expected"] == -1 / 3 and z["best"] == 1
