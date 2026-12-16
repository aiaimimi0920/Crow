import pytest

from scripts.analysis.city_resale_bridge import calls, loan, origin


def test_range_protection_does_not_veto_force():
    f = {"Q": 1, "T": -0.5}
    votes = dict.fromkeys("SWC", 0)
    assert origin(f, -1, 3, 2, -1, -1, votes, None) == "both"
    assert origin(f, -1, 2, 2, -1, -1, votes, None) == "range"
    assert origin(f, -1, 3, 2, -1, -1, votes, {"realty": 1, "broad": 1}) == "force"
    with pytest.raises(ValueError, match="unmatched"):
        origin(f, -1, 2, 2, -1, -1, dict.fromkeys("SWC", 1), None)


def test_margin_requires_absolute_and_relative():
    row = {
        "mortgage_yoy_tenths": -1,
        "sales_value_yoy_tenths": -3,
        "deposit_yoy_tenths": None,
        "residential_yoy_tenths": -2,
    }
    assert loan(row, 1)["V"] and not loan(row, 1)["B"]
    assert not loan(row, -1)["A"] and not loan(row, 1)["F"]
    assert not loan(None, 1)["B"]


def test_later_reversal_blocks_restoration():
    f = {"U": 1, "Q": 1, "T": -0.5, "D": -0.5, "Z": -0.5, "X": -0.5, "N": -0.5}
    assert calls(f, 1001, None, None)["D"] == 0.25
    assert calls({**f, "X": 1}, 1001, None, None)["D"] == -0.5
    assert calls({"U": 1, "N": -0.5}, 1001, None, None)["D"] == 0.25
    assert calls(f, 1000, None, None)["D"] == -0.5
