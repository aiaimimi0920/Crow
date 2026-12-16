from datetime import date

import pytest

from scripts.analysis.run_city_annual_rolloff import decide, exposure, signals
from src.analysis.six_month.contracts import add_months


def test_remaining_months_and_compounding():
    v = [1020] * 7 + [1010] + [999] * 4
    assert exposure(v, 2) == 1
    assert exposure(v, 1) == 0
    assert exposure([980] * 7 + [990] + [1001] * 4, 2) == -1
    assert exposure([980] * 8 + [1000] * 4, 2) == 0
    assert exposure([999] + [1000] * 10 + [1001], 2) == -1
    with pytest.raises(ValueError):
        exposure(v, 0)


def test_both_clocks_and_missing_early_history():
    start = date(2013, 1, 1)
    cal = {
        add_months(start, i): (add_months(start, i + 1).replace(day=16), {"k": 100.1})
        for i in range(12)
    }
    m = add_months(start, 11)
    assert signals(cal, add_months(start, 10), date(2014, 1, 12), 2, ["k"]) == {}
    with pytest.raises(ValueError, match="unpublished"):
        signals(cal, m, date(2014, 1, 12), 1, ["k"])
    assert signals(cal, m, date(2014, 1, 16), 1, ["k"]) == {"k": 0}


@pytest.mark.parametrize("s", [-1, 1])
def test_local_and_strict_majority(s):
    f = dict.fromkeys("UQTDZB", s * 2)

    def call(l, n):
        c = decide(f, l, [s] * n + [0] * (16 - n))
        return [s * c["forecast_pct"][j] for j in "BMNX"]

    assert call(s, 9) == [-1, -1, -1, 2]
    assert call(s, 8) == [2, -1, 2, 2]
    assert call(0, 9) == [2, 2, -1, 2]
    assert call(None, 9) == [2] * 4
    f["D"] = s
    assert call(s, 12) == [2] * 4
