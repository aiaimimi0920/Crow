from collections import Counter, defaultdict
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_rollcore import rank, rates


def test_unavailable_and_one_condition():
    x = (1, False, True, True, False)
    slow = defaultdict(Counter)
    fast = defaultdict(Counter)
    assert rates(x, fast, slow) == (None, "empty")
    fast[1][2] = 10
    slow[1][1] = slow[1][0] = 1
    assert rates(x, fast, slow) == ([0.5] * 3, "single")
    slow[1][2] = 2
    assert rates(x, fast, slow) == ([0, Fraction(1, 4), Fraction(1, 4)], "both")


def test_pairs_match_month_direction_and_donor():
    def row(t, p, y, h=1, g="a"):
        return {"origin": t, "p": [p], "net": y, "pool": g, "h": h}

    rows = [
        row(1, 0.9, 1),
        row(1, 0.8, -1),
        row(1, 0.9, -1),
        row(2, 0.2, 1),
        row(2, 0.8, -1),
        row(1, 0.1, 1, -1),
        row(1, 0.2, -1, g="b"),
    ]
    v = rank(rows, 0)
    assert (v["pairs"], v["months"], v["wins"], v["ties"]) == (3, 2, 1, 1)
    assert v["pair"] == 0.5 and v["month"] == 0.375
    assert v["reduction"] == pytest.approx(
        3 * (0.9 + 0.8 + 0.9) ** 2 / 9
        - 2 * (0.9 + 0.8 + 0.9) / 3
        + 1
        - (0.1**2 + 0.8**2 + 0.9**2)
        + 0.5
        - 2 * 0.8**2
    )
    assert rank(rows[-2:], 0)["pair"] is None
