from fractions import Fraction

import pytest

from scripts.analysis.run_city_resale_termmatch import expected, summarize


def test_random_selection_keeps_monthly_and_stratum_counts():
    cells = {
        k: {"forecast_pct": {"N": n, "U": u}, "observed_sign": y}
        for k, n, u, y in [
            ("a", 1, 1, 1),
            ("b", 1, 1, 0),
            ("c", 1, -1, -1),
            ("d", -1, 1, 1),
        ]
    }
    chosen = {"a", "d"}
    assert expected(cells, chosen, "") == 1
    assert expected(cells, chosen, "N") == Fraction(4, 3)
    assert expected(cells, chosen, "NU") == Fraction(3, 2)


def test_no_event_month_and_invalid_pair():
    windows = [
        {
            "origin": "t",
            "cities": {"a": {"observed_sign": 1, "forecast_pct": {"N": 1, "U": 1}}},
        }
    ]
    ev = {"t": {"state": "paired", "long": (-1, 1), "short": (2, 1)}}
    out = summarize(windows, [], ev)["0/+"]
    assert out["months"] == 1 and out["active"] == out["matched_N"] == 0
    bad = ["t", "a", False, False, {"truth": -1}, 1]
    with pytest.raises(ValueError, match="different"):
        summarize(windows, [bad], ev)
    with pytest.raises(ValueError, match="duplicate"):
        summarize(windows, [bad, bad], ev)
