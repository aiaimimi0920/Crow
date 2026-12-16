"""The earlier crest rule must not gain access to late or illegible reports."""

import json

import pytest

from scripts.analysis.city_resale_monthly import forecasts, select
from scripts.analysis.run_city_resale_monthly import ROOT, SOURCE, parse


def test_cutoff_and_missing_creation():
    data = {"2021-08": {"cities": {"北京": 1}, "ready": "2021-09-12", "complete": True}}
    t = "2021-09-12"
    assert not select(data, t, t, 1)
    assert select(data, t, "2021-09-13", 1) == {"北京": 1}
    assert not select(data, t, "2021-09-13", 2)
    data["2021-08"]["complete"] = False
    assert not select(data, t, "2021-09-13", 1)
    assert select(data, t, "2021-09-13", 1, relaxed=True) == {"北京": 1}


@pytest.mark.parametrize(
    ("n", "ticks", "yoy"),
    [(1, [1010] * 6 + [1001] * 6, -50), (-1, [990] * 6 + [999] * 6, 100)],
)
def test_extreme_and_monthly_confirmation(n, ticks, yoy):
    r = {"yoy": yoy, "mom": n}
    a = forecasts(n, ticks, 0, r, None, r)
    assert a["B"] == a["M"] == -n / 2
    assert a["C"] == a["H"] == n
    b = forecasts(n, ticks, 0, {**r, "yoy": yoy + n, "mom": -n}, r, None)
    assert b["B"] == n and b["C"] == b["H"] == -n / 2
    assert forecasts(n, ticks, None, r, r, r)["B"] == n


def test_locked_source_and_quarantine():
    reports = json.loads((ROOT / SOURCE).read_bytes())["reports"]
    names = {k for r in reports for k in r.get("rows", {})}
    data, rejected = parse(reports, names)
    assert len(data) == 40 and len(rejected) == 14
    assert data["2021-07"]["cities"]["深圳"] == {"vendor": "万得", "mom": 1, "yoy": -77}
    assert ["2021-08", "扬州"] in rejected and ["2024-03", "深圳"] in rejected
    assert not data["2021-09"]["complete"]
    with pytest.raises(ValueError, match="invalid monthly snapshot"):
        parse(reports + reports, names)
