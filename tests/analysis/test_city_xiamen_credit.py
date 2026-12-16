from datetime import date

import pytest

from scripts.analysis.city_xiamen_credit import call, diagnostics, evidence
from scripts.analysis.city_xiamen_credit_source import (
    HEADER,
    TITLE,
    article,
    balance,
    extract,
)


def sheet():
    rows = [[TITLE], ["", 43831, "", "单位：亿元人民币"], HEADER.copy()]
    rows.extend([[""]] * 9)
    rows.extend(
        [
            ["二、各项贷款"],
            ["㈠境内贷款"],
            ["⒈住户贷款", 500, 110.015],
            ["⑴短期贷款", 200, 10],
            ["⑵中长期贷款", 300, 100.015],
        ]
    )
    return rows + [[""]] * 7


def test_select_rmb_column_not_local_plus_foreign():
    rows = sheet()
    assert extract(rows, "2020-01") == 10002
    rows[1][1] = 43861
    assert extract(rows, "2020-01") == 10002
    with pytest.raises(ValueError):
        extract(rows, "2020-02")


@pytest.mark.parametrize(
    "i,j,value",
    [
        (1, 3, "单位：万元"),
        (2, 2, "外币余额"),
        (13, 0, "㈡境外贷款"),
        (15, 2, 12),
        (16, 2, True),
    ],
)
def test_wrong_section_unit_or_identity(i, j, value):
    rows = sheet()
    rows[i][j] = value
    with pytest.raises(ValueError):
        extract(rows, "2020-01")


def test_pin_manually_verified_pdf():
    with pytest.raises(ValueError, match="PDF"):
        balance(b"%PDF-1 changed", "2016-03")


def test_later_attachment_stamp_and_wrong_parent():
    title = "2016年10月" + TITLE
    link = "/xiamen/127690/3211356/index.html"
    raw = f"""<meta name="ArticleTitle" content="{title}"><meta name="PubDate" content="2016-11-24">
    <h2>{title}</h2><span id="shijian">2016-11-24 14:59:53</span>
    <a href="/xiamen/127690/3211356/2016121415004457806.xls">{title}.xls</a>""".encode()
    _, pub, stamp = article(raw, link, title, "2016-11-24")
    assert pub.date() == date(2016, 11, 24) and stamp == date(2016, 12, 14)
    with pytest.raises(ValueError):
        article(raw, link.replace("3211356", "3211357"), title, "2016-11-24")


def test_city_specific_cut_requires_review_before_extension():
    loans: dict = {date(2026, 3, 1): (date(2026, 4, 20), {})}
    with pytest.raises(ValueError, match="city-specific"):
        evidence({}, {}, loans, {}, date(2026, 3, 1), date(2026, 4, 21))


@pytest.mark.parametrize(
    "local,national,spread,changes",
    [(1, 1, 1, "SMNX"), (1, -1, 1, "BTSMX"), (-1, 1, 1, "NX"), (1, 1, 0, "SN")],
)
def test_local_credit_and_relative_price_controls(local, national, spread, changes):
    old = dict.fromkeys("UFAQ", -1.0)
    info = {
        "state": "ready",
        "local": {"sign": local},
        "national": {"sign": national},
        "spread_pp": spread,
    }
    assert {k for k, v in call(old, info)["forecast_pct"].items() if v == 0.5} == set(
        changes
    )
    assert set(call(old, None)["forecast_pct"].values()) == {-1.0}
    assert set(call(old, {"state": "stale"})["forecast_pct"].values()) == {-1.0}


def test_only_first_of_consecutive_same_side():
    rows = []
    for i, s in enumerate([1, 1, -1, 0, -1]):
        c = {"forecast_sign": {"M": s, "Q": -s}, "observed_sign": 1}
        rows.append(
            {"signal": {"state": "ready"}, "origin": str(i), "cities": {"厦门": c}}
        )
    assert [r["origin"] for r in diagnostics(rows)["first_changes"]] == ["0", "2", "4"]
