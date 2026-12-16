from datetime import date

import pytest

from scripts.analysis.city_resale_bandlag import bridge, confirm, flags, parts
from src.analysis.six_month.contracts import add_months

OLD = {"event": {"index": 0}, "forecast_sign": {"J": -1}}
UP = [1001, 1000, 1000]
FOLLOW = [1000, 1001, 1001]


def test_requires_endpoint_even_if_both_followed_early():
    assert not confirm(OLD, [UP, FOLLOW, FOLLOW, [1000, 997, 999]])
    assert not confirm(OLD, [UP, FOLLOW, FOLLOW, [None, 1001, 1001]])
    e = confirm(OLD, [UP, FOLLOW, FOLLOW, FOLLOW])
    assert flags(-1, e) == "PAC"
    assert flags(1, e) == flags(0, e) == ""
    assert confirm({"event": None}, [UP, FOLLOW, FOLLOW, FOLLOW]) is None


def test_late_follow_with_retreat():
    e = confirm(OLD, [UP, [999, 999, 1000], FOLLOW, FOLLOW])
    assert flags(-1, e) == "PBD"


def test_disjoint_target_slices():
    t = date(2020, 12, 1)
    cal = {
        add_months(t, j): (None, {"k": 999 if j <= 3 else 1000 if j <= 6 else 1001})
        for j in range(1, 10)
    }
    assert parts(cal, t, "k", -1) == {"leaving": 1, "shared": 0, "entering": -1}


def test_censored_confirmation_kept_only_in_diagnostic():
    old = {
        "reference_month": "2024-10",
        "origin": "2024-12-12",
        "cities": {"k": {**OLD, "flags": "A", "observed_sign": 1}},
    }
    rows = {add_months(date(2024, 10, 1), a): {"k": FOLLOW} for a in range(1, 4)}
    prior = {"n": 1, "follow": 1, "net_follow": 1}
    counts = bridge([old], [old], ["k"], rows, {}, prior)
    assert counts["censored"] == {"n": 1, "old_net": 1}
    assert not counts["open"]
    with pytest.raises(ValueError, match="different original cohort"):
        bridge([old], [old], ["k"], rows, {}, {**prior, "n": 2})
