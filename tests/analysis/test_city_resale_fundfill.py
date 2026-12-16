import pytest

from scripts.analysis.city_resale_fundfill import extend, inverse


def test_bounds():
    assert inverse(2001, 0) == [2000, 2002]
    with pytest.raises(ValueError, match="no integer"):
        inverse(1, 10)
    with pytest.raises(ValueError, match="invalid"):
        inverse(1, -1000)


def test_delay_and_quarantine():
    rows = {"2018-03": {"published": "2018-04-12", "units": 11156, "permille": 0}}
    old = {"units": [None, None]}
    assert extend("2018-04-12", old, rows, True)["units"] == [None, None]
    assert extend("2018-05-12", old, rows, True)["units"] == [None, [11156, 11156]]
    rows["2018-03"]["published"] = "2018-04-11"
    assert extend("2018-04-12", old, rows, True)["state"] == "derived"
    old["units"][1] = [10000, 10002]
    assert extend("2018-04-12", old, rows, True)["state"] == "conflict"
    assert extend("2018-04-12", old, rows, False)["change"] == 1
    old["units"][0] = [11153, 11154]
    assert extend("2018-04-12", old, rows, True)["state"] is None
