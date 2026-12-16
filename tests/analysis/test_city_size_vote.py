from copy import deepcopy
from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_direction import direction
from scripts.analysis.city_size_stability import (
    align,
    decision,
    evaluate,
    sample,
    variation,
)
from scripts.analysis.city_size_vote import (
    combine,
    reconstruct,
    replay,
    transfer,
    verify,
)
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

DAY = date(2026, 12, 12)
END = date(2026, 10, 1)
C = TRAIN_CITIES[0]


def setup():
    cal = {
        add_months(END, -i): (DAY, dict.fromkeys(TRAIN_CITIES, 101.0)) for i in range(3)
    }
    for k in TRAIN_CITIES[:3]:
        cal[END][1][k] = 99.0
    current = reconstruct(cal, END, DAY)
    cities = {}
    for k, c in current.items():
        estimates = {key: c[key] for key in ("initial", "candidate", "pivot")}
        cities[k] = {
            "forecast_pct": estimates,
            "forecast_sign": {tag: direction(v) for tag, v in estimates.items()},
            "last_index": c["last_index"],
            "votes": c["votes"],
        }
    return cal, {
        "origin": str(DAY),
        "last_observation": "2026-10",
        "target_month": "2027-06",
        "cities": cities,
    }


def test_decimal_reconstruction_and_unseen_data():
    cal, w = setup()
    before = reconstruct(cal, END, DAY)
    assert before[C]["initial"] == pytest.approx(0.9899)
    assert before[C]["votes"] == 2 and before[C]["candidate"] == -0.9899 / 2
    assert before[TRAIN_CITIES[-1]]["votes"] == 0
    verify(cal, w, before, forward=True)
    cal[add_months(END, 1)] = DAY.replace(day=17), dict.fromkeys(TRAIN_CITIES, 107)
    assert before == reconstruct(cal, END, DAY)
    assert reconstruct(cal, END, DAY.replace(day=11)) is None
    del cal[add_months(END, -1)]
    assert reconstruct(cal, END, DAY) is None


@pytest.mark.parametrize(
    ("a", "v", "want"),
    [(2, [-1, 0, 0], 2), (2, [-1, -1, 100], -1), (-2, [1, 1, 1], 1), (0, [1, 1, 1], 0)],
)
def test_equal_votes_not_magnitude(a, v, want):
    assert transfer(a, v) == want
    with pytest.raises(ValueError, match="three"):
        transfer(a, v[:2])


def test_partial_band_blocks_all_votes_not_city_control():
    cal, w = setup()
    bands = {k: deepcopy(cal) for k in BANDS}
    out = replay(cal, bands, [w], {k: [] for k in BANDS}, forward=True)[0]
    assert out["size_ready"] and not out["size_scored"]
    result = out["cities"][C]
    assert result["forecast_sign"]["vote_trend"] == 1
    assert result["forecast_sign"]["candidate"] == -1
    assert "observed_pct" not in result
    del bands[BANDS[-1]][END]
    fallback = replay(cal, bands, [w], {k: [] for k in BANDS}, forward=True)[0]
    assert not fallback["size_ready"]
    assert fallback["cities"][C]["forecast_sign"]["candidate"] == 1
    assert fallback["cities"][C]["forecast_sign"]["market_sync"] == -1
    with pytest.raises(ValueError, match="size key"):
        combine({}, {})


@pytest.mark.parametrize("field", ["votes", "price", "calendar", "outcome"])
def test_audit_rejects_drift(field):
    cal, w = setup()
    if field == "votes":
        w["cities"][C]["votes"] += 1
    elif field == "price":
        w["cities"][C]["forecast_pct"]["initial"] += 0.1
    elif field == "calendar":
        w["target_month"] = "2027-05"
    else:
        w["cities"][C]["observed_pct"] = 0
    with pytest.raises(ValueError):
        verify(cal, w, reconstruct(cal, END, DAY), forward=True)


def test_resampling_wraps_in_each_segment_and_keeps_length():
    days = [str(add_months(DAY, i)) for i in (0, 1, 2, 6, 7, 8, 9)]
    idx = sample(days, 3, 100)
    assert idx.shape == (100, 7) and np.array_equal(idx, sample(days, 3, 100))
    assert np.all(idx[:, :3] < 3) and np.all(idx[:, 3:] >= 3)
    assert np.all(np.diff(idx[:, :3], axis=1) % 3 == 1)
    assert np.all(np.diff(idx[:, 3:6], axis=1) % 4 == 1)
    with pytest.raises(ValueError, match="exceeds"):
        sample(days, 4)
    with pytest.raises(ValueError, match="calendar"):
        sample(days + days, 3)


def test_empty_clock_and_misaligned_size_calendar():
    bands = {k: [] for k in BANDS}
    report = evaluate([], bands)
    choice = decision({"initial": report, "revision": report})
    assert not choice["retain_market"] and not choice["retain_sizes"]
    _, w = setup()
    w["issued_on"] = w["origin"]
    bands = {k: [deepcopy(w)] for k in BANDS}
    assert len(align(bands)[w["origin"]][C]) == 3
    bands[BANDS[2]][0]["issued_on"] = "2026-12-17"
    with pytest.raises(ValueError, match="unmatched"):
        align(bands)


def test_joint_block_with_exactly_zero_net_never_counts_as_positive():
    panel = {}
    for i in range(24):
        day = str(add_months(DAY, i))
        delta = (1, 2, -3)[i % 3]
        rows = []
        for j in range(3):
            v = 1 if delta > 0 else -1
            signs = {
                "candidate": v if j < abs(delta) else -v,
                "initial": -v,
                "pivot": -v,
            }
            rows.append(
                {
                    "forecast_sign": signs,
                    "forecast_pct": signs,
                    "observed_sign": 1,
                    "observed_pct": 1,
                }
            )
        panel[day] = dict.fromkeys(TRAIN_CITIES, rows)
    for intervals in variation(panel).values():
        assert intervals["initial_hits_pp"] == [0.0, 0.0]
