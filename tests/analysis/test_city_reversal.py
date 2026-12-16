"""Synthetic tests for point-in-time fits, paired reversals and coverage."""

from copy import deepcopy
from dataclasses import replace
from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_direction import direction, windows
from scripts.analysis.city_market import Release
from scripts.analysis.city_reversal import (
    LOCAL,
    MODEL,
    POLICIES,
    TRANSFER,
    alert,
    design,
    fit,
    predict,
    replay,
)
from scripts.analysis.city_reversal_metrics import selection, stability, summary
from scripts.analysis.city_rolling import Bulletin
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

DAY = date(2026, 12, 12)


def series(n=85):
    rows = []
    for i in range(n):
        month = add_months(date(2011, 6, 1), i)
        pub = add_months(month, 1).replace(day=16)
        values = {
            k: 100 + ((j * 5 + i) % 17 - 8) / 10 for j, k in enumerate(TRAIN_CITIES)
        }
        rows.append(Bulletin(Release(month, pub, values, True), pub))
    return rows


def change(b, index):
    return replace(
        b, release=replace(b.release, indices=dict.fromkeys(TRAIN_CITIES, index))
    )


def test_lag_and_minimum_maturity_switch_only_on_release_day():
    rows = series()
    origin = rows[48].published
    before = design(rows, origin.replace(day=15), "retrieval")
    after = design(rows, origin, "retrieval")
    assert before.lag == 2 and len(before.ends) == 35
    assert after.lag == 1 and len(after.ends) == 37
    assert after.ends[-1] == str(rows[48].release.month)[:7]
    assert not predict(before)["trained"]
    assert predict(after)["trained"]
    with pytest.raises(ValueError, match="mature"):
        fit(before)
    assert len(design(rows, rows[47].published, "retrieval").ends) == 36


@pytest.mark.parametrize("lag", [1, 2])
def test_exact_gap_and_nonoverlapping_feature_and_target(lag):
    rows = [change(r, 100) for r in series(12 + lag)]
    for i in range(6, 6 + lag):
        rows[i] = change(rows[i], 110)
    rows[6 + lag] = change(rows[6 + lag], 99)
    pub = rows[-1].published
    origin = pub if lag == 1 else add_months(pub, 1).replace(day=12)
    d = design(rows, origin, "retrieval")
    assert d.features.shape == (1, 4, 4) and not d.features.any()
    np.testing.assert_array_equal(d.labels, -np.ones((1, 4)))
    assert predict(d)["cities"]["北京"]["score"] is None


def test_time_masks_exclude_delayed_internal_month_without_compression():
    rows = series(60)
    b = rows[30]
    rows[30] = replace(b, release=replace(b.release, available=DAY))
    origin = rows[-1].published
    proxy = design(rows, origin, "publication_proxy")
    strict = design(rows, origin, "retrieval")
    assert len(proxy.ends) - len(strict.ends) == 13
    assert strict.ends == [
        v for i, v in enumerate(proxy.ends, start=12) if not 30 <= i <= 42
    ]
    with pytest.raises(ValueError, match="incomplete"):
        design(rows, rows[31].published, "retrieval")
    with pytest.raises(ValueError, match="clock"):
        design(rows, origin, "other")
    with pytest.raises(ValueError, match="unique"):
        design(rows + rows[-1:], origin, "retrieval")


def test_impulse_excludes_self_and_prior_is_three_older_months():
    rows = [change(r, 100) for r in series(6)]
    rows[0] = change(rows[0], 102)
    rows[-1].release.indices.update(
        dict(zip(TRAIN_CITIES, (103, 99, 101, 100), strict=True))
    )
    d = design(rows, rows[-1].published, "retrieval")
    np.testing.assert_allclose(
        d.current[0],
        np.tanh([100 * np.log(1.03), 100 * np.log(1.02), 200 * np.log(1.03), 0]),
    )
    assert d.current[1, 3] == pytest.approx(np.tanh(200 * np.log(1.01)))
    assert d.features.shape == (0, 4, 4)


def test_strict_calendar_cannot_train_from_backfilled_snapshot():
    rows = [replace(b, release=replace(b.release, available=DAY)) for b in series()]
    strict = windows(rows, DAY, "retrieval", 12)
    out = replay(rows, strict, "retrieval")
    assert summary(out)["overall"]["scores"][MODEL]["hit_rate"] is None
    assert summary(out)["fit_months"] == 0
    assert all(w["status"] == "no_index_visible" for w in out)


def test_no_future_or_scoring_truth_in_fit_or_calls():
    rows = series()
    origin = rows[59].published
    altered = [b if i < 60 else change(b, 94) for i, b in enumerate(rows)]
    assert predict(design(rows, origin, "retrieval")) == predict(
        design(altered, origin, "retrieval")
    )
    w = windows(rows, DAY, "retrieval", None)[53]
    altered_w = deepcopy(w)
    for c in altered_w["cities"].values():
        c.update(observed_pct=23, observed_sign=1)
    a, b = [replay(rows, [ref], "retrieval")[0] for ref in (w, altered_w)]
    assert a["trained"] and a["weights"] == b["weights"]
    for k in TRAIN_CITIES:
        assert a["cities"][k]["forecast_pct"] == b["cities"][k]["forecast_pct"]
    altered_w["cities"]["北京"]["forecast_pct"][LOCAL] += 0.1
    with pytest.raises(ValueError, match="comparator"):
        replay(rows, [altered_w], "retrieval")


def test_drop_one_city_removes_exactly_its_labels():
    rows = series()
    d = design(rows, rows[-1].published, "retrieval")
    altered = deepcopy(d)
    altered.labels[:, 1] = -d.labels[:, 1]
    np.testing.assert_array_equal(fit(d, 1), fit(altered, 1))
    assert not np.allclose(fit(d), fit(altered))
    assert not np.allclose(fit(d, 2), fit(altered, 2))


@pytest.mark.parametrize("score,want", [(None, 2), (-1e-12, 2), (-0.1, -1), (0.1, 2)])
def test_no_abstention_or_flat_fill(score, want):
    assert alert(2, score) == want
    assert alert(0, score) == 0
    assert alert(-4, 1) == 2


def test_paired_bins_numerators_and_empty_selection():
    cells = {}
    for city, x, y, target in zip(
        TRAIN_CITIES,
        (1, -1, 0, 0.1),
        (-0.5, 0.5, 0, 0.1),
        (-1, -1, -1, 0.3),
        strict=True,
    ):
        v = {**dict.fromkeys(POLICIES, x), MODEL: y}
        cells[city] = {
            "forecast_pct": v,
            "forecast_sign": {k: direction(z) for k, z in v.items()},
            "observed_pct": target,
            "observed_sign": direction(target),
        }
    w = {"origin": "2020-01-12", "status": "paired", "cities": cells, "trained": True}
    s = summary([w])
    o = s["overall"]
    assert (
        o["flips"]["n"] == 2
        and o["up_to_down"]["gained"] == o["down_to_up"]["lost"] == 1
    )
    assert o["scores"][MODEL]["coverage"] == o["scores"][TRANSFER]["coverage"] == 0.75
    assert s["large_move"]["n"] == 3 and s["weak_local"]["n"] == 2
    for part in (summary([]), s):
        groups = {k: {"fitted": part} for k in ("day_12", "month_end")}
        assert not selection(groups)["eligible_for_independent_validation"]
    with pytest.raises(ValueError, match="consecutive"):
        stability([w] * 24)


def test_common_fitted_months_and_unscored_forward_are_distinct():
    rows = series(63)
    sets = []
    for day in (12, None):
        fixed = windows(rows, DAY, "retrieval", day)
        fitted = replay(rows, fixed, "retrieval")
        sets.append({w["origin"][:7] for w in fitted if w["trained"]})
        for w in fitted:
            if not w["trained"]:
                for c in w["cities"].values():
                    assert c["forecast_pct"][LOCAL] == c["forecast_pct"][MODEL]
    assert sets[0] < sets[1]
    now = add_months(rows[-1].published, 1).replace(day=12)
    fixed = windows(rows, now, "retrieval", now.day, forward=True)
    forward = replay(rows, fixed, "retrieval")
    assert forward[0]["trained"]
    assert summary(forward)["overall"]["n"] == 0
    assert all(c["observed_sign"] is None for c in forward[0]["cities"].values())
