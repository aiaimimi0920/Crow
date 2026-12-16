from datetime import date

import pytest

from scripts.analysis.run_city_inventory_brake import decide, pools, transfer


def test_inventory_spread_excluding_self_and_clock():
    votes = [{"x": 1, "a": -1, "b": -1, "c": -1, "d": 0}, {"x": -1, "a": 1}, {}]
    f = dict.fromkeys("UQTDZB", 2)
    old = {"X": 2, "N": 2, "M": 2}
    slow = {"X": 2, "B": -1}

    def call(stock):
        r = {"unsold_yoy_tenths": stock, "residential_yoy_tenths": 1}
        return decide(f, old, slow, r, votes, -1, 0, "x")

    assert call(3)["extra"] == [True, False, False]
    assert call(3)["forecast_pct"]["B"] == -1
    for v in (None, 2, -1):
        assert call(v)["forecast_pct"]["B"] == 2
    with pytest.raises(ValueError):
        decide(f, old, {**old, "B": 2}, None, votes, -1, 0, "x")
    m = date(2017, 1, 1)
    cal = {m: (date(2017, 2, 18), {"x": 100.0})}
    prices = {
        name: cal for name in ("primary", "external", "replication", "fresh", "wide")
    }
    assert pools(
        cal, [m] * 6, "2017-02-18", {"2017-01": {"public_by_day": "2017-02-19"}}, prices
    ) == [{}, {}, {}]


def test_transfer_separates_new_votes_from_repeated_success():
    ws = [
        {"origin": t + "-12", "cities": {k: {"observed_sign": s, "extra": [True]}}}
        for t, k, s in [("2014-04", "a", -1), ("2017-11", "b", 1), ("2021-06", "a", -1)]
    ]
    result = transfer(ws, 0, {"a"})
    assert result["all"]["net"] == 1
    assert result["outside"]["net"] == -1
    assert result["without_2014"]["net"] == 0 and result["without_both"]["net"] == -1
