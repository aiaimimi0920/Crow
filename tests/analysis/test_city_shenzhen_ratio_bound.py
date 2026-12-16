from fractions import Fraction
from itertools import product

from scripts.analysis.run_city_shenzhen_ratio_bound import ceiling, linked, necessary


def test_strict_outer_interval_and_decreasing_denominator() -> None:
    assert necessary([0, 300, 400], [0, 200, 500])["excluded"] == "empty_interval"
    assert necessary([0, 300, 296], [0, 200, 500])["excluded"] == "nonpositive_loan"
    assert necessary([0, 300, 400], [600, 200, 500])["excluded"] is None
    assert necessary([0, 300, 400], [0, 400, 410])["lower"] == "96/199"


def test_witness_is_not_a_balance_estimate() -> None:
    data = {
        m: {"loan": l, "saving": s}
        for m, l, s in (
            ("2024-10", 17241, 262189),
            ("2024-12", 76571, 341666),
            ("2025-01", 32617, 195669),
            ("2025-04", 67542, 149495),
            ("2025-05", 75619, 160455),
        )
    }
    bound = necessary([34475, 75619, 100224], [86129, 160455, 187729])
    assert not bound["excluded"]
    assert linked(data, Fraction(bound["lower"]))["forced"]
    assert not linked(data, Fraction(1, 4))["forced"]


def test_april_by_independent_cross_multiplication() -> None:
    # Conditional on an August trigger, x and y span a superset of possible
    # year-end balances. Clear the three denominators in R_apr + R_oct - 2*R_jan.
    # Each endpoint error enters linearly, so checking all corners suffices.
    def numerator(offsets: tuple[int, ...], x: int, y: int) -> Fraction:
        a, u, b, v, c, w = offsets
        deposit = 341664 + x
        loan = Fraction(16531, 47060) * (deposit + 160453) - 75621 + y
        return (
            (loan + a) * (deposit + v) * (deposit + w)
            + (loan + c) * (deposit + u) * (deposit + v)
            - 2 * (loan + b) * (deposit + u) * (deposit + w)
        )

    terms = (-59330, -79477, 32617, 195669, 67542, 149495)
    for errors in product((-2, 2), repeat=6):
        p = tuple(n + e for n, e in zip(terms, errors, strict=True))
        # Cubic and x²y terms cancel identically; all other coefficients
        # are positive for x,y >= 0. Credit rises and deposits fall in Q2.
        const = numerator(p, 0, 0)
        quad = (numerator(p, 2, 0) - 2 * numerator(p, 1, 0) + const) / 2
        linear = numerator(p, 1, 0) - const - quad
        y_coef = numerator(p, 0, 1) - const
        xy_coef = numerator(p, 1, 1) - numerator(p, 1, 0) - y_coef
        assert min(const, quad, linear, y_coef, xy_coef) > 0
        assert p[4] > p[2] and p[5] < p[3]


def test_link_cost_cannot_exceed_possible_gain() -> None:
    def call(end: str, sign: int) -> dict:
        return {"end": end, "actual": sign, "bound": {"excluded": None}}

    calls = [call("2025-04", -1)] * 2
    assert ceiling(calls, True)["linked_upper"] == 0
    calls.append(call("2025-08", 1))
    assert ceiling(calls, False)["linked_upper"] == 1
    assert ceiling(calls, True)["linked_upper"] == 0
    calls.append(call("2025-07", 1))
    assert ceiling(calls, True)["linked_upper"] == 1
