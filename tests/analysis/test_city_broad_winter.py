from datetime import date

import pytest

from scripts.analysis.run_city_broad_winter import BASKET, FULL, annual, broad, decide
from src.analysis.six_month.contracts import add_months


def test_strict_majority_across_all_endpoints():
    masks = [511] * 12
    assert broad(masks) and not broad(masks[:-1])
    masks[0] = 255
    assert not broad(masks) and broad(masks, span=6)
    assert broad(masks, FULL ^ 256) and not broad(masks, FULL ^ 1)
    f = dict.fromkeys("UQTDZB", 2)
    p = decide(f, masks)["forecast_pct"]
    assert [p[k] for k in "BMNX"] == [2, -1, -1, 2]
    f["D"] = 3
    assert decide(f, [FULL] * 12)["forecast_pct"]["B"] == 2
    assert decide(dict.fromkeys(f, -1), [FULL] * 12)["forecast_pct"]["B"] == -1


def test_annual_compounding_strict_window_and_publication():
    start = date(2013, 1, 1)
    history = [add_months(start, j) for j in range(23)]
    at = date(2014, 12, 16)
    cal = {m: (at, dict.fromkeys(BASKET, 100.0)) for m in history}
    cal[history[0]][1][BASKET[0]] = 99.9
    cal[history[-1]][1][BASKET[1]] = 99.9
    cal[history[11]][1][BASKET[2]] = 101
    cal[history[12]][1][BASKET[2]] = 99
    assert annual(cal, history[-2], at) == []
    assert annual(cal, history[-1], at) == [1] + [4] * 10 + [6]
    with pytest.raises(ValueError, match="unpublished"):
        annual(cal, history[-1], at.replace(day=15))
