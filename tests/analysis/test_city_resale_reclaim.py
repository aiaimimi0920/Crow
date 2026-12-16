from scripts.analysis.city_resale_reclaim import breakout


def test_two_sides_and_plateau():
    tape = [990, 1020, 990, 1020]
    assert all(breakout(tape, 1).values())
    assert not breakout(tape, -1)
    assert all(breakout([1010, 980, 1010, 980], -1).values())
    p = breakout(tape + [1000], 1)
    assert p["B"] and not p["A"] and not p["F"]


def test_no_lower_bound_without_prior_low():
    p = breakout([1020, 990, 1020], 1)
    assert p["D"] and not p["V"] and not p["B"]
    assert not breakout([], 1)


def test_strict_recovery_and_precision():
    assert not breakout([990, 1020, 990, 1010], 1)["D"]
    p = breakout([990, 1011, 990, 1011], 1)
    assert p["B"] and not p["R"]
