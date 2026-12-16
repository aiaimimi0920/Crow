from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_rebound import annual, decide, diagnostics, levels, project
from scripts.analysis.city_sales import FIELDS
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def test_sales_levels_accept_combined_report_but_exclude_same_day_and_stale():
    sales = {
        date(2023, 2, 1): (date(2023, 3, 15), dict.fromkeys(FIELDS, -1)),
        date(2023, 3, 1): (date(2023, 4, 17), dict.fromkeys(FIELDS, 1)),
    }
    assert levels(sales, date(2023, 3, 15)) is None
    assert levels(sales, date(2023, 4, 17))["yoy_tenths"] == [-1, -1]
    assert levels(sales, date(2023, 4, 18))["month"] == "2023-03"
    assert levels(sales, date(2023, 6, 12)) is None


@pytest.mark.parametrize("side", [-1, 1])
def test_countertrend_requires_two_votes_and_symmetric_reversal(side):
    old = dict.fromkeys("UFAQ", side)
    weak = {"yoy_tenths": [-side, -side]}
    c = decide(old, -side, side, -side, weak)
    assert c["forecast_pct"]["B"] == -side / 2 and c["group"] == "both"
    one = decide(old, -side, side, -side, {"yoy_tenths": [-side, 0]})
    assert one["group"] == "one"
    assert one["forecast_pct"]["S"] == -side / 2
    assert one["forecast_pct"]["B"] == one["forecast_pct"]["M"] == side
    for local, latest, trend in (
        (None, side, -side),
        (-side, 0, -side),
        (-side, side, 0),
    ):
        assert decide(old, local, latest, trend, weak)["forecast_pct"]["B"] == side
    assert decide(old, -side, side, -side, None)["group"] == "unavailable"
    assert (
        decide(dict.fromkeys("UFAQ", 0), -side, side, -side, weak)["forecast_pct"]["B"]
        == 0
    )


def test_fixed_clock_and_complete_trailing_window():
    m = date(2023, 2, 1)
    prices = {
        add_months(m, j): (
            add_months(m, j + 1).replace(day=16),
            dict.fromkeys((*BASKET, "北京"), 101 if j == 0 else 99),
        )
        for j in range(-11, 3)
    }
    c = {"forecast_pct": dict.fromkeys("UFAQ", 2)}
    w = {
        "origin": "2023-04-12",
        "issued_on": "2023-04-12",
        "target_month": "2023-10",
        "reference_month": "2023-02",
        "cities": {"北京": c},
    }
    sales = {m: (date(2023, 3, 15), dict.fromkeys(FIELDS, -2))}
    call = project(prices, prices, sales, w, "initial")
    assert call["annual_net"] == -16 and call["market_side"] == 1
    assert call["cities"]["北京"]["forecast_pct"]["B"] == -1
    prices[add_months(m, 1)][1].clear()
    c["observed_sign"] = -1
    assert project(prices, prices, sales, w, "initial") == call
    with pytest.raises(ValueError, match="unmatched"):
        project(prices, prices, sales, w, "revision")
    w["cities"] = {next(iter(HOLDOUT_CITIES)): c}
    with pytest.raises(ValueError, match="reserved"):
        project(prices, prices, sales, w, "initial")
    first = add_months(m, -11)
    prices[first] = (date(2023, 4, 13), prices[first][1])
    with pytest.raises(ValueError, match="unpublished"):
        annual(prices, m, date(2023, 4, 12), ("北京",))
    del prices[first]
    assert annual(prices, m, date(2023, 4, 12), ("北京",)) == {}


def test_group_counts_do_not_credit_the_wrong_control():
    old = dict.fromkeys("UFAQ", 1)
    cells = {
        k: {
            **decide(old, -1, 1, -1, {"yoy_tenths": [-1, mortgage]}),
            "observed_pct": -1,
            "observed_sign": -1,
        }
        for k, mortgage in (("北京", -1), ("武汉", 1))
    }
    out = diagnostics([{"origin": "2023-04-12", "cities": cells}])
    assert out["groups"]["one"]["gained"] == out["groups"]["both"]["gained"] == 1
    assert out["months"]["2023-04-12"]["gained"] == 1
    assert out["from_q"]["1"]["n"] == 1
