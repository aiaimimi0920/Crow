"""Test local decline vetoes without selecting on later outcomes."""

from datetime import date

import pytest

from scripts.analysis.city_resale_leaderdrift import (
    comparable,
    decisions,
    falling,
    matched,
)
from src.analysis.six_month.contracts import add_months


def test_upper_bound_and_horizons():
    path = [1010] * 3 + [1000, 1000, 999]
    assert falling(path, 3, 0) and not falling(path)
    assert decisions([path, path]) == "LPRFSQ"
    path[-1] = 998
    assert decisions([path, path]) == "LQ"
    assert decisions([path, [1000] * 6]) == "LPFMQV"
    with pytest.raises(ValueError, match="short"):
        falling(path[:2])


def test_guard_all_twelve_months():
    m = date(2021, 1, 1)
    at = "2021-02-20"
    pair = [
        {
            add_months(m, -i): {"public_by_day": at, "ticks": {"x": [1000, y]}}
            for i in range(12)
        }
        for y in (1030, 1010)
    ]
    assert comparable(pair, m, "x", at)
    assert not comparable(pair, add_months(m, -1), "x", at)
    pair[1][add_months(m, -11)]["public_by_day"] = "2021-02-21"
    with pytest.raises(ValueError, match="unpublished"):
        comparable(pair, m, "x", at)


def test_exclude_unmixed_months_weight_by_declining_count():
    def group(t, down, rest):
        return [
            {
                "origin": t,
                "city": str(i),
                "truth": s,
                "flags": "L" if i < len(down) else "LP",
            }
            for i, s in enumerate(down + rest)
        ]

    rows = group("a", [-1, -1], [1]) + group("b", [0], [-1, 1]) + group("c", [-1], [])
    z = matched(rows)
    assert z["eligible"] == 7 and z["months"] == 2 and z["n"] == [3, 3]
    assert z["down"] == [2, 1] and z["delta_pp"] == 50
    assert matched(rows[-1:])["delta_pp"] is None
