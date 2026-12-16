from math import comb

from scripts.analysis.city_resale_weekjury import chances, flags, jury


def test_tie_is_not_majority():
    assert flags(8, 16, 24, 28, 52) == "B"
    assert flags(9, 16, 26, 26, 52) == "BC"
    assert flags(9, 16, 25, 27, 52) == "PBC"
    assert flags(15, 16, 25, 27, 52) == "PBCD"


def test_juror_selection_probability():
    assert chances(67, 0) == (0, 0, 0, 0)
    assert chances(5, 62) == (comb(62, 4), 0, 0, 0)
    assert chances(38, 29) == (comb(38, 9), comb(38, 9), 0, 0)
    assert chances(37, 30)[-1] == comb(37, 9)


def test_support_requires_strict_majority():
    assert jury(5, 31) == (True, False, False, False)
    assert jury(9, 29) == (True, True, False, False)
    assert jury(6, 30) == (True, True, True, False)
