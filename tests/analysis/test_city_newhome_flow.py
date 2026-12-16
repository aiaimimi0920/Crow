from datetime import date

import pytest

from scripts.analysis.run_city_newhome_flow import NEW, SOURCE, decide, load, visible


def test_newhome_edition_and_no_backfill():
    data = NEW.read_bytes()
    reports = load(SOURCE.read_bytes(), data)
    assert len(reports) == 41
    assert visible(reports, date(2022, 7, 12), "public")["武汉"]["week"] == -68
    assert not visible(reports, date(2022, 7, 11), "public")
    assert not visible(reports, date(2022, 7, 12), "taken")
    assert not visible(reports, date(2022, 2, 12), "public")
    with pytest.raises(ValueError, match="edition"):
        load(SOURCE.read_bytes(), data.replace(b"AP20220110", b"AP20220111"))


def test_two_month_strength_and_earlier_decision_protection():
    c = {"forecast_pct": dict.fromkeys("UQTDZB", -2)}
    ticks = [1001] * 6 + [998] * 6
    now = {"week": 11, "month": 9, "year": -10}
    old = {"week": 10, "month": 10, "year": 5}

    def calls(last):
        result = decide(c, now, last, ticks)
        return [result["forecast_pct"][k] for k in "BMNX"]

    assert calls(None) == [-2] * 4
    assert calls(old) == [1, -2, 1, -2]
    now["week"] = 10
    assert calls(old) == [-2, -2, 1, -2]
    c["forecast_pct"]["B"] = 1
    assert calls(old) == [1] * 4
