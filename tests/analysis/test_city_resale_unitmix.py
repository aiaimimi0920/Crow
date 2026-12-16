import csv
from datetime import date
from fractions import Fraction as Q

import pytest

from scripts.analysis.city_resale_unitmix import (
    AREA,
    checked_areas,
    decompose,
    flags,
    gz_rows,
    signal,
    wh_rows,
)
from scripts.analysis.run_city_resale_unitmix import audit
from src.analysis.six_month.__main__ import ROOT


def row(left, right, x, y, tick=1):
    return {
        "values": {"a": (left, x * left), "b": (right, y * right)},
        "days": 30,
        "total": left * x + right * y,
        "tick": Q(tick),
    }


def test_moving_to_larger_district_is_not_local_growth():
    a = row(30, 10, 70, 130)
    b = row(15, 35, 69, 129)
    z = decompose([a, a, b, b])
    assert z["delta_m2"] == [26, -1, 27]
    assert flags(z, -1) == "VRMD"
    assert flags(z, 1) == flags(z, 0) == ""


def test_disjoint_intervals_and_strict_majority():
    a = row(1, 1, 80, 120)
    b = row(2, 2, 81, 121)
    z = decompose([a, a, b, b])
    assert z["larger"] == 2
    assert flags(z, -1) == "PVRW"
    assert flags({**z, "larger": 1}, -1) == "VRW"
    assert flags({**z, "V": 0}, -1) == ""
    assert flags({"state": "stale"}, 1) == ""
    assert decompose([a, a, row(1, 1, 81, 121), row(1, 1, 81, 121)])["W"] == 0


def test_pooled_day_counts_not_sum_of_monthly_rates():
    a = row(5, 5, 80, 120)
    b = {**row(6, 6, 85, 125), "days": 38}
    assert decompose([a, a, b, b])["V"] == -1
    assert decompose([b, b, a, a])["V"] == 1


def test_area_source_checks_both_tables():
    rows = list(csv.DictReader((ROOT / AREA).read_text(encoding="utf-8").splitlines()))
    assert checked_areas(rows)[date(2025, 2, 1)][:3] == [5036, 333, 563]
    rows[1]["累计越秀"] = "100"
    with pytest.raises(ValueError, match="reconciliation"):
        checked_areas(rows)


def test_missing_image_is_not_an_invitation_to_reuse_february():
    b = gz_rows({"sources": {}})
    t = date(2026, 4, 1)
    assert signal(b, t, date(2026, 4, 9))["state"] == "scope"
    assert signal(b, t, date(2026, 4, 10))["state"] == "missing_area"
    assert signal(b, date(2022, 2, 1), date(2022, 2, 28))["state"] == "overlap"


def test_wh_link_date_and_quarantine():
    b = wh_rows({"sources": {}, "inputs": {}, "code_sha256": {}})
    assert b[date(2017, 9, 1)]["by"] == date(2020, 1, 9)
    assert signal(b, date(2018, 4, 1), date(2018, 4, 12))["state"] == "absent"
    assert signal(b, date(2023, 8, 1), date(2023, 8, 20))["state"] == "quarantine"
    assert signal(b, date(2025, 7, 1), date(2025, 7, 25))["state"] == "scope"


def test_no_gap_or_same_day_reuse():
    b = gz_rows({"sources": {}})
    t = date(2025, 7, 1)
    day = date(2025, 7, 31)
    assert signal(b, t, day)["state"] == "ok"
    b[date(2025, 4, 1)]["by"] = day
    assert signal(b, t, day)["state"] == "gap"


def test_no_opportunities_without_data():
    assert audit([], "广州")["opportunities"] == 0
