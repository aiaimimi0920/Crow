from datetime import date

import pytest

from scripts.analysis.city_resale_mortstock import predict, select
from scripts.analysis.city_resale_mortstock_source import extract, strict_day
from scripts.analysis.run_city_resale_mortstock import exposure


def test_purchase_and_unqualified_growth_do_not_count():
    text = "个人住房贷款余额为18万亿元，同比增长38.1%"
    for bad in [text.replace("住房", "购房"), text.replace("余额", ""), text + text]:
        with pytest.raises(ValueError):
            extract("2016Q4", [bad])
    pages = [""] * 46 + ["个人住房贷款余额38.9万亿元，同比增长", "420.3%；"]
    row = extract("2023Q1", pages)
    assert (row["pct"], row["page"]) == ("0.3", "47-48")
    pages[-1] = "410.3%；"
    with pytest.raises(ValueError):
        extract("2023Q1", pages)


def test_late_url_and_month_age():
    day = strict_day(
        {
            "url": "https://www.pbc.gov.cn/goutongjiaoliu/113456/113469/2025092212554296225/index.html",
            "published": "2024-08-30",
            "retrieved": "2026-12-15",
        }
    )
    assert day == "2025-09-22"
    series = {
        date(2024, 6, 1): {
            "quarter": "2024Q2",
            "strict": day,
            "relaxed": "2024-08-30",
            "pct": "-2.1",
            "income": "5.4",
        }
    }
    assert select(series, "2024-09-12", "2024-09-12", "strict") is None
    assert select(series, "2024-08-12", "2024-08-30", "relaxed") is None
    assert select(series, "2024-10-12", "2024-10-12", "relaxed")["negative"]
    assert select(series, "2024-11-12", "2024-11-12", "relaxed") is None


def test_touching_bounds_not_weak():
    row = {"quarter": "2023Q1", "pct": "5.0", "income": "5.1", "strict": "2023-05-10"}
    series = {date(2023, 3, 1): row}
    assert not select(series, "2023-06-12", "2023-06-12", "strict")["weak"]
    row["income"] = "5.2"
    assert select(series, "2023-06-12", "2023-06-12", "strict")["weak"]
    row["pct"] = "5"
    assert not select(series, "2023-06-12", "2023-06-12", "strict")["weak"]


def test_weak_credit_needs_negative_annual_upper_bound():
    weak = {"weak": True, "negative": False}
    assert predict(2, [999] * 12, weak, None)[0] == {
        "P": -1,
        "W": -1,
        "A": -1,
        "Z": 2,
        "H": 2,
    }
    assert predict(2, [999] + [1000] * 11, weak, weak)[0]["P"] == 2
    assert predict(2, [999] * 12, None, weak)[0] == {
        "P": 2,
        "W": 2,
        "A": 2,
        "Z": 2,
        "H": -1,
    }
    for l, t in [(0, [999] * 12), (-2, [999] * 12), (2, None)]:
        assert set(predict(l, t, weak, weak)[0].values()) == {l}
    with pytest.raises(ValueError):
        predict(2, [999] * 11, weak, weak)


def test_one_national_release_is_one_shock():
    cell = {
        "forecast_sign": {"P": -1, "L": 1},
        "eligible": True,
        "annual_down": True,
        "observed_sign": -1,
    }
    w = {
        "report": {"quarter": "2023Q1", "weak": True},
        "cities": {"甲": cell, "乙": cell},
    }
    assert exposure([w, w])["without_report"] == 0
