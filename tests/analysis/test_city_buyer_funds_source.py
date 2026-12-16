import pytest

from scripts.analysis.run_city_buyer_funds_source import climate, deposit
from src.analysis.six_month.city_reference import Tables


def page(text):
    p = Tables()
    p.feed(text)
    p.close()
    return p


def test_climate_current_print_not_historical_base():
    assert (
        climate(
            "国房景气指数”，今年起发布的是基期修定后的值）为100.78，国房景气指数100点",
            "2017-02",
        )
        == 10078
    )
    assert climate("climateindexwas95.1,", "2013-12") == 9510
    assert climate("销售面积", "2026-02") is None
    for text, month in [
        ("国房景气指数”为95", "2025-12"),
        ("景气指数", "2026-03"),
        ("climateindexwas95.11,climateindexwas93.22", "2015-06"),
    ]:
        with pytest.raises(ValueError):
            climate(text, month)


def test_table_text_and_position_agreement():
    txt = "定金及预收款500亿元，下降1.1%"
    table = "<table><tr><td>定金及预收款</td><td>500</td><td>-1.1</td></tr><tr><td>个人按揭贷款</td><td>10</td><td>2.0</td></tr></table>"
    assert deposit(page(txt + table), "nbs", "2021-06") == -11
    assert deposit(page(txt), "reprint", "2021-06") == -11
    for t in (
        txt,
        txt + table.replace("-1.1", "1.1"),
        txt + table.replace("定金及预收款", "国内贷款"),
    ):
        with pytest.raises(ValueError):
            deposit(page(t), "nbs", "2021-06")
    assert deposit(page(""), "nbs", "2013-03") is None
    with pytest.raises(ValueError):
        deposit(page(txt), "nbs", "2013-03")
