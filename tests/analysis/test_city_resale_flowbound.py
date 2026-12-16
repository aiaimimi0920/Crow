"""Settled dates, city exclusion, source separation and exact vector maxima."""

from itertools import product

from scripts.analysis.city_resale_flowbound import ceiling, decisions, match

CELL = (1, 1, -1, 1)


def vote(t, city="北京", ready="2024-01-11", net=1):
    return ready, t, city, "gj", match(CELL), net


def test_strict_clock_and_omit_city():
    history = [vote("a"), vote("b", "厦门"), vote("c", ready="2024-01-12")]
    v = decisions(history, "2024-01-12", "厦门", "monthly", CELL)
    assert v["D"] and not v["B"]
    w = decisions(history, "2024-01-13", "厦门", "monthly", CELL)
    assert w["B"] and w["T"] and not w["L"]


def test_same_month_cannot_be_own_replication():
    votes = [vote("a"), vote("a", "深圳"), vote("b", net=-1)]
    v = decisions(votes, "2024-01-12", "厦门", "gj", CELL)
    assert v["D"] and not v["B"] and not v["L"]
    assert match(tuple(-x for x in CELL))["S"] == match(CELL)["S"]


def test_shared_switches_against_enumeration():
    values = [(2, -1, 1, 1, 0, 1), (-1, 2, 1, -1, 2, 0), (0, 0, 0, 1, 0, 1), (-2,) * 6]
    opts = [
        tuple(
            sum(a * b for a, b in zip(flag, col, strict=True))
            for col in zip(*values, strict=True)
        )
        for flag in product((0, 1), repeat=len(values))
    ]
    a = ceiling(values)
    assert a["worst_column"] == max(map(min, opts)) == 1
    assert a["total"] == max(map(sum, opts))
    assert ceiling([])["column_max"] == [0] * 6
