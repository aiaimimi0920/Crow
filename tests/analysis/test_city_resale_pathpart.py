from datetime import date

import pytest

from scripts.analysis.city_resale_pathpart import market, partial


def test_price_prefix_never_uses_an_unpublished_month_or_later_calls():
    seq = [None] * 19 + [
        {
            "origin": f"2020-{i:02}-12",
            "issued_on": f"2020-{i:02}-17",
            "cities": {"x": {"forecast_pct": {"A": 1}}},
        }
        for i in range(1, 6)
    ]
    cal = {date(2020, i, 1): (date(2020, i + 1, 17), {"x": 999}) for i in range(2, 7)}
    m = date(2020, 6, 1)
    assert partial(seq, 26, 2, cal, m, date(2020, 7, 17), {"x"}) == {
        j: {"x": (1, -1)} for j in range(1, 6)
    }
    with pytest.raises(ValueError, match="unpublished"):
        partial(seq, 26, 2, cal, m, date(2020, 7, 16), {"x"})
    seq[19]["issued_on"] = "2020-07-17"
    with pytest.raises(ValueError, match="unavailable"):
        partial(seq, 26, 2, cal, m, date(2020, 7, 17), {"x"})


def test_flat_price_or_call_is_not_an_opposite():
    obs = {j: {"x": (1, -1), "y": (0, 0), "z": (-1, 1)} for j in range(1, 6)}
    out = market({"x": (1, 0, None), "y": (-1, 1, None)}, obs, {"x", "y"})
    assert list(out[1][3:]) == [0.5, 0, 0.5]
    assert list(out[-1][3:]) == [0, 0.5, 0.5]
