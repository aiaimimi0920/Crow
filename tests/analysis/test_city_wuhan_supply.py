from datetime import date

import pytest

from scripts.analysis.city_wuhan_supply import area, decide, gap, signal
from scripts.analysis.city_wuhan_supply_source import SUFFIX, extract, fields

BODY = (
    "3月，全市商品房新增上市面积300万平方米；新建住房上市面积10.00万平方米。"
    "全市新建商品房销售面积100万平方米；新建住房网签销售面积（含预签约）11.00万平方米。"
    "截至2023年3月末，已批准预售尚未网签的商品住房164120套，面积1879.75万平方米。"
)
AT = date(2023, 4, 12)
PRICE = date(2023, 2, 1)
END = date(2023, 3, 1)
OLD = {"U": 1, "F": 1, "A": -0.5, "Q": -0.5}


def inputs():
    briefs, tables = {}, {}
    for i in range(1, 4):
        m, day = date(2023, i, 1), date(2023, i + 1, 11)
        briefs[m] = day, fields(BODY.replace("3月", f"{i}月"), str(m)[:7])
        tables[m] = day, {"usable": True, "area_hundredths_m2": 11_000_000}
    return briefs, tables


def test_brief_keeps_residential_qualification_precision_and_stock_separate():
    title = "2023年3月" + SUFFIX
    raw = f"""
    <meta name="ArticleTitle" content="{title}">
    <meta name="PubDate" content="2023-04-11 08:00">
    <h2>{title}</h2><div class="option"><span>2023-04-11 08:00</span>
    <span>武汉市住房和城市更新局</span></div>
    <div class="article-box"><p>{BODY}</p></div>""".encode()
    r = extract(raw, "2023-03", "2023-04-11")
    assert r["supply"] == {"name": "新建住房上市面积", "area_10k_m2": "10.00"}
    assert r["sales"]["name"] == "新建住房网签销售面积（含预签约）"
    assert r["stock"] == {"units": 164120, "area_10k_m2": "1879.75"}
    with pytest.raises(ValueError, match="date"):
        extract(raw, "2023-03", "2023-04-10")
    with pytest.raises(ValueError, match="metadata"):
        extract(raw, "2023-02", "2023-04-11")


@pytest.mark.parametrize(
    "bad",
    [
        BODY.replace("新建住房上市", "新建商品房上市"),
        BODY.replace("10.00万平方米", "10.00万套"),
        BODY.replace("3月，", "1-3月，"),
        "累计" + BODY,
        BODY.replace("3月末", "4月末"),
        BODY + BODY,
    ],
)
def test_ambiguous_or_different_fields_fail(bad):
    with pytest.raises(ValueError):
        fields(bad, "2023-03")


def test_precision_and_union_not_average():
    assert area("10.00") == (19_990_000, 20_010_000)
    assert area("10.0") == (19_900_000, 20_100_000)
    assert area("10") == (19_000_000, 21_000_000)
    b, t = inputs()
    t[END][1]["area_hundredths_m2"] = 9_000_000
    assert gap(b[END][1], t[END][1])["B"] == (-2_010_000, 2_020_000)
    s = signal(b, t, AT, PRICE)
    assert s["newer"] and s["sign"] == {"B": 0, "S": 0, "T": 1, "M": 1, "N": 0}
    assert decide(OLD, s["sign"])["forecast_pct"] == {
        **OLD,
        "B": -0.5,
        "S": -0.5,
        "T": 0.25,
        "M": 0.25,
        "N": -0.5,
    }


def test_touching_is_uncertain_and_zero_forecast_stays_zero():
    b, t = inputs()
    b[END][1]["sales"]["area_10k_m2"] = "10.01"
    assert signal(b, t, AT, PRICE)["sign"]["B"] == 0
    assert decide({**OLD, "Q": 0}, {"B": 1})["forecast_sign"]["B"] == 0


def test_no_backfill_if_latest_table_unavailable_or_disputed():
    b, t = inputs()
    t[END] = AT, t[END][1]
    s = signal(b, t, AT, PRICE)
    assert s["end"] == "2023-03" and s["one"]["state"] == "not_public"
    assert not any(s["sign"].values())
    t[END] = date(2023, 4, 11), {"usable": False}
    assert signal(b, t, AT, PRICE)["one"]["state"] == "disputed"
    b[END] = AT, b[END][1]
    assert signal(b, t, AT, PRICE)["end"] == "2023-02"
    assert signal(b, t, date(2023, 6, 12), END)["state"] == "no_recent_brief"


@pytest.mark.parametrize("key", ["sales", "supply"])
def test_name_changes_or_missing_prior_month_block_only_three(key):
    b, t = inputs()
    assert signal(b, t, AT, PRICE)["sign"]["B"] == 1
    b[PRICE][1][key]["name"] += "（变更）"
    s = signal(b, t, AT, PRICE)
    assert s["three"]["state"] == "scope_change"
    assert s["sign"]["B"] == 0 and s["sign"]["S"] == 1
    del b[PRICE]
    assert signal(b, t, AT, PRICE)["three"]["state"] == "not_public"
