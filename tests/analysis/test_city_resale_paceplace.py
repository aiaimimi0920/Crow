from fractions import Fraction

import pytest

from scripts.analysis.city_resale_paceplace import allocation, event, ranks, tickets


def test_tie_is_fractional_and_order_invariant():
    values = {"a": 1, "b": 1, "c": 1, "d": 2, "e": 0}
    p = tickets(values, 3)
    assert p == tickets(dict(reversed(values.items())), 3)
    assert (
        p["d"] == 1
        and p["e"] == 0
        and p["a"] == Fraction(2, 3)
        and sum(p.values()) == 3
    )


def test_fixed_old_magnitude_does_not_change_placebo():
    for s in (-1, 1):
        a, b = [ranks(s * i, s, [1001] * 3, s) for i in (1, 2)]
        assert a["H"] + 1 == b["H"] and a["F"] == b["F"]
        assert a["Q"] * s < 0 and a["H"] == a["F"] + 1


def test_inconsistent_old_choices_rejected():
    with pytest.raises(ValueError, match="selection mismatch"):
        allocation(
            {"a": ranks(2, 1, [1000] * 3, 1), "b": ranks(1, 1, [1000] * 3, 1)}, {"b"}
        )


def test_same_slot_opposite_rank_and_outcome_independence():
    def city(l, o, y):
        return {
            "old": o,
            "same": True,
            "forecast_pct": {"L": l},
            "forecast_sign": {"L": 1, "P": -1 if o == 3 else 1},
            "observed_pct": y,
            "observed_sign": y,
        }

    w: dict = {
        "origin": "2024-01-12",
        "cities": {"a": city(2, 3, -1), "b": city(1, 1, 1)},
    }
    ticks = dict.fromkeys("ab", [1000] * 3)
    r = event(w, "ab", ticks, 1)
    assert r["net"]["F"] == -1 and r["net"]["H"] == 1 and r["net"]["U"] == 0
    assert r["overlap"] == 0 and r["oracle"] == 1
    w["cities"]["a"] = city(2, 3, 1)
    assert event(w, "ab", ticks, 1)["picks"] == r["picks"]
    assert event(w, "ab", ticks, -1) is None
