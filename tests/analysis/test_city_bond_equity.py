from datetime import date, timedelta

import pytest

from scripts.analysis.city_bond_curve import snapshot
from scripts.analysis.run_city_bond_equity import combine, fuse


def test_withdrawn_support_is_not_the_same_as_a_level():
    up = {"realty": 1, "broad": 1}
    split = {"realty": 1, "broad": -1}
    assert combine({"previous": None, "current": up}, 1, 1, 1) is None
    assert combine({"previous": split, "current": up}, 1, 1, 1)["M"] == 0
    assert combine({"previous": up, "current": up}, 1, 1, 1)["B"] == 0
    x = combine({"previous": up, "current": split}, 1, 0, -1)
    assert x["B"] == x["A"] == x["W"] == x["M"] == 1
    assert x["delay"] == x["daily"] == 0


def test_delayed_spread_requires_five_more_prior_quotes():
    days = [str(date(2021, 1, 1) + timedelta(days=i)) for i in range(90)]
    rates = {d: [300] * 9 for d in days}
    for d in days[63:]:
        rates[d][2] = 310
    equity = {
        "previous": {"stop": days[66], "realty": -1, "broad": -1},
        "previous_issue": days[67],
        "current": {"stop": days[80], "realty": 0, "broad": -1},
    }

    def apply(i):
        return fuse(snapshot(rates, days, days[i]), equity, rates, days, days[i])

    assert apply(88)["votes"]["delay"] == 0
    assert apply(89)["votes"]["delay"] == -1
    equity["current"]["stop"] = days[89]
    with pytest.raises(ValueError, match="contemporaneous"):
        apply(89)
