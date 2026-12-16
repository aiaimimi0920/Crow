from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.run_city_magnitude_anchor import anchor, decide
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("s", [-1, 1])
def test_sign_projection_and_unsigned_control(s):
    c = {"forecast_pct": dict.fromkeys("UQTDZ", 2 * s)}
    same = decide(c, 4 * s)["forecast_pct"]
    assert same["B"] == same["N"] == same["L"] == same["X"] == 3 * s
    assert same["K"] == 4 * s and same["M"] == 2 * s
    opp = decide(c, -4 * s)["forecast_pct"]
    assert opp["B"] == opp["M"] == s and opp["L"] == -s
    assert opp["K"] == opp["N"] == 2 * s and opp["X"] == 3 * s
    assert decide(c, -2 * s)["forecast_pct"]["L"] == 2 * s
    assert decide(c, None)["forecast_pct"]["B"] == 2 * s
    assert (
        decide({"forecast_pct": dict.fromkeys("UQTDZ", 0)}, s)["forecast_pct"]["B"] == 0
    )


def test_anchor_median_and_date():
    first = date(2023, 1, 1)
    ref = {
        add_months(first, i): (
            add_months(first, i + 1).replace(day=16),
            dict.fromkeys(BASKET, 100.0),
        )
        for i in range(6)
    }
    m = max(ref)
    ref[m][1].update({k: 100 + j / 10 for j, k in enumerate(BASKET)})
    assert anchor(ref, m, date(2023, 7, 16)) == 0.75
    assert anchor(ref, first, date(2023, 2, 16)) is None
    with pytest.raises(ValueError, match="unavailable"):
        anchor(ref, m, date(2023, 7, 12))
