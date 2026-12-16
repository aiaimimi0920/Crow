"""Unemployment clocks, survey labels and local price guards."""

import pytest

from scripts.analysis.city_labor_source import check_columns, rates
from scripts.analysis.city_resale_labor import local, signal, timing


def test_monthly_only_and_both_copies():
    body = "2月份，全国城镇调查失业率为5.1%，本地户籍劳动力调查失业率为5.3%；外来户籍劳动力调查失业率为5.0%，其中外来农业户籍劳动力调查失业率为4.6%。31个大城市城镇调查失业率为5.2%。"
    val = rates(body * 2, "2024-02")
    assert val == {"N": "5.1", "H": "5.3", "M": "5.0", "L": "5.2"}
    for other in (
        body.replace("5.2", "5.4"),
        body.replace("2月份", "12月份"),
        body.replace("外来户籍", "外来农业户籍"),
    ):
        with pytest.raises(ValueError, match="duplicates"):
            rates(body + other, "2024-02")
    table = [
        ["指标", "2月", "1-2月"],
        ["七、全国城镇调查失业率（%）", "5.1", "5.5"],
        ["31个大城市城镇调查失业率", "5.2", "5.7"],
    ]
    check_columns([("", table)] * 2, "2024-02", val)
    table[1][1] = "5.5"
    with pytest.raises(ValueError, match="monthly columns"):
        check_columns([("", table)] * 2, "2024-02", val)


def test_release_exclusion_no_fallback_or_backfill():
    def row(d, n):
        return {"archive": d, "large": n, "migrant": n}

    book = {
        "2024-02": row("2024-03-21", 1),
        "2025-02": row("2025-03-17", 0),
        "2025-03": row("2025-04-16", -1),
    }
    t = "2025-04-12"
    assert signal(book, t, "2025-04-16", "archive")["actions"] == "PBCD"
    assert signal(book, t, "2025-04-17", "archive") is None
    assert signal(book, "2025-06-12", "2025-06-12", "archive") is None
    book["2024-02"]["migrant"] = 0
    assert signal(book, t, t, "archive")["actions"] == "BC"


def test_no_lookahead_in_price_trigger():
    assert local([998, 998, 998, 998, 999, 1001])
    assert not local([998, 998, 998, 999, 999, 1000])
    assert not local([999, 999, 1001] * 2)


def test_equal_month_counterfactual_includes_empty_dates():
    dates = {
        "2024-04": {"actions": "PB"},
        "2024-05": {"actions": "B"},
        "2025-01": {"actions": "B"},
    }
    items = [
        {"origin": t, "net": 1, "actions": dates[t]["actions"]}
        for t in ("2024-04", "2024-04", "2025-01")
    ]
    result = timing(dates, items)
    assert result["P"] == {"selected": 1, "used": 1, "net": 2, "expectation": 1}
    assert result["oracle"] == 3
