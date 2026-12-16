"""Equal-size rivals and attainable allocation totals."""

import pytest

from scripts.analysis.city_resale_alarmcohort import (
    choose,
    comparison,
    concentration,
    distribution,
)


def test_ties_and_quota():
    pool = {"A": (2, 0), "B": (1, 1), "C": (1, 2)}
    assert choose(pool, {"C"}) == {"A": "CD", "B": "BD", "C": "PD"}
    with pytest.raises(ValueError):
        choose(pool, {"D"})


def test_ties_are_not_losses():
    assert distribution([1, 1, -1, 0], 2) == {2: 1, 0: 2, 1: 2, -1: 1}
    assert distribution([1, -1], 2) == {0: 1}


def test_clock_conditioning():
    rows = [
        {"origin": t + "-12", "actions": a, "net": v, "flat": f, "prior": True, "h": 1}
        for t in ("2018-12", "2019-05", "2019-06")
        for a, v, f in (("P", 1, True), ("B", -1, False))
    ]
    assert comparison(rows, False)["at_least"] == 0.125
    assert comparison(rows, True)["at_least"] == 1
    assert concentration(rows) == {
        "month_mean": 1,
        "drop_one": 2,
        "drop_six": 1,
        "outside": 2,
    }
