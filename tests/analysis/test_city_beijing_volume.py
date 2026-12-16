from datetime import date

import pytest

from scripts.analysis.city_beijing_volume import (
    CITY,
    calendar,
    forecast,
    project,
    score,
    signal,
)
from scripts.analysis.run_city_beijing_volume import (
    SOURCES,
    SOURCES_SHA,
    decision,
    local,
)
from scripts.analysis.run_city_regime import _verified
from src.analysis.six_month.contracts import TRAIN_CITIES

HEADER = b"observation_month,public_by_day,units,attribution,url\n"
ROW = b"2024-05,2024-06-11,15000,market,https://example.org/a\n"


def values(a=-2):
    return {"initial": a, "pivot": a, "vote": a, "union": a, "recency": a}


def window():
    return {
        "origin": "2024-06-12",
        "issued_on": "2024-06-12",
        "last_observation": "2024-04",
        "target_month": "2024-12",
        "cities": {k: {"forecast_pct": values()} for k in TRAIN_CITIES},
    }


@pytest.mark.parametrize(
    ("units", "side"),
    [(11999, "low"), (12000, "middle"), (14999, "middle"), (15000, "high")],
)
def test_exact_boundaries_and_no_stale_or_same_day_volume(units, side):
    raw = HEADER + ROW.replace(b"15000", str(units).encode())
    cal = calendar(raw, "publication_proxy")
    assert signal(cal, date(2024, 6, 11)) == {"status": "unavailable"}
    assert signal(cal, date(2024, 6, 12))["status"] == side
    assert signal(cal, date(2024, 7, 1)) == {"status": "unavailable"}
    assert signal(calendar(raw, "retrieval"), date(2024, 6, 12)) == {
        "status": "unavailable"
    }


def test_disagreement_does_not_leak_back_into_initial_or_move_across_cities():
    other = b"2024-05,2024-06-12,11999,bureau_cited,https://example.org/b\n"
    cal = calendar(HEADER + ROW + other, "publication_proxy")
    w = window()
    result = project(w, "initial", cal)
    assert result == project(w, "initial", calendar(HEADER + ROW, "publication_proxy"))
    assert result["signal"]["sources"] == ["https://example.org/a"]
    for k, c in result["cities"].items():
        assert c["forecast_pct"]["candidate"] == (1 if k == CITY else -2)
        assert "observed_sign" not in c
    w.update(issued_on="2024-06-16", last_observation="2024-05")
    revision = project(w, "revision", cal)
    assert revision["signal"]["status"] == "conflict"
    assert revision["signal"]["units"] is None
    assert revision["cities"][CITY]["forecast_pct"]["candidate"] == -2
    agreed = calendar(
        HEADER + ROW + other.replace(b"11999", b"16000"), "publication_proxy"
    )
    assert signal(agreed, date(2024, 6, 16))["units"] == 16000


def test_apply_to_union_not_the_original_baseline_or_a_flat():
    assert forecast(values(0), "low")["forecast_sign"]["candidate"] == 0
    assert forecast(values(2), "low")["forecast_pct"]["candidate"] == -1
    assert forecast(values(), "low")["forecast_pct"]["candidate"] == -2
    flipped = {**values(), "pivot": 1, "union": 1}
    assert forecast(flipped, "low")["forecast_pct"]["candidate"] == -0.5
    with pytest.raises(ValueError, match="union"):
        forecast({**values(), "union": 1}, "low")


def test_truth_is_attached_only_after_prediction_and_maturity():
    w = window()
    before = project(w, "initial", {})
    for c in w["cities"].values():
        c.update(observed_pct=1, observed_sign=1)
    w.update(label_ready="2024-12-31")
    with pytest.raises(ValueError, match="mature"):
        score(w, "initial", {})
    w.update(label_ready="2025-01-17")
    assert project(w, "initial", {}) == before
    assert score(w, "initial", {})["cities"][CITY]["observed_sign"] == 1
    w["last_observation"] = "2024-05"
    with pytest.raises(ValueError, match="calendar"):
        project(w, "initial", {})
    with pytest.raises(ValueError, match="calendar"):
        local([w])


@pytest.mark.parametrize(
    "raw",
    [
        HEADER + ROW * 2,
        HEADER + ROW.replace(b"2024-05", b"2024-04"),
        HEADER + ROW.replace(b"15000", b"15000.0"),
        HEADER + ROW.replace(b"market", b"unsourced"),
        HEADER + ROW.replace(b"https:", b"file:"),
        HEADER.replace(b"units", b"total") + ROW,
    ],
)
def test_reject_invalid_evidence(raw):
    with pytest.raises(ValueError):
        calendar(raw, "publication_proxy")


def test_frozen_sources_include_late_and_conflicting_numbers():
    cal = calendar(_verified(SOURCES, SOURCES_SHA), "publication_proxy")
    assert len(cal) == 58
    assert sum(map(len, cal.values())) == 62
    assert signal(cal, date(2021, 9, 12)) == {"status": "unavailable"}
    assert signal(cal, date(2021, 9, 14))["units"] == 15942
    april = signal(cal, date(2026, 4, 12))
    assert april["different_counts"] and april["status"] == "high"


def test_positive_hits_alone_are_not_a_pass():
    baseline = {"hits": 5, "balanced": 0.5, "directional_n": 10}
    o = {
        "n": 10,
        **{k: baseline.copy() for k in values()},
        "candidate": {**baseline, "hits": 6, "balanced": 0.6},
        "against": {k: {"net": 1, "mae_delta_pp": 0.0} for k in values()},
    }
    main = {
        "overall": o,
        "exclude_year": {"2023": 0},
        "by_truth": {"1": {"n": 6, "net": 1}, "-1": {"n": 4, "net": 0}},
        "intervals": {b: {"hit_delta_pp": [0, 2]} for b in (12, 24)},
    }
    panel = {"beijing": main, "all": main, "recent": main}
    result = decision({"initial": panel, "revision": panel})
    assert not result["candidate_passed"]
    assert [k for k, v in result["checks"].items() if not v] == ["positive_blocks"]
