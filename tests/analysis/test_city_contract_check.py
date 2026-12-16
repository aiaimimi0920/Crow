from datetime import date

import pytest

from scripts.analysis.run_city_contract_check import (
    decide,
    shortlist,
    strength,
    working_days,
)


def test_calendar_handles_adjustments_across_year_and_festival():
    assert working_days(date(2025, 1, 1), "2025-02-12") == 19
    assert working_days(date(2025, 2, 1), "2025-03-12") == 19
    assert working_days(date(2026, 2, 1), "2026-03-12") == 16
    with pytest.raises(ValueError, match="calendar"):
        working_days(date(2026, 2, 1), "2026-02-12")


def test_six_complete_months_cutoff_interval_and_normalization():
    rows = {
        f"2025-{i:02}": [{"public_by_day": "2025-07-11", "units": 100}]
        for i in range(1, 7)
    }

    def compare(direct=False):
        return strength(rows, "2025-07-12", direct=direct)

    assert compare() == {
        "before": [300, 300, 59],
        "after": [300, 300, 61],
        "raw": 0,
        "normalized": -1,
    }
    rows["2025-06"].append({"public_by_day": "2025-07-11", "units": 120})
    assert compare()["normalized"] == 0
    rows["2025-06"][0]["public_by_day"] = "2025-07-12"
    assert compare()["normalized"] == 1
    rows["2025-06"][1]["verification"] = "indexed"
    assert compare(True) is None
    del rows["2025-02"]
    assert compare() is None


def test_full_list_before_local_confirmation_and_shared_guard():
    cs = {
        k: {"forecast_sign": {"X": -1}, "pressure": {"g_votes": j, "l_votes": 1}}
        for j, k in enumerate("甲乙丙丁")
    }
    assert shortlist(cs) == ["丁"]
    f = dict.fromkeys("UQTDZB", -2)
    q = {"normalized": 1, "raw": -1}
    outside = decide(f, True, None, None, city="无锡")
    assert outside["alert"] and outside["forecast_pct"]["N"] == -2
    assert decide(f, True, q, None, city="深圳")["alternatives"] == {
        "raw": -2,
        "direct": -2,
    }
    assert decide(f, True, q, q, city="北京")["forecast_pct"]["B"] == 1
    assert decide(f, True, None, None, city="北京")["forecast_pct"]["B"] == -2
    assert decide(f, True, None, None, city="北京")["forecast_pct"]["N"] == 1
    assert decide(f, False, q, q, city="深圳")["forecast_pct"]["B"] == -2
    f["D"] = -1
    assert decide(f, True, q, q, city="深圳")["forecast_pct"]["B"] == -2
    assert decide(f, True, q, q, city="深圳")["alternatives"]["direct"] == -2
