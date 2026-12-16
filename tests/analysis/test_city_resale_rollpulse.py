from collections import Counter, defaultdict
from fractions import Fraction

from scripts.analysis.city_resale_rollpulse import advantage, mixture, risk


def test_first_month_changes_mixture_not_base():
    x = (1, False, False, False, False)
    fast = defaultdict(Counter, {1: Counter({2: 3, 0: 1})})
    stale = defaultdict(Counter, {1: Counter({2: 1, 0: 3})})
    slow = defaultdict(Counter, {1: Counter({0: 5, 3: 5})})
    assert risk(x, fast, stale, slow) == ("PC", [0.75, 0.25, 0.75, 0.5], [False] * 3)
    assert risk(x, defaultdict(Counter), stale, slow) == (
        "",
        [0.5, 0.25, 0.5, 0.5],
        [True, False, True],
    )
    assert mixture([0, 0, Fraction(1, 4), Fraction(3, 4)], 0) == (0.75, True)


def test_exclude_best_calendar_half_not_six_actions():
    seq = [(j, None, None) for j in range(8)]
    rows = [{"origin": j, "p": [0, 1], "prior": 0.5, "net": -1} for j in (0, 6, 7)]
    assert advantage(rows, seq) == {"B": [3, 1], "prior": [0.75, 0.25]}
