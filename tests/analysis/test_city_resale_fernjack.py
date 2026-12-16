import pytest

from scripts.analysis.city_resale_fernjack import action, mature, stress


def test_calendar_deletes_partial_edges_and_requires_enough_months():
    x = [True] * 9
    data = {
        f"{year}-{m:02d}-12": [("a", x, 1, 1)]
        for year in (2019, 2020)
        for m in range(1, 8)
    }
    snap = {"months": 14, "last": "2020-07-12", "p": [[1] * 3] * 2}
    z = stress(data, x, "2021-02", snap)
    assert z["fresh"] and z["new"] == [1, 1] and z["six"] is None
    assert action(z, z) == "B"
    data = {
        f"{year}-{m:02d}-12": [("a", x, 1, 1)]
        for year in range(2014, 2021)
        for m in (1, 7)
    }
    z = stress(data, x, "2021-03", snap)
    assert not z["fresh"] and z["six"][0][1:] == ["2014-01-12"] * 2
    assert action(z, z) == "PBCD"


def test_visible_price_month_is_not_a_mature_training_target():
    t = "2020-01-12"
    data = {t: ("2020-01-12", [])}
    mature(data, t, "2020-08-16", "2020-07", {}, {})
    assert t in data
    with pytest.raises(ValueError, match="unsettled"):
        mature({t: ("2020-09-12", [])}, t, "2020-09-12", "2020-08", {}, {})
