"""Release dates, rounding, ambiguity and incremental transfer for the credit screen."""

from datetime import date

from scripts.analysis.city_resale_creditshare import (
    annual,
    band,
    decide,
    read,
    signal,
    vote,
)
from scripts.analysis.city_resale_creditshare_source import period, rate
from src.analysis.six_month.contracts import add_months


def test_only_explicit_growth_with_precision():
    assert period("2017年1-11月北京市货币信贷统计数据报告") == "2017-11"
    assert rate("人民币住户贷款比年初增加711.6亿元，同比增长7.7%", "住户") == ""
    assert (
        rate("人民币各项贷款余额8.6万亿元，比年初增加5042.3亿元，同比增长6.2%", "各项")
        == "6.2"
    )
    assert vote(band("5"), band("4.8")) == 0
    assert vote(band("5.0"), band("4.8")) == 1
    assert vote(band("5.0"), band("4.9")) == 0
    assert vote(band("-1.5"), band("-2.0")) == 0


def test_migration_is_not_backdated():
    bj = read()
    t = "2021-12-12"
    assert signal(bj, t, t, "published")["state"] == "ok"
    assert signal(bj, t, t, "strict")["state"] == "stale"
    assert signal(bj, "2023-03-12", "2023-03-12", "published")["state"] == "break"


def test_late_intermediate_or_currency_disables_growth():
    t = "2021-08-12"
    m = date(2021, 6, 1)
    data = {
        add_months(m, -i): {
            "household": 2000 - i * 10,
            "total": 8000,
            "scope": "all",
            "status": "ok",
            "available": "2021-08-01",
        }
        for i in range(14)
    }
    assert signal(data, t, t, "available")["joint"] == 1
    data[add_months(m, -5)]["scope"] = "CNY"
    assert signal(data, t, t, "available")["state"] == "currency"
    data[add_months(m, -8)]["available"] = t
    assert signal(data, t, t, "available")["state"] == "gap"


def test_same_month_guard_and_price_direction():
    assert annual([1000] * 12) == 0 and annual([999] * 12) == -1
    a = {"state": "ok", "joint": 1, "now": 1}
    z = decide(-2, a, {"state": "gap"}, 1)
    assert z["P"] == z["I"] == 1 and z["T"] == z["D"] == -2
    z = decide(2, {"state": "gap"}, {"state": "ok", "joint": -1}, -1)
    assert z["P"] == z["L"] == 2 and z["T"] == -1
