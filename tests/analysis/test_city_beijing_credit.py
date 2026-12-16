from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET
from scripts.analysis.city_beijing_credit import decide, evidence, local, project
from scripts.analysis.city_beijing_credit_source import REVISION, article, extract
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months


def old_sheet():
    return [
        ["北京市中外资金融机构人民币存贷款主要项目表"],
        ["2019年4月 单位:亿元"],
        ["项目", "月末余额", "比年初增减额"],
        ["各项贷款合计"],
        ["（一）境内贷款"],
        ["1.住户贷款", 120.015, 21],
        ["（1）短期贷款", 20, 1],
        ["（2）中长期贷款", 100.015, 20],
        ["（2）中长期贷款", 999, 123],
    ]


def new_sheet():
    rows = [
        ["北京市金融机构人民币信贷收支表"],
        ["", "单位:亿元"],
        ["项目", *(2026 + j / 100 for j in range(1, 13))],
        ["各项贷款"],
        ["（一）境内贷款"],
    ]
    values = [
        ("1.住户贷款", 120),
        ("（1）短期贷款", 20),
        ("消费贷款", 5),
        ("经营贷款", 15),
        ("（2）中长期贷款", 100),
        ("消费贷款", 93),
        ("经营贷款", 7),
    ]
    return rows + [[k, 999, 999, v, *([""] * 9)] for k, v in values] + [[REVISION]]


def test_select_domestic_rmb_balance_and_ignore_revised_history():
    assert extract(old_sheet(), "2019-04")["rmb_long_hundredths_yi"] == 10002
    assert extract(new_sheet(), "2026-03") == {
        "rmb_long_hundredths_yi": 10000,
        "scope_note": REVISION,
        "split_checked": True,
    }


@pytest.mark.parametrize(
    "i,j,value",
    [
        (1, 0, "2019年4月 单位:万元"),
        (2, 1, "当月增加"),
        (4, 0, "境外贷款"),
        (5, 1, 100),
        (7, 1, True),
    ],
)
def test_wrong_section_unit_or_identity(i, j, value):
    rows = old_sheet()
    rows[i][j] = value
    with pytest.raises(ValueError):
        extract(rows, "2019-04")


@pytest.mark.parametrize(
    "i,j,value",
    [(2, 3, 2026.02), (7, 3, 1), (10, 3, 30), (9, 4, 50), (-1, 0, "注：新范围")],
)
def test_bad_calendar_split_or_scope(i, j, value):
    rows = new_sheet()
    rows[i][j] = value
    with pytest.raises(ValueError):
        extract(rows, "2026-03")


def test_cross_check_article_date():
    title = "2026年3月份北京市金融统计数据"
    raw = f"""<meta name="ArticleTitle" content="{title}"><meta name="PubDate" content="2026-05-06">
    <h2>{title}</h2><span id="shijian">2026-05-06 09:00:00</span>
    <a href="/beijing/132014/100/125.xlsx">{title}.xlsx</a>""".encode()
    assert article(raw, title, "2026-05-06")[1].date() == date(2026, 5, 6)
    with pytest.raises(ValueError):
        article(raw.replace(b"06 09", b"05 09"), title, "2026-05-06")


E = date(2020, 3, 1)
AT = date(2020, 5, 12)


def balances(end=E, delta=3):
    return {
        add_months(end, -i): (
            add_months(end, 1),
            {"rmb_long_hundredths_yi": 1000 + (delta if not i else 0)},
        )
        for i in range(16)
    }


@pytest.mark.parametrize("delta,side", [(3, 1), (2, 0), (-2, 0), (-3, -1)])
def test_four_half_ticks(delta, side):
    assert local(balances(delta=delta), AT)["sign"] == side


@pytest.mark.parametrize("cut", [date(2023, 1, 1), date(2025, 1, 1), date(2026, 3, 1)])
def test_scope_barrier(cut):
    assert local(balances(cut), add_months(cut, 2))["state"] == "scope_break"
    # The 2025 layout period ends before a full comparable span can accrue.
    expected = "scope_break" if cut == date(2025, 1, 1) else "usable"
    assert (
        local(balances(add_months(cut, 15)), add_months(cut, 17))["state"] == expected
    )


def test_reject_same_day_missing_interior_stale_and_no_fallback():
    series = balances()
    series[E] = (AT, series[E][1])
    assert local(series, AT)["state"] == "stale"
    series = balances()
    del series[add_months(E, -8)]
    assert local(series, AT)["state"] == "incomplete"
    series = balances()
    series[date(2020, 4, 1)] = (date(2020, 5, 11), {"rmb_long_hundredths_yi": 1000})
    assert local(series, AT)["state"] == "rounding"


def test_match_national_endpoint_and_read_no_future_prices_or_outcomes():
    national = {
        add_months(E, i): (date(2020, 5, 1), {"ytd": {"flow_yi": v, "tick_yi": 1}})
        for i, v in ((-12, 9), (0, 1), (1, 100))
    }
    prices = {add_months(E, -i): (AT, {"北京": 99.0}) for i in range(3)}
    ref = {m: (AT, dict.fromkeys(BASKET, 100.0)) for m in prices}
    s = evidence(prices, ref, balances(), national, E, AT)
    assert s["state"] == "ready" and s["national"]["sign"] == -1 and s["spread_pp"] < 0
    w = {
        "origin": str(AT),
        "issued_on": str(AT),
        "target_month": "2020-11",
        "reference_month": "2020-03",
        "cities": {
            c: {"forecast_pct": dict.fromkeys("UFAQ", -1.0)} for c in TRAIN_CITIES
        },
    }
    calls = project(prices, ref, balances(), national, "initial", w)
    for city, cell in calls["cities"].items():
        assert cell["forecast_pct"]["T"] == (0.5 if city == "北京" else -1.0)
    national[E] = (AT, national[E][1])
    assert (
        evidence(prices, ref, balances(), national, E, AT)["state"]
        == "national_unreleased"
    )


@pytest.mark.parametrize(
    "bj,cn,x,flipped",
    [(1, -1, 1, "BTSM"), (1, 1, 1, "SMN"), (1, -1, 0, "TS"), (-1, 1, 1, "N")],
)
def test_controls_and_flat(bj, cn, x, flipped):
    info = {
        "state": "ready",
        "local": {"sign": bj},
        "national": {"sign": cn},
        "spread_pp": x,
    }
    old = dict.fromkeys("UFAQ", -2.0)
    f = decide(old, info)["forecast_pct"]
    assert {k for k, v in f.items() if v == 1} == set(flipped)
    assert set(decide(dict.fromkeys("UFAQ", 0.0), info)["forecast_pct"].values()) == {0}
    assert set(decide(old, {"state": "incomplete"})["forecast_pct"].values()) == {-2}
