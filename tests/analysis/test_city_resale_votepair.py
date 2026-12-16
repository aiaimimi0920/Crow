"""Convergence is distinct from a simultaneous swap or two undecided votes."""

from scripts.analysis.city_resale_votepair import decide, held, parts


def test_reversal_and_tie():
    assert held([-1, 1], [-1, 0], False) == (-1, 0)
    assert held([-1, 1], [-1, 0], True) == (0, 0)
    assert held([1, -1], [1, 1], True) == (1, 0)
    assert held([1, -1], [-1, -1], True) == (0, -1)
    assert held([1, -1], [-1, 1], False) == (0, 0)
    assert held([0, -1], [-1, -1], False) == (0, 0)


def test_same_scope_and_abstention():
    assert decide(1, 1, 0, -1, 0) == "PB"
    assert decide(-1, -1, -1, 1, 0) == "PC"
    assert decide(1, 1, -1, -1, 0) == ""
    assert decide(1, -1, 1, -1, 0) == ""
    assert decide(0, 1, 1, -1, 0) == ""
    assert decide(1, 1, 0, 0, -1) == "D"


def test_replacement_is_counted_once():
    r = parts([({"T": 2, "L": -1, "A": -1}, -1, -1)])
    assert r["net"] == 1 and r["base"]["T"]["flip_delta"] == -3
    assert r["base"]["A"] == {"hits": 1, "held": 1, "mae": 0, "flip_delta": 0}
