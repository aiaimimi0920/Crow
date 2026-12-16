from datetime import date

import pytest

from scripts.analysis.city_resale_qinflow import audit, choose, demand, single
from scripts.analysis.city_sales import FIELDS


def test_no_action_is_not_an_average_of_zero():
    row = {"cities": {"city": {"forecast_sign": {"B": 1, "J": 1}}}}
    a = audit([row], "B", "J")
    assert a["equal_month"] is None and a["tape"] == []
    assert a["months"] == a["omit_year"] == a["net"] == 0


def test_monthly_delta_is_not_the_change_in_growth():
    # 20% to 10% is a slowdown. The implied increment is still positive.
    assert single(330, 120, 100, 200)["sign"] == 1
    assert single(165, 120, 100, 200)["sign"] == -1
    assert single(220, 120, 100, 200)["sign"] == 0
    assert single(125, 120, 500, 200) is None
    assert single(121, 120, 100, 200) is None
    assert single(None, 120, 100, 200) is None


def test_no_same_day_or_scope_crossing():
    cal = {
        date(2021, m, 1): (date(2021, m + 1, 12), dict.fromkeys(FIELDS, v))
        for m, v in ((2, 200), (3, 100))
    }
    levels = {"2021-02": (120, 120), "2021-03": (330, 165)}
    assert demand(cal, levels, "2021-04-12", 0) is None
    with pytest.raises(ValueError, match="different sales"):
        demand(cal, levels, "2021-04-12", -1)
    info = demand(cal, levels, "2021-04-13", -1)
    assert [info[k]["flow"]["sign"] for k in FIELDS] == [1, -1]
    cal[date(2023, 4, 1)] = (date(2023, 5, 11), {})
    assert demand(cal, levels, "2023-05-13", 0) is None


@pytest.mark.parametrize("s", [1, -1])
def test_two_flows_and_only_abstaining_credit_extend_the_pool(s):
    c = {"forecast_pct": {"J": s, "N": s}, "forecast_sign": dict.fromkeys("JNU", s)}
    data = {k: {"rate": s * 10, "flow": {"sign": -s}} for k in FIELDS}

    def run(credit, old=(s, s), high=False):
        v = {"S": -s, "W": -s, "C": credit}
        return choose(c, old, s, high, v, data)

    p = run(s)
    assert p["B"] == p["E"] == p["T"] == -s / 2
    assert p["P"] == p["L"] == s
    assert run(0)["T"] == -s / 2 and run(0)["B"] == s
    assert run(-s)["T"] == run(s, None)["T"] == run(s, high=True)["T"] == s
    data[FIELDS[0]]["flow"] = None
    assert run(s)["B"] == s and run(s)["M"] == -s / 2
