import pytest

from scripts.analysis.city_saving_source import SPECIAL, parse


def test_month_and_cumulative_order() -> None:
    body = "前两个月人民币存款增加4.58万亿元,同比多增1.03万亿元。其中,住户存款增加5.19万亿元,非金融企业存款增加1.59万亿元。2月当月人民币存款增加1.31万亿元,同比多增1.61万亿元。其中,住户存款增加1.33万亿元,"
    result = parse(body, "2019-02")
    assert result["ytd"]["flow_yi"] == 51900
    assert (result["monthly"]["flow_yi"], result["monthly"]["tick_yi"]) == (13300, 100)
    with pytest.raises(ValueError, match="period"):
        parse(body, "2019-03")
    with pytest.raises(ValueError, match="duplicate"):
        parse(body * 2, "2019-02")


def test_april_distinguishes_enterprises_and_monthly() -> None:
    line = "4月份人民币存款增加909亿元,同比多增8161亿元。住户存款减少7032亿元,同比少减8677亿元。"
    result = parse(line + SPECIAL, "2022-04")
    assert result["monthly"]["flow_yi"] == -7032
    assert result["ytd"]["flow_yi"] == 71200
    with pytest.raises(ValueError, match="April"):
        parse(line, "2022-04")


def test_old_wording_and_scope() -> None:
    line = "当月人民币存款净下降2010亿元,同比少增3618亿元。其中,住户存款净下降7272亿元,"
    assert parse(line, "2011-10")["monthly"]["flow_yi"] == -7272
    with pytest.raises(ValueError, match="unmatched"):
        parse(line.replace("人民币", "外币"), "2011-10")
    with pytest.raises(ValueError, match="unmatched"):
        parse(line + "住户存款少增10亿元", "2011-10")
