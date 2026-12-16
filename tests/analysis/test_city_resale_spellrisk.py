from datetime import date
from itertools import product

import pytest

from scripts.analysis import city_resale_spellrisk as model

SEQ = [997, 1003, 1002, 1001, 999, 1000] * 6


def test_training_excludes_current_price_and_needs_both_sides():
    assert not model.fit(SEQ)
    assert not model.fit([999] * 36 + [1001])
    a, b = [model.fit(SEQ + [v]) for v in (999, 1010)]
    assert a[0] != b[0] and a[1:] == b[1:]
    assert a[2:] == (1996, 2004)
    assert model.fit(SEQ + [999] * 5)[0] == (-1, 3)
    assert model.fit(SEQ + [999] * 5 + [1000])[0] == (0, 1)


@pytest.mark.parametrize("gap", [0, 1, 2])
def test_branch_probabilities_match_exhaustive_paths(gap):
    sample = model.fit(SEQ + [1001, 1002])
    state, kernels, neg, pos = sample
    down = up = 0
    for path in product((-1, 0, 1), repeat=gap + 6):
        mass = 1
        s, n = state
        value = 1
        for j, v in enumerate(path):
            mass *= kernels[3 * (s + 1) + n - 1][0][v + 1]
            n = min(3, n + 1) if v == s else 1
            s = v
            if j >= gap:
                value *= (neg, 2000, pos)[v + 1]
        down += mass * (value < 2000**6)
        up += mass * (value > 2000**6)
    assert model.propagate([sample], gap)[0] == pytest.approx((down, up))


def test_clock():
    info = {
        "reference_month": "2013-02",
        "issued_on": "2013-03-18",
        "origin": "2013-03-12",
    }
    row = {"public_by_day": "2013-03-18", "ticks": {"k": [1001]}}
    cal = {date(2013, m, 1): row for m in (1, 2)}
    with pytest.raises(ValueError, match="premature"):
        model.sample(cal, info, ["k"])
    cal[date(2013, 1, 1)] = dict(row, public_by_day="2013-02-18")
    assert model.sample(cal, info, ["k"]) == (1, {})


def test_direction_and_threshold():
    record = ((-1, 2), (0.2, 2 / 3), (0.1, 0.9), (0.1, 0.8))
    f = {"B": -2, "N": -2, "D": -2}
    p, q = model.decide(f, -1, record)
    assert p["B"] == p["R"] == -2 and p["C"] == p["P"] == 1
    assert q["age"] == 2 and q["B"] == 2 / 3
    assert model.decide(dict(f, B=0), 0, record)[1] is None


def test_timing_uses_nonoverlap_and_city_weight():
    def row(i, y, b):
        return i, {"observed_sign": y, "risk": {"B": b}}

    s = {
        "a": [row(0, 1, 1), row(5, -1, 1), row(6, -1, 0), row(7, -1, 0)],
        "b": [row(1, -1, 1), row(8, 1, 1)],
    }
    assert model.timing(s, "B") == {
        "pairs": 3,
        "cities": {"a": 1, "b": 0.5},
        "mean": 0.75,
    }
