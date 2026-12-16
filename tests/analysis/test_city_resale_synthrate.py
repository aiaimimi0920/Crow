"""Different risk sets, warm-up, and no fabricated transitions from flat forecasts."""

from scripts.analysis.city_resale_synthrate import classify, count, describe, signal


def test_different_population_and_tie():
    assert classify([[4, 1, 28, 2]] * 3) == ([12, 3, 84, 6], "PBC", False)
    assert classify([[28, 2, 4, 1]] * 3) == ([84, 6, 12, 3], "D", True)
    assert not signal([12, 3, 4, 1])
    assert not signal([0, 0, 4, 1])


def test_missing_side_and_warm_up():
    assert classify([[32, 2, 0, 0]] * 2) == (None, "", False)
    assert classify([[32, 2, 0, 0]] * 3) == ([96, 6, 0, 0], "D", False)
    assert classify([[4, 4, 28, 0], [4, 4, 28, 0], [16, 0, 16, 2]])[1] == "C"


def test_nonzero_pairs_only():
    def frame(vals):
        return {i: {"R": x} for i, x in enumerate(vals)}

    assert count(
        frame([0, 1, -1, 1, -1, -1]), frame([-1, 0, 1, -1, 0, -1]), range(6)
    ) == [2, 1, 1, 1]


def test_month_balancing():
    rows = [
        {"origin": t, "bias": b, "last": [4, 1, 28, 2], "net": n}
        for t, b, n in [("a", 3, 1), ("a", 3, 1), ("b", -3, -1)]
    ]
    q = describe(rows, rows)
    assert (q["bias"], q["monthly"], q["drop_month"]) == (1, 0, -1)
    assert describe([], [])["bias"] is None
