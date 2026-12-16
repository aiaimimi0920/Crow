import pytest

from scripts.analysis.city_resale_twincycle import (
    at_month,
    ballot,
    calls,
    decide,
    state,
)
from scripts.analysis.city_resale_twincycle_source import merge, table


def test_net_margin_and_local_dissent():
    for d in (-1, 1):
        turn = (d, -d, -d)
        same = (d, d, d)
        flat = (d, 0, -d)
        v = ballot([turn] * 2 + [flat] + [(-d, d, d)] * 2, d)
        assert v["aligned"] == 3 and v["pair"] == 2
        assert calls(d, flat, v) == {"P": -d / 2, "R": -d / 2, "A": -d / 2, "U": d}
        assert calls(d, same, v) == {"P": d, "R": d, "A": -d / 2, "U": d}
        assert calls(d, flat, ballot([turn, flat, same], d))["P"] == d
        assert calls(d, flat, ballot([turn, turn, same], d))["P"] == d
        assert calls(d, flat, ballot([turn, turn, (0, 0, 0), (0, 0, 0)], d))["P"] == d
        assert calls(d, (-d, d, d), v)["P"] == d
        assert calls(0, flat, None)["P"] == 0


def test_monthly_disagreement_does_not_vote():
    assert state([1001, 999, 1032], [999, 999]) == (-1, 0, 1)
    assert state([999, 1000], [1000, 1001]) == (0, 0, -1)
    assert state([999, 1001], [999, 1001]) == (1, -1, -1)


def test_missing_copy_does_not_supply_commercial():
    r = {"北京": [999, 1000]}
    one = {"resale": r, "new": r}
    assert merge([one, {"resale": r}], {"北京": 999}) == {"resale": r}
    with pytest.raises(ValueError, match="reprints"):
        merge([one, {"resale": r, "new": {"北京": [999, 1001]}}], {"北京": 999})
    with pytest.raises(ValueError, match="anchor"):
        merge([one], {"北京": 1000})


def test_price_type_and_column_order():
    assert table([["城市", "新建住宅价格指数"] * 2], False, True) is None
    with pytest.raises(ValueError, match="columns"):
        table(
            [["城市", "新建商品住宅价格指数"] * 2, ["同比", "环比", "定基"] * 2],
            False,
            True,
        )


def test_unavailable_month_and_date_guard():
    cal = {"2011-08": {"public_by_day": "2011-09-18", "ticks": {"resale": {}}}}
    assert not at_month(cal, "2011-08", "2011-09-18")
    with pytest.raises(ValueError, match="unpublished"):
        at_month(cal, "2011-08", "2011-09-17")
    rows, votes = decide({}, {"北京": (-1, -1)}, set())
    assert not votes and set(rows["北京"]["forecast_pct"].values()) == {-1}
