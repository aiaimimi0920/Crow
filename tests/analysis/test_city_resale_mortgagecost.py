from datetime import date

import pytest

from scripts.analysis.city_resale_mortgagecost import (
    change,
    predict,
    pressure,
    register,
    snapshot,
    totals,
)
from scripts.analysis.city_resale_mortgagecost_source import CSV, metadata_day, url_day


def test_separate_link_clock_and_pdf_zone():
    assert (
        url_day("https://www.pbc.gov.cn/2025100917195573922/index.html") == "2025-10-09"
    )
    assert not url_day("https://www.pbc.gov.cn/c2025100917195573922/index.html")
    assert metadata_day("D:20220211192955+00'00'") == "2022-02-12"
    cal = register(CSV.read_bytes())
    strict, loose = [
        snapshot(cal, "2015-08-12", "2015-08-12", k) for k in ("strict", "relaxed")
    ]
    assert strict["quarter"] == "2015Q1" and loose["quarter"] == "2015Q2"
    assert loose["bp"] == 553
    assert len(cal) == 63


def test_no_backfill_or_same_day_and_five_month_expiry():
    cal = register(CSV.read_bytes())
    issue = "2014-05-06"
    assert snapshot(cal, issue, issue, "strict")["quarter"] == "2013Q4"
    assert snapshot(cal, issue, "2014-05-07", "strict")["quarter"] == "2014Q1"
    cal.pop(date(2013, 12, 1))
    assert snapshot(cal, issue, "2014-05-07", "strict")["prior"] is None
    assert snapshot(cal, issue, issue, "strict") is None
    assert snapshot(cal, "2014-09-12", "2014-09-12", "strict")["quarter"] == "2014Q2"


def test_rounding_and_action_scope():
    q = {"bp": 452, "prior": {"bp": 451}, "year": {"bp": 455}}
    assert change(q, "prior") == 0
    p = predict(1, -0.5, q, q)
    assert p["M"] == p["A"] == p["R"] == 1 and p["C"] == -0.5
    q["bp"] = 449
    p = predict(-1, -1, q, q)
    assert p["R"] == 0.5 and p["M"] == -1
    p = predict(-1, 0.5, q, None)
    assert p["A"] == p["M"] == 0.5 and p["V"] == -1
    with pytest.raises(ValueError, match="unknown"):
        predict(1, -1, None, None)


def test_omit_both_uses_of_a_report_and_keep_full_mae_denominator():
    rows = [
        {
            "city": "x",
            "origin": t,
            "forecast_pct": {"L": 1, "P": -0.5, "M": -0.5},
            "forecast_sign": {"L": 1, "P": -1, "M": -1},
            "observed_pct": -1,
            "observed_sign": -1,
            "evidence": {"local": 0, "total": {"through": 1}},
            "strict": {"quarter": a, "prior": {"quarter": b}},
        }
        for t, a, b in (("2020-09-12", "Q2", "Q1"), ("2020-12-12", "Q3", "Q2"))
    ]
    assert pressure(rows)["without_report"] == 0
    assert totals(rows, "M", 12)["mae_delta_all_pp"] == -0.25
