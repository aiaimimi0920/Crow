from fractions import Fraction

import pytest

from scripts.analysis.city_resale_carrycross import annualized, crossing, overlay
from scripts.analysis.run_city_resale_carrycross import fixed


def test_strict_half_steps():
    for bp in range(390, 511):
        flags, span = crossing(1050, 1040, [1001] * 3, bp, 495)
        assert span == [406, 494]
        assert flags["P"] == (406 <= bp <= 494)
        assert flags["V"] == (400 < bp < 500)
        assert not flags["B"]
        assert flags["D"]


def test_quarter_compounds_and_overrules_annual():
    assert annualized([1002] * 3, 1) == 10000 * (Fraction(2005, 2000) ** 12 - 1)
    flags, span = crossing(1060, 1030, [1005] * 3, 500, None)
    assert flags["Y"] and not flags["P"] and not flags["D"] and not span
    with pytest.raises(ValueError, match="quarter"):
        annualized([1000], 1)


def test_absent_or_ineligible_inputs():
    prices = [[1000, 1060], [1001, 1050], [1001, 1040], [1001, 1030]]
    rate = {"year": None, "bp": 500}
    assert overlay(1, prices, rate)[0]["P"] == -0.5
    assert overlay(1, prices, None)[0]["P"] == 1
    assert overlay(-1, prices, rate)[0]["P"] == -1
    assert overlay(1, prices[:-1] + [[1000, 1030]], rate)[0]["P"] == 1


def test_entire_grid_with_coincident_endpoints():
    cells: dict[int, dict] = {
        i: {
            "span": span,
            "forecast_pct": {"L": 2},
            "observed_pct": y,
            "observed_sign": y,
        }
        for i, (span, y) in enumerate(
            [([0, 2], -1), ([2, 4], 1), ([5, 1200], 1), ([1200, 1300], -1)]
        )
    }
    curve = fixed([{"cities": cells}])
    for i, row in enumerate(curve):
        moves = [c for c in cells.values() if c["span"][0] <= i <= c["span"][1]]
        assert row == [
            len(moves),
            -sum(c["observed_sign"] for c in moves),
            sum(
                abs(-1 - c["observed_pct"]) - abs(2 - c["observed_pct"]) for c in moves
            ),
        ]
