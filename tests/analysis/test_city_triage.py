from datetime import date
from itertools import product

import numpy as np
import pytest

from scripts.analysis.city_triage import pair, replay, select, signal
from scripts.analysis.city_triage_metrics import costs, decision, monthly, summary
from src.analysis.six_month.contracts import add_months


def example(u, alert, truth):
    return {
        "forecast_pct": {"union": u},
        "forecast_sign": {"union": int(u > 0) - int(u < 0)},
        "warning": alert,
        "observed_pct": truth,
    }


def windows(i=0):
    month = add_months(date(2013, 5, 1), i)
    common = {
        "origin": str(month.replace(day=12)),
        "label_ready": str(add_months(month, 7).replace(day=16)),
        "target_month": str(add_months(month, 6))[:7],
    }
    return (
        {
            **common,
            "issued_on": common["origin"],
            "last_observation": str(add_months(month, -2))[:7],
            "cities": {"a": example(0.1, False, -1), "b": example(1, None, 1)},
        },
        {
            **common,
            "issued_on": str(month.replace(day=18)),
            "last_observation": str(add_months(month, -1))[:7],
            "cities": {"a": example(-0.2, False, -1), "b": example(-1, True, 1)},
        },
    )


@pytest.mark.parametrize(
    ("u", "alert", "expected"),
    [
        (0.0, None, "small"),
        (-0.29999, True, "small"),
        (-0.3, True, "alert"),
        (0.3, False, "quiet"),
        (-0.5, None, "unknown"),
    ],
)
def test_initial_only_strata(u, alert, expected):
    assert select(u, alert) == expected


def test_release_delay_revision_warning_sign_and_truth_cannot_select_review():
    a, b = windows()
    before = pair(a, b, ("a", "b"), False)
    b["issued_on"] = "2013-05-30"
    b["cities"]["a"] = example(2, True, 1)
    b["cities"]["b"] = example(0, None, -1)
    a["cities"]["a"]["observed_pct"] = 1
    a["cities"]["b"]["observed_pct"] = -1
    after = pair(a, b, ("a", "b"), False)
    for row in (before, after):
        x, y = row["cities"].values()
        assert x["review"] and not y["review"]
        assert y["forecast_pct"]["triage"] == 1
        assert x["forecast_pct"]["triage"] == x["forecast_pct"]["revision"]
    assert after["delay_days"] == 18


def test_large_alert_revisits_the_entire_call_not_only_direction():
    a, b = windows()
    a["cities"]["b"]["warning"] = True
    b["cities"]["b"] = example(0.5, False, 1)
    row = pair(a, b, ("a", "b"), False)
    f = row["cities"]["b"]["forecast_pct"]
    assert f["triage"] == 0.5 and f["small"] == 1.0
    assert costs([row], "triage")["city_days"] == 12
    assert costs([row], "small")["city_days"] == 6


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("label_ready", "2013-12-17"),
        ("origin", "2013-06-12"),
        ("issued_on", "2013-05-12"),
        ("issued_on", "2013-06-01"),
        ("last_observation", "2013-03"),
        ("target_month", "2013-10"),
        ("cities", {}),
    ],
)
def test_rejects_mismatched_clocks_or_cities(field, value):
    a, b = windows()
    b[field] = value
    with pytest.raises(ValueError, match="calendar"):
        pair(a, b, ("a", "b"), False)


def test_gap_requires_unique_exhaustive_state_and_same_target():
    c = {
        "states": [
            {"unknown_votes": list(k), "warning": True, "union": 0.5}
            for k in product((-1, 0, 1), repeat=2)
        ]
    }
    assert signal(c, True, True) == (0.5, True)
    c["states"][-1]["warning"] = False
    with pytest.raises(ValueError, match="disagree"):
        signal(c, True, True)
    c["states"].pop()
    with pytest.raises(ValueError, match="missing"):
        signal(c, True, True)
    a, b = windows()
    b["cities"]["b"]["observed_pct"] = -1
    with pytest.raises(ValueError, match="outcomes"):
        pair(a, b, ("a", "b"), False)


def test_rejects_origin_gap_and_short_history():
    a, b = windows()
    data = {"initial": {"windows": [a]}, "revision": {"windows": [b]}}
    with pytest.raises(ValueError, match="truncated"):
        replay(data, ("a", "b"), primary=False, bounds=False)
    data["initial"]["windows"].append(a)
    data["revision"]["windows"].append(b)
    with pytest.raises(ValueError, match="repeated"):
        replay(data, ("a", "b"), primary=False, bounds=False)


def test_equal_cost_random_exact_expectation_and_calendar_resampling():
    rows = [pair(*windows(i), ("a", "b"), False) for i in range(24)]
    cells = list(rows[0]["cities"].values())
    # One review; random choice gains one hit or loses one with equal probability.
    np.testing.assert_allclose(monthly(cells)[-1], [1, -1.15])
    cells[1]["observed_sign"] = -1
    cells[1]["observed_pct"] = -1
    np.testing.assert_allclose(monthly(cells)[-1], [0, 0.85])
    cells[1]["observed_sign"] = 1
    cells[1]["observed_pct"] = 1
    g = summary(rows)
    assert g["scores"]["triage"]["hits"] == 48
    assert g["layers"]["unknown"]["lost"] == 24
    assert g["costs"]["triage"]["median_if_reviewed"] == 6
    assert g["costs"]["initial"]["mean_if_reviewed"] is None
    for b in g["contrasts"]["T-random"]["intervals"].values():
        assert b["hit_delta_pp"] == [50, 50]
    assert all(decision({"all": g, "recent": g}).values())
    g["scores"]["triage"]["directional_n"] -= 1
    assert not decision({"all": g, "recent": g})["recent_coverage"]
