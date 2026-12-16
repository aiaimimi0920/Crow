from fractions import Fraction

import pytest

from scripts.analysis.city_resale_lagconfirm import (
    odds,
    random_rate,
    rank_summary,
    revise,
    signal,
)


def info(x, k=4, n=10):
    return {
        "local": True,
        "votes": {"P": [2, 4], "A": [x, 4], "B": [1, 4], "C": [k, n]},
    }


def test_reachable_values_and_tail():
    assert odds(10, 4, 4)[3] == Fraction(25, 210)
    assert odds(10, 9, 4) == {4: Fraction(3, 5), 3: Fraction(1)}
    with pytest.raises(ValueError):
        odds(5, 6, 3)
    with pytest.raises(KeyError):
        signal(info(4, 3))


def test_concentration_not_just_majority():
    assert signal(info(4)) == {"P": True, "A": False, "B": False, "C": True, "D": True}
    assert not signal(info(3))["P"]
    assert random_rate(info(4)) == Fraction(1, 210)
    assert not random_rate(info(4, 8))


def test_exact_tenth_and_strict_majority():
    assert odds(5, 3, 3)[3] == Fraction(1, 10)
    r = info(3, 3, 5)
    r["votes"].update(A=[3, 3], B=[2, 4])
    assert signal(r)["P"]
    r = info(2, 2, 51)
    assert not signal(r)["D"] and not signal(r)["P"]
    assert random_rate(r) == 0


def cell(side, own, x):
    return {
        "observed_sign": side,
        "flags": "W",
        "own": own,
        "evidence": info(x),
        "forecast_sign": {"J": 1},
        "forecast_pct": dict.fromkeys("NLJ", 1.0),
    }


def test_both_month_and_quarter_must_oppose():
    c = cell(1, True, 4)
    for ticks in ([1002, 1000, 999], [999, 999, 1000]):
        v = revise(c, ticks)
        assert v["flags"] == "WV" and v["forecast_pct"]["P"] == 1
    assert revise(c, [1000, 1000, 999])["forecast_pct"]["P"] == -0.5


def test_pooled_pairs_and_month_weights_differ():
    a, b, c = cell(-1, True, 4), cell(1, True, 3), cell(-1, True, 2)
    d = cell(1, False, 4)
    r = rank_summary([[a, b, b, d], [b, c]])
    assert r["W"]["pairs"] == 4 and r["mixed"]["pairs"] == 1
    assert r["same"] == r["both"] == r["S"]
    assert r["S"]["twice"] == [4, 3, 3] and r["S"]["monthly"] == ["1/2"] * 3
    assert r["neither"]["monthly"] == []
