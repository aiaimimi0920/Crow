"""Rate transfer tests: identical pools, no overlap, weight months not duplicated pairs."""

import pytest

from scripts.analysis.city_resale_synthshock import flags, matched


def test_simple_turn_and_majority():
    old = {"T": 1, "L": -1}
    now = {"T": -1, "L": -1}
    assert flags([True, False, True], old, now) == "PB"
    assert flags([False, False, True], old, now) == ""
    assert flags([True], old, old) == "BD"
    with pytest.raises(ValueError):
        flags([True, False], old, now)


def row(t, k, v, n, old=1):
    return {
        "origin": t + "-12",
        "city": k,
        "votes": v,
        "net": n,
        "overlap": False,
        "pair": [{"T": old}, {"T": -1}],
    }


def test_month_weights():
    full = [
        row("2020-01", "a", ["0"], 1),
        row("2020-01", "b", ["1"], -1),
        row("2021-01", "a", ["0"], 1),
    ]
    simple = [row("2020-01", "x", ["0", "1"], 1), row("2021-01", "x", ["0"], -1, -1)]
    q = matched(full, simple, False)
    assert q["average"] == [0.5, 0] and q["drop_six"] == -2
    assert matched(full, simple, True)["average"] == [0, 1]


def test_disjoint_and_previously_changed():
    full = [row("2022-01", "a", ["0"], 1)]
    other = [row("2022-01", "x", ["1"], -1)]
    assert matched(full, other, False)["average"] == []
    other[0].update(votes=["0"], overlap=True)
    assert matched(full, other, False)["drop_six"] is None
