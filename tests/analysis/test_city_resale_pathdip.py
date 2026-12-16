import pytest

from scripts.analysis.city_resale_pathdip import allocation, flags, month


def test_smaller_and_larger_declines_and_exact_ties():
    peers = [-4, -3, -1, 1]
    assert flags(0, 1, peers) == ""
    assert flags(-1, 0, peers) == "B"
    assert flags(-2, 1, peers) == "BC"
    assert flags(-1, 1, peers) == "PBC"
    assert flags(-3, 1, peers) == "BCD"


def test_no_split_ties_and_conditional_lottery():
    one = [(-3, 1, "B"), (-3, -1, ""), (2, -1, "")]
    assert month(one) == (0, 0.75)
    z = allocation([one, one], "B")
    assert z["tail"] == pytest.approx(1 / 9)
    assert z["drop_month"] == pytest.approx(2 / 3)
    assert allocation([], "C")["tail"] is None
