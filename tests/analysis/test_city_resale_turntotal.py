from datetime import date, timedelta
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_turntotal import choose, total, weeks


def test_large_declining_week_outweighs_three_small_rising_weeks():
    facts = [[10, 20, 1, -1]] * 3 + [[120, -20, 1, -1]]
    low, high, center, _, _ = total(facts)
    assert low < center < high < 1 and center == Fraction(150, 175)
    assert sum(q[1] for q in facts) > 0
    with pytest.raises(ValueError, match="invalid weekly"):
        total(facts[:3])


def test_exactly_flat_yoy_is_not_a_robust_direction():
    low, high, mid, _, _ = total([[3, 0, 10, 9]] * 4)
    assert low < mid < high and mid == 1


def test_independent_weeks_can_cross_year_but_not_vendor_or_release_clock():
    day = date(2025, 1, 12)
    rs = {
        i: {
            "end": day - timedelta(days=9 + 7 * i),
            "ready": day - timedelta(days=5 + 7 * i),
            "vendor": "wind",
            "code": str(i),
            "listed": day,
        }
        for i in range(4)
    }
    assert len(weeks(rs, 0, day)) == 4
    rs[3]["vendor"] = "ifind"
    assert not weeks(rs, 0, day)
    rs[3]["vendor"] = "wind"
    rs[3]["ready"] = day
    assert not weeks(rs, 0, day)


def test_center_and_week_mean_do_not_override_robust_rule():
    f = dict.fromkeys("DNBH", -1)
    by = {"成都": (0.99, 1.1, 1.04, 9, -2)}
    p, _ = choose(f, [999] * 6 + [995] * 6, "成都", by, {"成都": 3})
    assert p["B"] == p["H"] == -1
    assert p["C"] == p["Y"] == 0.5
