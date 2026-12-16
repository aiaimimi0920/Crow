from fractions import Fraction

from scripts.analysis.city_resale_riderank import (
    allocation,
    grade,
    placebo,
    summarize,
    total,
)


def example():
    return {
        "a": [(4, -1, True, "k"), (4, -1, False, "j"), (4, -2, False, "p")],
        "b": [(3, -0.5, False, "l")],
        "c": [(2, -2, False, "n")],
        "d": [(1, -1, True, "o")],
    }


def test_fractional_cut_and_within_area_tie():
    assert allocation({"a": 3, "b": 3, "c": 1}, 1) == {
        "a": Fraction(1, 2),
        "b": Fraction(1, 2),
        "c": 0,
    }
    assert total(grade(example())) == [
        Fraction(1, 2),
        Fraction(1, 3),
        Fraction(3, 8),
        0,
        Fraction(1, 3),
    ]
    assert sum(allocation({"a": 3}, 0).values()) == 0


def test_swap_excludes_unavailable_regions_and_never_uses_other_outcomes():
    a = example()
    b = {k: [(-score, d, False, name) for score, d, _, name in v] for k, v in a.items()}
    assert total(grade(a, b))[0] == 1
    assert total(grade(b, a))[0] == 0
    z = placebo({1: a, 13: b, 3: a, 15: {"b": b["b"]}})
    assert z["actual"] == "1/2" and z["swapped"] == "1"
    assert z["assignments"] == z["at_least"] == 2


def test_six_calendar_months_not_six_observations():
    t = 2024 * 12
    z = summarize({t: example(), t + 5: example(), t + 6: example()}, t, t + 6)
    assert z["without_half"] == "1/8"
    assert z["without_region"] == "-3/4"
    assert z["dates"]["pairs"] == []
