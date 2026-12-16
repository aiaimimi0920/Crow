import pytest

from scripts.analysis.city_revision_newhome_source import CSV, decode, select
from scripts.analysis.run_city_revision_newhome import decide, recent


def test_missing_reprint_and_actual_release_day() -> None:
    cal = decode(CSV.read_bytes())
    assert len(cal) == 17 and all(len(row[1]) == 35 for row in cal.values())
    assert "2011-08" not in cal and "2012-02" not in cal
    at = cal["2012-03"][0]
    assert recent(cal, "无锡", "2012-03", at)[1] is None
    with pytest.raises(ValueError, match="unpublished"):
        recent(cal, "无锡", "2012-03", "2012-03-01")
    with pytest.raises(ValueError, match="duplicate"):
        select([["北京", "101", "102", "103", "北京", "100", "99", "98"]], False)


def test_only_cancel_with_available_required_months() -> None:
    c = {"forecast_pct": {"N": 1.0, "I": -2.0, "M": -2.0}}
    r = decide(c, [998, 998, 1001])["forecast_pct"]
    assert r["B"] == 1 and r["A"] == -2 and r["W"] == 1
    r = decide(c, [None, 1002, 1000])["forecast_pct"]
    assert r["B"] == -2 and r["A"] == r["W"] == 1
    assert decide(c, [998, 998, None])["forecast_pct"]["B"] == 1
    assert decide(c, [1001, 999, 1000])["forecast_pct"]["W"] == -2
    with pytest.raises(ValueError, match="ineligible"):
        decide({"forecast_pct": {"N": -1, "M": 1, "I": 1}}, [1000] * 3)
