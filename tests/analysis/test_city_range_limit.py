from datetime import date
from decimal import Decimal

from scripts.analysis.city_equity_source import Quotes
from scripts.analysis.run_city_range_limit import constraints, evidence, upper


def test_a_cell_must_be_vetoed_as_a_whole():
    xs = [{"month": "2019-01", "net": n} for n in (-1, 1, -1, 1)]
    xs.append({"month": "2023-01", "net": -1})
    keys = [(1, 1), (1, 1), (1, -1), (-1, -1), (-1, -1)]
    assert upper(xs, keys) == {"upper": 1, "by_key": {"1,1": 0, "1,-1": 1, "-1,-1": -1}}


def test_inverted_or_same_day_close_does_not_count():
    days = tuple(date(2020, 1, i) for i in range(1, 4))
    daily = {d: (Decimal(i), Decimal(i)) for d, i in zip(days, (2, 3, 1), strict=True)}
    q = Quotes(days, daily, {}, days[-1])
    assert evidence(q, days[-1], 1) == (1, 1, 0)
    assert evidence(q, days[-1], 2) is None
    disputed = Quotes(days, daily, {days[0]: (Decimal(4), Decimal(4))}, days[-1])
    assert evidence(disputed, days[-1], 1) == ()


def test_outside_years_must_beat_both_and_keep_balanced_recall():
    totals = {False: (100, 10, 90), True: (100, 10, 90)}
    items = [
        {"month": "2024-01", "net": n, "y": s, "error": 0, "totals": totals}
        for n, s in ((-1, 1), (1, -1), (1, -1), (-1, 1))
    ]
    assert constraints(items, [True, False, False, False], True) == (
        True,
        True,
        False,
        False,
    )
    assert not constraints(items, [True] * 4, True)[1]
