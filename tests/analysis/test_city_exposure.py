from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_barometer import BASKET, votes
from scripts.analysis.city_exposure import decide, history, project, summary
from scripts.analysis.city_paired_study import decision, intervals, month_counts
from scripts.analysis.city_region_metrics import contrasts
from scripts.analysis.city_timing import decide as original
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def fixture(names=("北京",)):
    end = date(2021, 7, 1)
    at = date(2021, 9, 12)
    prices, ref = {}, {}
    for lag in range(-8, 13):
        m = add_months(end, -lag)
        day = add_months(m, 1).replace(day=16)
        ref[m] = day, dict.fromkeys(BASKET, 100.2 if lag < 5 else 99.9)
        prices[m] = day, dict.fromkeys(names, 100.2 if 1 <= lag < 5 else 99.9)
    basket = votes(ref, end, at)
    w = {
        "origin": str(at),
        "issued_on": str(at),
        "target_month": "2022-03",
        "reference_month": "2021-07",
        "basket": basket,
        "cities": {k: original(-0.2, True, basket, False) for k in names},
    }
    return prices, ref, w


def test_last_month_is_not_a_training_example_and_targets_are_never_requested():
    prices, ref, w = fixture()
    before = project(prices, ref, w, "initial")
    cell = before["cities"]["北京"]
    assert cell["evidence"] == {
        "match": 4,
        "same": 4,
        "opposite": 0,
        "unconditional_net": -4,
    }
    assert cell["forecast_sign"] == {"U": -1, "F": 1, "A": 1, "P": 1, "R": 1, "D": -1}
    assert "observed_pct" not in cell
    for m in list(prices):
        if m > date(2021, 7, 1):
            del prices[m], ref[m]
    assert project(prices, ref, w, "initial") == before
    old = date(2020, 7, 1)
    ref[old] = date(2021, 9, 13), ref[old][1]
    after = project(prices, ref, w, "initial")
    assert not after["ready"]
    assert after["cities"]["北京"]["reason"] == "short_history"
    assert after["cities"]["北京"]["forecast_sign"]["P"] == -1
    assert history(prices, ref, date(2021, 7, 1), date(2021, 9, 13)) is not None


@pytest.mark.parametrize("s", [-1, 1])
def test_symmetric_condition_no_match_flat_tie_and_unrelated_market(s):
    basket = {"up": 8 + s, "down": 8 - s, "flat": 0}
    base = original(-s, True, basket, False)

    def apply(local, market=s):
        return decide("a", base, basket, [(market, {"a": 100 + i * s}) for i in local])

    assert apply([1] * 12, -s)["reason"] == "no_match"
    assert apply([1] * 12, 0)["reason"] == "no_match"
    assert apply([0] * 12)["reason"] == "tie"
    assert apply([1, -1] * 6)["reason"] == "tie"
    assert apply([1, 0, -1, -1] * 3)["reason"] == "against"
    assert apply([1] * 12)["forecast_sign"]["P"] == s
    assert apply([1] * 12)["forecast_sign"]["F"] == -s
    quiet = decide("a", original(-s, False, basket, False), basket, None)
    assert quiet["reason"] is None and set(quiet["forecast_sign"].values()) == {-s}
    with pytest.raises(ValueError, match="unmatched"):
        decide("a", base, None, None)


def test_exclude_reserved_and_reference_cities_and_stale_controls():
    for city in (BASKET[0], HOLDOUT_CITIES[0]):
        with pytest.raises(ValueError, match="schedule"):
            project(*fixture((city,)), "initial")
    prices, ref, w = fixture()
    with pytest.raises(ValueError, match="schedule"):
        project(prices, ref, w, "revision")
    w["basket"]["up"] = 0
    with pytest.raises(ValueError, match="schedule"):
        project(prices, ref, w, "initial")


def test_multiplicity_optimization_keeps_paired_intervals_exact_on_gapped_calendar():
    days = [str(add_months(date(2019, 1, 12), i)) for i in range(70) if i != 36]
    rng = np.random.default_rng(42)
    monthly = {
        k: np.column_stack((rng.integers(-4, 5, len(days)), rng.normal(size=len(days))))
        for k in ("P-U", "A-U")
    }
    expected = contrasts(monthly, days, len(days) * 4)
    got = intervals(tuple(days), monthly, len(days) * 4)
    for length in (12, 24):
        counts = month_counts(tuple(days), length)
        assert not counts.flags.writeable
        assert np.all(counts.sum(axis=1) == len(days))
        for pair in monthly:
            for key in ("hit_delta_pp", "mae_delta_pp"):
                assert got[length][pair][key] == pytest.approx(
                    expected[length][pair][key], abs=1e-12
                )
    with pytest.raises(ValueError, match="calendar"):
        month_counts(tuple(reversed(days)), 12)


def test_no_exclusion_of_warmup_or_flat_and_must_also_beat_a():
    cities = {}
    for u in (-1, 0, 1):
        basket = {"up": 8 - u, "down": 8 + u, "flat": 0}
        c = decide(
            "a",
            original(u, bool(u), basket, False),
            basket,
            [(-u, {"a": 100 - u})] * 12,
        )
        cities[u] = {**c, "observed_pct": -u, "observed_sign": -u}
    rows = [
        {"origin": str(add_months(date(2020, 1, 12), i)), "cities": cities}
        for i in range(24)
    ]
    g = summary(rows)
    assert g["n"] == 72
    assert g["amendments"]["follow"]["gained"] == 48
    assert g["scores"]["P"]["directional_n"] == 48
    study = {s: {"all": g, "recent": g} for s in ("initial", "revision")}
    gates = decision(study, "P", ("R", "D"))
    assert gates["blocks"] and not gates["initial_all_A"] and not gates["beat_R"]
    cities[1]["forecast_sign"]["P"] = 0
    with pytest.raises(ValueError, match="coverage"):
        summary(rows)
