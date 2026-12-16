from datetime import date

import pytest

from scripts.analysis.city_resale_fernslope import adjust, estimate, slope


def test_equal_months_signed_scale_and_missing_support():
    long = [(0.25, [0.5, -0.5])] * 30
    short = [(-0.25, [0.0, 0.0])]
    assert slope([long] * 11) is None
    assert slope([long, short] * 6) == [1.0, -1.0]
    assert slope([[(0.0, [0.5, -0.5])]] * 12) == [0.0, 0.0]


def test_midpoint_and_clipping_do_not_change_matched_comparator():
    p = [[0.75, 0.2, 0.8], [0.5, 0.9, 0.6]]
    assert estimate(p, 0.5, [-5.0, 5.0]) == (
        [[0.75, 0.8, 0.75], [0.5, 0.6, 0.5]],
        "PBC",
    )
    assert estimate(p, 1.0, [-5.0, 5.0]) == ([[0.75, 0.8, 0.0], [0.5, 0.6, 1.0]], "BD")


def test_same_day_settlement_cannot_train_slope():
    t = "2020-01-12"
    rows = [{"month": "2020-08", "issued": "2020-09-15"}]
    cal = {date(2020, i, 1): (date(2020, 9, 15), {}) for i in range(2, 8)}
    with pytest.raises(ValueError, match="unsettled donor score"):
        adjust(rows, [(t, "a", [0.5, 0.5], 0.2)], [(t, t, {})], cal)
