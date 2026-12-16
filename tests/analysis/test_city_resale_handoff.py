import pytest

from scripts.analysis.city_resale_handoff import action, clocks, roll


def test_reversal_requires_opposition_and_no_improvement():
    p, stats = action(-1, 1, [(1, 1), (1, 1), (1, -1)])
    assert p["B"] == -1 and p["V"] == 0.5 and p["F"] == -1
    assert stats == {"before": -3, "after": -1, "switches": 1}
    p, _ = action(-1, 1, [(1, 1), (1, 1), (1, -1), (-1, 1)])
    assert p["B"] == 0.5 and p["F"] == -1
    assert action(1, -1, [(-1, 0)])[0]["B"] == 1
    assert set(action(0, -1, [])[0].values()) == {0}


def test_roll_separates_month_removed_and_month_added():
    assert roll([1010, 1000, 1000, 1000, 1000, 1000, 995, 1010]) == [1, 0, -1, -1, 1]


def test_same_price_must_be_an_earlier_issue():
    x = {
        "origin": "2021-01-12",
        "reference_month": "2020-12",
        "issued_on": "2021-01-16",
    }
    y = {
        "origin": "2021-02-12",
        "reference_month": "2020-12",
        "issued_on": "2021-02-12",
    }
    seq = {"revision": [x], "initial": [{}, y]}
    assert clocks(seq, "initial") == {y["origin"]: x["origin"]}
    x["issued_on"] = y["issued_on"]
    with pytest.raises(ValueError, match="handoff"):
        clocks(seq, "initial")
