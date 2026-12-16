from datetime import date

import pytest

from scripts.analysis.city_resale_depositshift import decide, first, warning
from scripts.analysis.run_city_resale_depositshift_source import parse

PAIR = (
    "其中,住户存款增加2.87万亿元,非金融企业存款减少2.4万亿元,财政性存款减少5287亿元。"
)


def test_publication_day_excluded_and_unknown_credit_does_not_confirm():
    m = date(2021, 5, 1)
    panels = [{m: (date(2021, 6, 12), {})}] * 3
    assert warning(panels, "2021-06-12")["month"] is None
    v = warning(panels, "2021-06-13")
    assert v["month"] == "2021-05" and not any(v["votes"].values())


def test_deposit_pair_requires_credit_and_cannot_overwrite_h():
    f = {"A": -1, "H": -1, "B": 0.5}
    votes = {"B": 1, "C": 1, "P": 1, "R": 1, "Y": 1}
    q = decide(f, 1, votes)
    assert q["B"] == 0.5 and q["T"] == -0.5
    assert decide(f, None, votes)["L"] == -1
    assert decide(f, -1, votes)["B"] == -1
    assert decide(f, -1, votes)["L"] == 0.5
    assert decide(dict(f, H=0.5), 1, votes)["T"] == 0.5
    q = decide(f, 1, dict(votes, P=0, B=0))
    assert q["C"] == 0.5 and q["B"] == -1


def test_price_first_and_report_first_action_are_different():
    rows = [
        ["d1", "k", "p1", "r", "t1", False, 0, 0],
        ["d2", "k", "p1", "r", "t2", True, 1, -1],
        ["d3", "k", "p2", "r", "t2", True, -1, 1],
    ]
    assert first(rows, False)["net"] == -1
    assert first(rows, True)["net"] == 1


def test_ytd_and_monthly_can_be_in_either_order():
    a = "2月份人民币存款减少3011亿元。" + PAIR
    b = "前两个月,人民币存款累计增加3.55万亿元。" + PAIR.replace("2.87", "3.74")
    for x in (a + b, b + a):
        q = parse(x, "2018-02")
        assert q["monthly"]["firm"]["flow_yi"] == -24000
        assert q["monthly"]["firm"]["tick_yi"] == 1000
        assert q["ytd"]["household"]["flow_yi"] == 37400
    with pytest.raises(ValueError, match="duplicate"):
        parse(a + a, "2018-02")


def test_wrong_scope_or_basis_rejected():
    with pytest.raises(ValueError, match="period"):
        parse("一季度人民币存款增加1万亿元。" + PAIR, "2019-02")
    with pytest.raises(ValueError, match="unpaired"):
        parse("2月外币存款增加1万亿元。" + PAIR, "2019-02")
    with pytest.raises(ValueError, match="unpaired"):
        parse("2月人民币存款增加1万亿元。" + PAIR.replace("非金融", ""), "2019-02")


def test_april_special_paragraph_never_takes_the_later_cumulative():
    q = parse(
        "4月份人民币存款增加909亿元,同比多增8161亿元。住户存款减少7032亿元,同比少减8677亿元。"
        "非金融企业存款减少1210亿元,同比少减2346亿元。前4个月住户存款和非金融企业存款分别增加7.12万亿元和1.27万亿元。",
        "2022-04",
    )
    assert list(q) == ["monthly"] and q["monthly"]["firm"]["flow_yi"] == -1210
