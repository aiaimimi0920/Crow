from datetime import date

import pytest

from scripts.analysis.city_volume_chain import chains, corroborate, decide, independent
from scripts.analysis.city_weekly_turnover import calendar
from scripts.analysis.run_city_volume_chain import OTHER, SOURCE, TABLE


@pytest.mark.parametrize("side", [-1, 1])
def test_two_fortnights_strict_thresholds_and_shared_support(side):
    c: dict = {
        "volume": {"year": side * 5},
        "previous_week": None,
        "forecast_pct": {**dict.fromkeys("UQTD", side * 2), "B": side * 2},
    }
    ticks = [1000] * 6 + [1000 + side] * 6

    def pct(a):
        return decide(c, ticks, [-side * i for i in a])["forecast_pct"]

    assert pct([11, -1, 5, 5])["B"] == side * 2
    assert pct([11, -1, 5, 5])["N"] == -side
    assert pct([12, -1, 5, 5])["B"] == -side
    assert pct([12, -1, 5, 5])["M"] == side * 2
    assert pct([12, -1, 5, 5])["X"] == side * 2
    assert pct([20, -20, 20, 20])["B"] == side * 2
    assert pct([8, 8, 7, 9])["C"] == side * 2
    c["previous_week"] = -10 * side
    c["forecast_pct"]["B"] = -side
    assert pct([8, 8, 7, 9])["X"] == -side
    assert pct([8, 8, 7, 9])["C"] == -side
    assert decide(c, [], None)["forecast_pct"]["H"] == side * 2


def test_reject_late_week_and_vendor_change_without_replacing_anchor():
    anchors = calendar(SOURCE.read_bytes())
    raw = TABLE.read_bytes()
    ready = chains(raw, anchors)
    assert len(ready) == 23
    month = "2024-08"
    k = anchors[month]["code"]
    before = ready[k]["reports"][1].encode()
    for column, value in [(5, b"2024-08-12"), (7, b"ifind"), (8, b"2024-07-25")]:
        line = next(l for l in raw.splitlines() if before in l)
        fields = line.split(b",")
        fields[column] = value
        assert k not in chains(raw.replace(line, b",".join(fields)), anchors)


def test_other_publisher_no_same_day_or_gapped_confirmation():
    obs = independent(OTHER.read_bytes())
    assert corroborate(obs, "北京", date(2024, 7, 12))["status"] == "confirmed"
    assert corroborate(obs, "北京", date(2024, 8, 12))["status"] == "gap"
    assert corroborate(obs, "成都", date(2024, 9, 12))["ends"] == ["2024-08-25"]
