import pytest

from scripts.analysis.city_resale_borrow import signals, visible
from scripts.analysis.run_city_resale_borrow import change, interval, reason


def test_precision_and_change_units():
    assert change("(1.4)") == -14
    assert interval("5.36") == (1071, 1073)
    assert interval("5.4") == (1070, 1090)
    with pytest.raises(ValueError):
        change("0.12")


def test_quarantine_uses_only_prior_evidence():
    older = ["6.0", "6.3", "3.5", "(1.6)", "0.2"]
    now = ["5.4", "5.7", "(3.3)", "(1.1)", "0.11"]
    assert reason(now, now, older, True) == "national_copy"
    assert reason(now, None, older, True) == "inconsistent"
    assert reason(now, None, older, False) is None
    assert reason(now, None, now, False) == "repeat"
    assert reason(["0.0", None, None, "0.0", None], None, None, False) == "missing"


def test_no_same_day_or_stale_quote():
    data = {"2018-03": {"ready": "2018-05-12", "quotes": {"武汉": 1}}}
    assert not visible(data, "2018-05-12", "2018-05-12", 2)
    assert visible(data, "2018-05-12", "2018-05-13", 2) == {"武汉": 1}
    assert not visible(data, "2018-06-12", "2018-06-12", 2)


def test_difference_must_clear_two_half_grids():
    r = {"local": 2, "market": 1, "rate": (1010, 1030), "base": (990, 1010)}
    p = signals(1, r, True)
    assert p["C"] and not p["B"] and not p["R"]
    assert signals(-1, {**r, "local": -1}, True)["B"]
    assert not signals(-1, {**r, "local": -1}, False)["B"]
