from datetime import date

import pytest

from scripts.analysis.city_beijing_season import evidence
from scripts.analysis.run_city_beijing_recovery import SOURCES, calendar, project


def test_recovery_delayed_recap_and_source_boundaries():
    raw = SOURCES.read_bytes()
    signed = calendar(raw, "signed", actual=False)
    before = evidence(signed, date(2015, 1, 19))
    assert "2014-12" not in before["ranges"]
    after = evidence(signed, date(2015, 1, 20))
    assert after["ranges"]["2014-12"] == [14671, 14671]
    assert after["ranges"]["2014-10"] == [8845, 8923]
    assert "2013-10" not in before["ranges"]
    assert evidence(calendar(raw, "stress", actual=False), date(2015, 1, 12))["ranges"][
        "2014-10"
    ] == [8845, 8945]
    assert not evidence(calendar(raw, "stress", actual=True), date(2015, 1, 12))[
        "ranges"
    ]


def test_no_modern_absolute_threshold_or_nonlocal_change():
    w = {
        "origin": "2015-03-12",
        "issued_on": "2015-03-12",
        "reference_month": "2015-01",
        "target_month": "2015-09",
        "cities": {
            name: {"forecast_pct": dict.fromkeys("UFAQ", -1), "speed": 1}
            for name in ("北京", "武汉")
        },
    }
    out = project(calendar(SOURCES.read_bytes(), "signed", actual=False), w)
    assert "level" not in out["volume"]
    assert out["cities"]["北京"]["forecast_pct"]["B"] == 0.5
    assert out["cities"]["武汉"]["forecast_pct"]["B"] == -1
    assert "N" not in out["cities"]["北京"]["forecast_sign"]


def test_incomplete_or_impossible_citation():
    raw = SOURCES.read_bytes()
    with pytest.raises(ValueError, match="invalid recovery"):
        calendar(raw.replace(b"2015-01-19", b"2014-12-30"), "signed", actual=False)
    with pytest.raises(ValueError, match="incomplete"):
        calendar(b"\n".join(raw.splitlines()[:-2]), "traded", actual=False)
