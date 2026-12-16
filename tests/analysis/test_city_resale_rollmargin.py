from datetime import date

import pytest

from scripts.analysis.city_resale_rollmargin import pressure, replay, supports


def test_adverse_quartile_counts_each_month_once():
    tail = [1010, 998, 998]
    assert pressure([1005] * 2 + [1000] * 7 + tail, 1)["B"]
    z = pressure([1005] * 3 + [1000] * 6 + tail, 1)
    assert z["P"] and z["R"] and z["H"] and z["L"] and not z["B"]
    assert pressure([1000] * 9 + [990, 1002, 1002], -1)["B"]
    with pytest.raises(ValueError, match="twelve"):
        pressure(tail, 1)


def test_rounding_and_flat_are_not_robust_crossings():
    assert not supports([1000], 1, False)
    assert not supports([999, 1001], -1, True)
    z = pressure([1000] * 9 + [1010, 999, 1001], 1)
    assert z["P"] and not any(z[k] for k in "RBHL")


def test_unpublished_price_is_not_a_scenario():
    cal = {
        date(2020, i, 1): {"ticks": {"A": [1000]}, "public_by_day": "2020-12-01"}
        for i in range(1, 13)
    }
    cal[date(2020, 12, 1)]["public_by_day"] = "2021-01-18"

    def w(month, ref):
        return {
            "origin": f"2021-0{month}-12",
            "issued_on": f"2021-0{month}-12",
            "reference_month": ref,
            "cities": {"A": {"forecast_pct": {"N": 1, "J": 1, "U": 1}}},
        }

    rows = [w(1, "2020-11"), w(2, "2020-12")]
    r = replay(rows, cal)
    assert not r[0]["cities"]["A"]["eligible"] and r[1]["cities"]["A"]["eligible"]
    cal[date(2020, 12, 1)]["public_by_day"] = "2021-02-13"
    with pytest.raises(ValueError, match="unpublished"):
        replay(rows, cal)
