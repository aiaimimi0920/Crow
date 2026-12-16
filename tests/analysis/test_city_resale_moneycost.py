from datetime import date

import pytest

from scripts.analysis import city_resale_moneycost as model
from scripts.analysis.run_city_resale_moneycost_source import parse
from src.analysis.six_month.contracts import add_months


def test_joint_headline_and_independent_body_are_both_required():
    head = "同业拆借和质押式债券回购月加权平均利率均为4.12%"
    body = "11月份,银行间人民币市场同业拆借月加权平均利率为4.12%,质押式回购加权均利率为4.12%"
    assert parse(head + "。" + body, "2013-11") == ("4.12", "4.12")
    with pytest.raises(ValueError, match="unconfirmed"):
        parse(head + "。" + body.replace("4.12", "4.11"), "2013-11")
    with pytest.raises(ValueError, match="month"):
        parse(head + "。" + body, "2013-01")


def test_conservative_rate_endpoints_and_late_report():
    interval = model.rate_interval
    assert interval("2.1") == (410, 430)
    assert interval("2.10") == (419, 421)
    cal = {}
    for i in range(16):
        m = add_months(date(2018, 1, 1), i)
        val = "2.10" if i < 12 else "2.11"
        cal[m] = (str(add_months(m, 1)), (interval(val), interval(val)))
    assert model.pressure(cal, "2019-05-12", "2019-05-01") == (
        "2019-03",
        (0, 0),
        (0, 0),
    )
    cal[m] = ("2019-05-01", (interval("2.13"), interval("2.13")))
    assert model.pressure(cal, "2019-05-12", "2019-05-02")[1] == (-1, -1)
    del cal[date(2018, 3, 1)]
    assert model.pressure(cal, "2019-05-12", "2019-05-02")[1] == (0, 0)
    assert model.pressure(cal, "2019-07-12", "2019-07-12")[0] is None


def test_price_rounding_and_abstention():
    assert model.change([1001] * 3 + [1000] * 3) == 0
    assert model.change([1002] * 3 + [1000] * 3) == -1
    assert model.change([999] * 3 + [1001] * 3) == 1
    with pytest.raises(ValueError):
        model.change([1000] * 5)
    cost = ("2021-01", (-1, -1), (1, 1))
    expected = {"B": -1, "C": -1, "Y": -1, "P": 0, "H": -1}
    assert model.warning(cost, (-4, -2))["votes"] == expected
    for momentum in [(-2, 3), (-1, 0), (None, None)]:
        assert model.warning(cost, momentum)["votes"]["B"] == 0
