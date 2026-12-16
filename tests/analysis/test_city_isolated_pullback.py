from datetime import date

import pytest

from scripts.analysis.run_city_isolated_pullback import BASKET, decide, regime
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("s", [-1, 1])
def test_one_sided_weakness_and_exact_symmetry(s):
    f = dict.fromkeys("UQTDZB", -2 * s)

    def check(v, other):
        p = decide(f, "a", s, v, {"main": {"a": -s, "b": s, "c": other}})[
            "forecast_pct"
        ]
        return [s * p[k] for k in "BMNX"]

    assert check(10**36 + s, s) == [1, 1, 1 if s < 0 else -2, -2]
    assert check(10**36, 0) == [-2, 1 if s > 0 else -2, -2, -2]
    assert check(10**36 + s, -s) == [-2] * 4
    f["D"] = s
    assert check(10**36 + s, 0) == [-2] * 4


def test_flat_is_neither_rise_nor_fall():
    at = date(2016, 3, 12)
    m = date(2016, 1, 1)
    cal = {
        add_months(m, j): (
            at,
            {k: 100.1 if i < 8 else 100.0 for i, k in enumerate(BASKET)},
        )
        for j in range(-22, 1)
    }
    assert regime(cal, m, at) == 0
    for _, v in cal.values():
        v[BASKET[-1]] = 100.1
    assert regime(cal, m, at) == 1
    with pytest.raises(ValueError, match="unavailable"):
        regime(cal, m, at.replace(day=11))
