import pytest

from scripts.analysis.run_city_inventory_cover_source import read_stock
from src.analysis.six_month.city_reference import Tables

TABLE = "<table><tr><td>指标</td><td>绝对量</td><td>同比增长（%）</td></tr><tr><td>商品房待售面积（万平方米）</td><td>200</td><td>1.3</td></tr><tr><td>其中：住宅</td><td>150</td><td>-1.2</td></tr></table>"


def extract(s, m="2019-07", kind="nbs"):
    p = Tables()
    p.feed(s)
    p.close()
    return read_stock(p, m, kind)


def test_select_residential_and_check_repeated_table():
    assert extract(TABLE * 2) == (150, -12)
    with pytest.raises(ValueError):
        extract(TABLE + TABLE.replace("-1.2", "1.2"))
    for v, new in [
        ("其中：住宅", "办公楼"),
        ("同比", "环比"),
        ("150", "201"),
        ("待售", "销售"),
        ("-1.2", "-1"),
    ]:
        with pytest.raises(ValueError):
            extract(TABLE.replace(v, new))


def test_no_monthly_change_as_yoy():
    text = "住宅待售面积减少652万平方米"
    assert extract(text, "2016-03", "reprint") is None
    with pytest.raises(ValueError):
        extract(text)
    with pytest.raises(ValueError):
        extract(text + TABLE, "2016-03", "reprint")
