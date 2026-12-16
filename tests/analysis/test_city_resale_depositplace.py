"""Test the exact reference distribution and tie-preserving controls."""

from fractions import Fraction
from itertools import combinations

from scripts.analysis.city_resale_depositplace import plan, probability, slots


def test_exact_city_draw_includes_nonparticipating_cities():
    data = [2, -1, 0, 0, 1, -1]
    for n in range(7):
        values = [sum(x) for x in combinations(data, n)]
        for actual in range(-3, 5):
            assert probability(data, n, actual) == [
                sum(v >= actual for v in values),
                len(values),
            ]


def test_equal_slots_invites_all_tied_names_with_equal_probability():
    a = {"size": 0.2, "net": 1, "actions": "PB"}
    b = {"size": 0.2, "net": -1, "actions": "BC"}
    assert slots([a, b, dict(b, size=1)]) == (Fraction(-1, 3), 0)
    assert slots([b, a, dict(a, size=0.1)]) == (Fraction(2, 3), 1)


def test_positive_and_negative_controls_do_not_overlap():
    assert [plan(x, y) for x in (True, False) for y in (True, False)] == [
        "PB",
        "D",
        "BC",
        "",
    ]
