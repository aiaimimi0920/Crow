"""Time support, split and market controls."""

from fractions import Fraction as F

from scripts.analysis.city_resale_bankfree import decide, select


def test_prevalence_support():
    book = [(str(i), {1: (5 + i % 2, [F(2, 3), F(1, 4)])}) for i in range(36)]
    assert select(book[:-1], 1, 5) is None
    assert select(book, -1, 5) is None
    assert select(book, 1, 5)["inside"]
    assert select(book, 1, 5)["selected"] == [str(i) for i in range(34, 10, -2)]
    assert not select(book, 1, 7)["inside"]


def test_no_extrapolation():
    v = {"rates": ["3/5", "1/5"], "inside": False}
    assert decide(-1, 5, [2, 6], v)["actions"] == "BCD"
    v["inside"] = True
    assert decide(-1, 5, [2, 6], v)["actions"] == "PBCD"
    assert decide(1, 5, [2, 5], v)["actions"] == "D"


def test_disagreement():
    v = {"rates": ["2/5", "1/5"], "inside": True}
    assert decide(-1, 4, [2, 3], v)["actions"] == "C"
    assert decide(-1, 2, [2, 3], v)["r"] == "-1/2"
