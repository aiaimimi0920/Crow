"""Synthetic-only checks of direction replay, coverage denominators and clocks."""

from copy import deepcopy
from dataclasses import replace
from datetime import date
from math import expm1, log

import pytest

from scripts.analysis.city_direction import (
    BASE,
    CANDIDATE,
    POLICIES,
    direction,
    estimates,
    reconcile,
    records,
    segment,
    windows,
)
from scripts.analysis.city_direction_metrics import selection, summarize
from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin
from scripts.analysis.run_city_direction import sensitivity
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

DAY = date(2026, 12, 12)


def series(n=19):
    data = []
    for i in range(n):
        month = add_months(date(2011, 6, 1), i)
        pub = add_months(month, 1).replace(day=16)
        data.append(
            Bulletin(
                Release(
                    month,
                    pub,
                    dict(zip(TRAIN_CITIES, (102, 99, 103, 101), strict=True)),
                    True,
                ),
                pub,
            )
        )
    return data


def test_forecast_uses_peer_median_excluding_own_city_and_log_compounding():
    w = windows(series(), DAY, "retrieval", 12)[0]
    c = w["cities"]["北京"]
    assert c["peer_speed"] == pytest.approx(log(1.01))
    assert c["forecast_pct"][CANDIDATE] == pytest.approx(
        100 * ((1.02 * 1.01) ** 1.5 - 1)
    )
    assert c["forecast_pct"][BASE] == pytest.approx(100 * (1.02**3 - 1))
    assert c["observed_pct"] == pytest.approx(100 * (1.02**6 - 1))
    assert w["last_observation"] == "2011-11" and w["target_month"] == "2012-07"
    assert direction(1e-10) == direction(-1e-10) == 0
    assert direction(-1.1e-10) == -1


def test_unseen_bridge_or_outcomes_cannot_influence_any_prediction():
    rows = series()
    altered = [
        v
        if i < 6
        else replace(
            v, release=replace(v.release, indices=dict.fromkeys(TRAIN_CITIES, 95))
        )
        for i, v in enumerate(rows)
    ]
    a, b = [windows(z, DAY, "retrieval", 12)[0] for z in (rows, altered)]
    for city, v in a["cities"].items():
        other = b["cities"][city]
        assert v["forecast_pct"] == other["forecast_pct"]
        assert v["observed_pct"] != other["observed_pct"]
    assert windows(rows, DAY, "retrieval", None)[0]["last_observation"] == "2011-12"


def test_retrieval_never_uses_publication_dates_or_forward_labels():
    rows = [replace(b, release=replace(b.release, available=DAY)) for b in series()]
    strict = summarize(windows(rows, DAY, "retrieval", 12))
    assert strict["origin_counts"] == {"no_index_visible": 6}
    assert strict["overall"]["scores"][CANDIDATE]["hit_rate"] is None
    assert summarize(windows(rows, DAY, "publication_proxy", 12))["overall"]["n"] == 24
    with pytest.raises(ValueError, match="actual retrieval"):
        windows(rows, DAY, "publication_proxy", 12, forward=True)
    available = series()
    w = windows(available, date(2012, 4, 12), "retrieval", 12, forward=True)[0]
    assert w["status"] == "target_unavailable"
    assert all(c["observed_sign"] is None for c in w["cities"].values())
    assert summarize([w])["overall"]["n"] == 0


def test_timezone_dates_and_calendar_gap():
    first = {
        "observation_month": "2011-06",
        "city_indices": dict.fromkeys(TRAIN_CITIES, 100),
        "published_at": "2011-07-17T17:00:00+00:00",
        "input_available_at": "2011-07-18T18:00:00+00:00",
    }
    r = records([first], DAY)[0]
    assert r.published == date(2011, 7, 18) and r.release.available == date(2011, 7, 19)
    for wrong in ("2011-07-18T18:00:00", "2026-12-12T18:00:00+00:00"):
        with pytest.raises(ValueError):
            records([{**first, "input_available_at": wrong}], DAY)
    with pytest.raises(ValueError, match="nonconsecutive"):
        records([first, first], DAY)


def cell(base, model, y):
    preds = {**dict.fromkeys(POLICIES, base), CANDIDATE: model}
    return {
        "forecast_pct": preds,
        "forecast_sign": {k: direction(x) for k, x in preds.items()},
        "observed_pct": y,
        "observed_sign": direction(y),
    }


def sample():
    values = [cell(0, 0.2, 0.3), cell(-1, 1, 1), cell(1, -1, 1), cell(0, 0, 0)]
    return {
        "status": "paired",
        "origin": "2012-01-12",
        "cities": dict(zip(TRAIN_CITIES, values, strict=True)),
    }


def test_no_free_hit_from_abstention_and_common_calls_are_paired():
    s = summarize([sample()])
    o = s["overall"]
    assert o["n"] == 4 and o["gained"] == 2 and o["lost"] == 1 and o["both_hits"] == 1
    assert o["scores"][BASE]["coverage"] == 0.5
    assert o["scores"][CANDIDATE]["coverage"] == 0.75
    assert o["scores"][BASE]["hits"] == 2 and o["scores"][CANDIDATE]["hits"] == 3
    assert o["scores"][BASE]["balanced"] is None
    assert o["scores"][CANDIDATE]["up_recall"] == pytest.approx(2 / 3)
    assert s["common_calls"]["n"] == 2 and s["common_calls"]["net"] == 0
    assert s["guard_flat"]["net"] == 1 and s["guard_calls"]["net"] == 0
    assert s["flips_vs_median"]["n"] == 2
    assert s["large_move"]["n"] == 2 and o["flat_actual"] == 1


def test_balanced_recall_and_full_denominators():
    w = sample()
    w["cities"]["宜昌"] = cell(-1, -1, -1)
    o = summarize([w])["overall"]
    assert o["always_up_hits"] == 3 and o["always_down_hits"] == 1
    assert o["scores"][BASE]["balanced"] == pytest.approx((1 / 3 + 1) / 2)
    assert o["scores"][CANDIDATE]["balanced"] == pytest.approx((2 / 3 + 1) / 2)
    assert o["hit_delta_pp"] == 25
    assert o["scores"][CANDIDATE]["mae_pp"] == pytest.approx((0.1 + 2) / 4)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        ("2012-06-30", "early"),
        ("2012-07-12", "bridge"),
        ("2013-07-31", "bridge"),
        ("2013-08-12", "reviewed"),
    ],
)
def test_calendar_segments(day, expected):
    assert segment({"origin": day}) == expected


def test_reconcile_requires_identical_target_timeline_and_baseline():
    ws = windows(series(), DAY, "retrieval", 12)
    old = deepcopy(ws)
    for w in old:
        for c in w["cities"].values():
            c["cumulative_pct"] = {BASE: [c["forecast_pct"][BASE]]}
    reconcile(ws, old)
    with pytest.raises(ValueError, match="schedule"):
        reconcile(ws, old[:-1])
    old[-1]["cities"]["武汉"]["observed_pct"] += 0.1
    with pytest.raises(ValueError, match="target"):
        reconcile(ws, old)


def test_refuse_gaps_and_mixed_visibility_in_block_sensitivity():
    ws = windows(series(39), DAY, "retrieval", 12)
    with pytest.raises(ValueError, match="nonconsecutive"):
        sensitivity(ws[:3] + ws[4:])
    ws[0]["status"] = "target_unavailable"
    with pytest.raises(ValueError, match="complete"):
        sensitivity(ws)


def test_selection_rejects_empty_period_or_gain_only_from_flat_rows():
    w = sample()
    for i, k in enumerate(TRAIN_CITIES):
        s = (-1) ** i
        w["cities"][k] = cell(-s, s, s)
    g = summarize([w])
    panels = {
        "day_12": {"reviewed": g, "early": g, "bridge": g},
        "month_end": {"reviewed": g},
    }
    assert selection(panels)["eligible_for_forward_comparison"]
    panels["day_12"]["early"] = summarize([])
    assert not selection(panels)["eligible_for_forward_comparison"]
    panels["day_12"]["early"] = g
    g["common_calls"]["net"] = 0
    assert not selection(panels)["checks"]["common_calls"]


def test_arithmetic_does_not_mix_percentage_and_log_speeds():
    v = estimates(0, 0.01, 0.02, -0.01)
    assert v[CANDIDATE] == pytest.approx(100 * expm1(0.015))
    assert v[BASE] == 0 and v["median"] > 0 and v["peer"] < 0
