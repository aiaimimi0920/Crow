"""A simple panel tied on one print has not passed the one-voter test."""

from scripts.analysis.city_resale_votelatch import closed, distinct, shift, split


def test_margin_both_sides():
    assert closed((52, 50, 26, 0)) and not closed((52, 50, 26, 0), 1)
    assert closed((52, 50, 25, -1), 1) and not closed((51, 50, 25, -1), 1)
    assert not split((51, 26, 27, 1), 1)
    assert split((51, 27, 27, 1), 1)


def test_same_price_supersedes_not_reinforces():
    def row(m, d, s):
        return {"month": m, "issued": d, "polls": {"k": (52, 50, s, 1)}}

    a, b, c = row("a", 1, 40), row("a", 2, 35), row("b", 3, 48)
    assert distinct([a, b], "k", 0) == []
    assert distinct([a, b, c], "k", 0) == [2, 3]
    assert distinct([a, row("a", 2, 26), c], "k", 0) == []


def test_turnover_not_net():
    assert shift({"simple": set("abcd")}, {"simple": set("bef")}, "c") == [2, 2]
