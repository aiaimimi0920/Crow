from datetime import date

import pytest

from scripts.analysis.city_resale_dominance import (
    apply,
    features,
    greedy,
    match,
    metrics,
)


def test_strict_separation_accounts_for_rounding_and_both_series():
    high = metrics([1002] * 6)
    low = metrics([1000] * 6)
    center = metrics([1001] * 6)
    p = {"a": -1, "b": 1}
    signals = {"a": high + center, "b": low * 2}
    z = match(p, signals, "BRHC")
    assert not z["B"] and not z["C"]
    assert z["H"] == z["R"] == {"a": "b", "b": "a"}
    assert match(p, dict(signals, a=high * 2), "B")["B"] == z["H"]
    assert not match(dict(p, b=0), signals, "H")["H"]


def test_disjoint_and_deterministic_order():
    edges = [(-1, "a", "c"), (-2, "b", "c"), (-2, "b", "d"), (-1, "a", "d")]
    assert greedy(edges[::-1]) == {"a": "d", "b": "c", "c": "b", "d": "a"}


def test_dates_and_warmup():
    rows = {
        date(2014, i, 1): {"ticks": {"a": [1000]}, "public_by_day": f"2014-0{i + 1}-18"}
        for i in range(1, 7)
    }
    w = {"issued_on": "2014-07-12", "reference_month": "2014-06"}
    assert not features((rows, rows), dict(w, reference_month="2014-05"), "a")
    with pytest.raises(ValueError, match="unpublished"):
        features((rows, rows), w, "a")
    assert len(features((rows, rows), dict(w, issued_on="2014-07-18"), "a")["a"]) == 6


def test_swap_preserves_values_and_sign_control_preserves_magnitudes():
    w = {
        "origin": "2014-07-12",
        "cities": {
            k: {"forecast_pct": {"U": v, "N": v}}
            for k, v in zip("ab", (-2, 3), strict=True)
        },
    }
    prior = {"a": -2, "b": 3}
    out = apply(w, prior, {"B": {"a": "b", "b": "a"}})
    a = out["cities"]["a"]["forecast_pct"]
    assert a["B"] == 3 and a["V"] == 2
    with pytest.raises(ValueError, match="unbalanced"):
        apply(w, prior, {"B": {"a": "b"}})
