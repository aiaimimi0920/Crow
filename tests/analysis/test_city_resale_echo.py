from datetime import date

import pytest

from scripts.analysis.city_resale_echo import decide, excursion, reversal, seasonal
from src.analysis.six_month.contracts import add_months


def test_peak_not_trend():
    assert excursion([999] * 3 + [1002] + [1001] * 3) == (6, 12, 18)
    assert excursion([999] * 3 + [1002] + [1003] * 3)[0] == 0
    assert excursion([1000] * 3 + [998] + [1001] * 3)[0] == -12


def test_compound_direction_and_zero():
    assert reversal([999, 1001, 1000, 1001], 1)
    assert not reversal([1000] * 3 + [1001], 1)
    assert not reversal([999] * 3 + [1000], 1)
    assert not reversal([999] * 3 + [1001], 0)


def test_season_cutoff_and_negative_side():
    assert decide(-2, 999, (-6, -5, -4), None, None)["B"] == 1
    assert decide(-2, 999, (-6, -5, -4), None, None)["H"] == -2
    assert decide(1, 1001, None, None, None)["D"] == -0.5
    assert decide(1, 1001, None, None, None)["B"] == 1


def test_years_are_centered_and_never_see_current_cycle():
    m = date(2020, 5, 1)
    b = {
        add_months(m, -j): {
            "ticks": {"k": [1001 if j in (12, 24) else 1000]},
            "public_by_day": "2020-05-01",
        }
        for j in range(9, 40)
    }
    assert seasonal(b, ["k"], m, "2020-05-01") == (6, 6, 6)
    assert seasonal(b, ["k"], add_months(m, -1), "2020-05-01") is None
    b[max(b)]["public_by_day"] = "2020-05-02"
    with pytest.raises(ValueError, match="unpublished"):
        seasonal(b, ["k"], m, "2020-05-01")
