from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET, votes
from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_horizon_weight import Walk, decide, opinions, weights
from scripts.analysis.city_timing import decide as baseline
from scripts.analysis.city_transfer_tables import EXTERNAL
from scripts.analysis.run_city_horizon_weight import diagnostics, price_calendar
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

START = date(2013, 1, 1)


def test_external_rows_keep_their_own_city_contract():
    values = dict.fromkeys(EXTERNAL, 100.1)
    row = {
        "observation_month": "2013-01",
        "public_by_day": "2013-02-16",
        "input_available_at": "2026-12-12T10:00:00+08:00",
        "city_indices": values,
        "bands": {b: values.copy() for b in BANDS},
    }
    assert price_calendar("external", [row])[START] == (date(2013, 2, 16), values)
    with pytest.raises(ValueError, match="training-city"):
        price_calendar("primary", [row])


def calendars():
    local = {}
    ref = {}
    for i in range(60):
        m = add_months(START, i)
        day = add_months(m, 1).replace(day=16)
        local[m] = day, {"北京": 99.9, "武汉": 100.1}
        ref[m] = day, {k: 100.1 if j < 9 else 99.9 for j, k in enumerate(BASKET)}
    return local, ref


def window(local, ref, i, gap):
    end = add_months(START, i)
    origin = add_months(end, gap).replace(day=12)
    at = origin if gap == 2 else local[end][0]
    basket = votes(ref, end, at)
    return {
        "origin": str(origin),
        "issued_on": str(at),
        "reference_month": str(end)[:7],
        "target_month": str(add_months(origin.replace(day=1), 6))[:7],
        "basket": basket,
        "cities": {k: baseline(-1, True, basket, False) for k in local[end][1]},
    }


def test_ties_use_integer_midrank_and_no_arbitrary_city_order():
    assert weights([1, 1, 2, -1]) == [5, 5, 8, 2]
    tied = [1] * 16
    assert sum(weights(tied)) == 272
    sides = [1] * 8 + [-1] * 8
    fit = {"H": [2] * 3 + [1] * 7 + [0] * 6, "M": tied, "C": [0] * 8 + [1] * 8}
    assert opinions(sides, fit) == {"A": 0, "H": 1, "M": 0, "C": -1, "Q": 1}
    other = opinions(
        list(reversed(sides)), {k: list(reversed(v)) for k, v in fit.items()}
    )
    assert other == opinions(sides, fit)
    assert set(opinions(sides, None).values()) == {0}
    assert set(opinions(sides, dict(fit, H=tied, C=tied)).values()) == {0}


@pytest.mark.parametrize("stage,gap", [("initial", 2), ("revision", 1)])
def test_exact_warmup_and_no_use_of_current_or_future_targets(stage, gap):
    local, ref = calendars()
    walk = Walk(local, ref, stage)
    i = 35 + gap + 6 + 1
    warm = walk.project(window(local, ref, i - 1, gap))
    assert warm["months"] == 35 and not warm["fitted"]
    assert warm["cities"]["北京"]["forecast_pct"]["H"] == 0.5
    w = window(local, ref, i, gap)
    call = walk.project(w)
    assert call["months"] == 36 and call["fitted"]
    assert call["last_training"]["target_month"] == str(add_months(START, i - 1))[:7]
    bj, wh = call["cities"].values()
    assert "observed_sign" not in bj
    assert bj["fit"]["H"] == [-36] * 9 + [36] * 7
    assert wh["fit"]["H"] == [36] * 9 + [-36] * 7
    assert bj["fit"]["M"] == wh["fit"]["M"] == wh["fit"]["H"]
    assert bj["forecast_pct"]["H"] == -1 and wh["forecast_pct"]["H"] == 0.5
    with pytest.raises(ValueError, match="nonmonotone"):
        walk.project(w)
    last = add_months(START, i)
    local[last][1]["北京"] = 120.0
    truncated = Walk(
        {m: v for m, v in local.items() if m <= last},
        {m: v for m, v in ref.items() if m <= last},
        stage,
    )
    assert truncated.project(w) == call
    following = walk.project(window(local, ref, i + 1, gap))
    assert (
        following["months"] == 37 and following["cities"]["北京"]["fit"]["H"][0] == -35
    )
    assert bj["fit"]["H"][0] == -36


def test_bridge_months_excluded_and_training_targets_require_all_releases():
    local, ref = calendars()
    for i in (0, 1, 2):
        local[add_months(START, i)][1]["北京"] = 130.0
    model = Walk(local, ref, "initial")
    call = model.project(window(local, ref, 9, 2))
    assert call["months"] == 1 and not call["fitted"]
    assert model.scores[0, 0] == -1 and model.scores[2, 0] == 1
    missing = add_months(START, 5)
    _, values = ref[missing]
    ref[missing] = date(2018, 1, 1), values
    with pytest.raises(ValueError, match="unpublished"):
        Walk(local, ref, "initial").project(window(local, ref, 9, 2))
    del ref[missing]
    with pytest.raises(ValueError, match="gap"):
        Walk(local, ref, "initial").project(window(local, ref, 9, 2))


def test_unseen_current_and_reserved_panels_do_not_enter_weights():
    local, ref = calendars()
    w = window(local, ref, 44, 2)
    with pytest.raises(ValueError, match="forecast date"):
        Walk(local, ref, "revision").project(w)
    for k in (BASKET[0], HOLDOUT_CITIES[0]):
        when, _ = local[START]
        with pytest.raises(ValueError, match="overlap"):
            Walk({START: (when, {k: 100})}, ref, "initial")


def test_no_extra_flips_for_low_risk_and_raw_votes_are_separate():
    sides = [1] * 16
    basket = {"up": 16, "down": 0, "flat": 0}
    prior = baseline(-1, False, basket, False)
    cell = decide(prior, basket, sides, None)
    assert set(cell["forecast_pct"].values()) == {-1}
    stats = diagnostics(
        [{"cities": {"北京": dict(cell, observed_sign=1, observed_pct=2)}}]
    )
    assert stats["raw"]["H"]["hits"] == 1
    assert not stats["distinct_calls"]["n"]
    prior["forecast_pct"]["A"] = 0.5
    with pytest.raises(ValueError, match="unmatched prior"):
        decide(prior, basket, sides, None)
