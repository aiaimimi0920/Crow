from fractions import Fraction
from itertools import combinations, product

import pytest

from scripts.analysis.city_resale_earlybloc import (
    actions,
    chance,
    diff_rows,
    random_panel,
)


def test_paired_election_by_enumeration():
    for sizes in product(range(3), repeat=4):
        labels = [
            v
            for count, v in zip(sizes, [(1, 1), (1, 0), (0, 1), (0, 0)], strict=True)
            for _ in range(count)
        ]
        for n in range(1, len(labels) + 1):
            xs = list(combinations(labels, n))
            good = sum(
                all(sum(col) > n / 2 for col in zip(*x, strict=True)) for x in xs
            )
            assert chance(*sizes, n) == Fraction(good, len(xs))


def test_opposing_margins_not_independent():
    assert chance(0, 4, 4, 0, 3) == 0 and chance(4, 0, 0, 4, 3) == Fraction(1, 2)
    with pytest.raises(ValueError):
        chance(1, 2, 3, 4, 11)


def test_dont_reverse_original_upgrade_unless_already_triggered():
    a = {"J": False, "r": False, "f": False, "t": True, "D": True}
    f = actions(1, -2, True, a)
    assert f["P"] == f["K"] == 1 and f["A"] == -0.5
    assert set(actions(1, -2, True, {**a, "J": True}).values()) == {-0.5}


def test_one_warning_and_exclusion():
    a = {"J": False, "r": False, "f": False, "t": True, "D": False}
    f = actions(2, 2, True, a)
    assert f["P"] == f["K"] == f["F"] == f["R"] == -1
    assert f["T"] == f["D"] == f["B"] == 2


def test_no_local_eligibility():
    assert set(
        actions(1, 2, False, dict.fromkeys("JrftD", True) | {"J": False}).values()
    ) == {1}


def test_random_uses_full_denominator():
    c = {
        "observed_sign": -1,
        "observed_pct": -2,
        "forecast_pct": {"L": 2},
        "forecast_sign": {"L": 1},
        "probability": 0.5,
    }
    q = random_panel([c, {"probability": None}])
    assert q["net"] == 0.5 and q["mae_delta_pp"] == -0.75


def test_extra_pressure_preserves_baseline():
    c: dict = {"forecast_pct": {"L": 1, "J": -0.5}, "forecast_sign": {"L": 1, "J": -1}}
    t = diff_rows([{"cities": {"甲": c}}])
    assert (
        t[0]["cities"]["甲"]["forecast_sign"]["L"] == -1
        and c["forecast_sign"]["L"] == 1
    )
