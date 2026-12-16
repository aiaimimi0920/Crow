from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_pairrisk import Fit, cell, mature, targets


def test_endpoint_changes_order_and_full_half_tick():
    a = [1008] + [1000] * 5 + [990]
    assert targets(a, 1, "initial") == [0, 1, 0, 0.5, 1, 0]
    assert targets(a, 1, "revision") == [0, 0, 1, 0.5, 1, 0]
    assert targets([1001] * 7, -1, "initial") == [1] * 6
    assert targets([999, 1000, 1000, 999, 1000, 1000, 999], 1, "revision") == [
        1,
        1,
        1,
        1,
        1,
        0,
    ]


def test_two_strict_cutoffs():
    early = date(2020, 1, 1)
    assert not mature({}, early, date(2020, 9, 1), "2020-10-12")
    cal = {date(2020, i, 1): {"public_by_day": "2020-10-12"} for i in range(3, 10)}
    with pytest.raises(ValueError):
        mature(cal, early, date(2020, 10, 1), "2020-10-12")
    assert mature(cal, early, date(2020, 10, 1), "2020-10-13")


def test_equal_month_weight_and_unpenalized_intercept():
    f = Fit()
    x = [1] + [0] * 14
    for _ in range(18):
        f.update([(x, [1] * 6)] * 8)
    for _ in range(17):
        f.update([(x, [0] * 6)])
    assert f.model() is None
    f.update([(x, [0] * 6)])
    np.testing.assert_allclose(x @ f.model(), [0.5] * 7)


def test_tied_score_preserves_prediction():
    q = cell(
        {"forecast_pct": {"B": -2, "N": 1, "U": 1}},
        {"reference_month": "2020-09"},
        {"B": 0.5, "A": 0.51},
    )
    assert q["forecast_pct"]["B"] == -2 and q["forecast_pct"]["A"] == 1
