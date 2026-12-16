"""A flat sequence, a last-print shock and strict interval endpoints."""

from datetime import date

import pytest

from scripts.analysis.city_resale_fanbrake import alarm, effect, inputs


def test_outlier_no_majority():
    assert alarm([3, 3, 3, 3, 3, -50], 1, 2) is None
    assert alarm([-3] * 6, 0, 2) is None
    assert alarm([0] * 6, -1, 1) is None


def test_signed_symmetry_and_latest():
    for h in (1, -1):
        for lag in (1, 2):
            assert alarm([-h * 4] * 6, h, lag)["actions"] == "PBD"
            assert (
                alarm([h * i for i in [20, 16, 12, 8, 4, 0]], h, lag)["actions"]
                == "PBC"
            )


def test_history_not_available():
    w = {
        "origin": "2024-01-12",
        "reference_month": "2023-11",
        "issued_on": "2024-01-12",
        "cities": {"北京": {}},
    }
    cal = {
        date(2023, m, 1): (date(2023, m + 1, 1), {"北京": 1002}) for m in range(6, 12)
    }
    assert inputs(cal, w, 2) == {"北京": [2] * 6}
    cal[date(2023, 6, 1)] = (date(2024, 2, 1), {"北京": 1000})
    with pytest.raises(ValueError, match="future input"):
        inputs(cal, w, 2)
    del cal[date(2023, 6, 1)]
    assert inputs(cal, w, 2) == {}


def test_all_origins_in_denominator():
    z = effect([[(True, 1, 1, 3), (False, -1, -1, -3)], []], 2, False)
    assert z["n"] == 4 and z["right_sum"] == 1 and z["wrong_sum"] == -1
    assert z["half_delta"] == 0 and z["truth"] == [1, 0, 1]
