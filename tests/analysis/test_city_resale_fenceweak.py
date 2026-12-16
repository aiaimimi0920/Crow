from scripts.analysis.city_resale_fenceweak import (
    ceiling,
    distribution,
    flags,
    measures,
    tail,
)


def test_exclusion_even_median_and_ties():
    cs = {
        i: {"forecast_pct": {"J": -x}, "forecast_sign": {"J": -1}}
        for i, x in enumerate([4, 1, 2, 3, 4, 6, 7, 8, 9])
    }
    assert measures(cs, cs, 0, "J", -1) == (4, 8, True)
    assert measures(cs, cs, 0, "J", 1) is None
    cs[5]["forecast_pct"]["J"] = -4
    assert measures(cs, cs, 0, "J", -1) == (5, 8, False)
    assert measures(cs, range(8), 0, "J", -1) is None


def test_history_is_complete_and_nonzero():
    p = (2, 8, True)
    assert flags(p, [1] * 12, 0.5, p) == "PABCD"
    assert flags(p, [1] * 11, 0.5, None) == "PC"
    assert flags(p, [1] * 11 + [0], 0.5, None) == "PC"
    assert flags(p, [1] * 12, 1, None) == "PC"


def test_exact_tail_conditions_on_direction_and_handles_ties():
    assert distribution([1, 0, 0, -1], 2) == {1: 2, -1: 2, 0: 2}
    rows = [
        {"sign": h, "gain": v, "selected": v > 0}
        for h, v in [(1, 1), (1, -1), (-1, 1), (-1, -1), (-1, 0)]
    ]
    assert tail(rows) == [1, 6]
    assert tail([]) == [1, 1]


def test_ceiling_keeps_equal_ranks_together():
    rows = [
        {"gain": 1, "size": 0.1, "standing": [2, 8]},
        {"gain": -1, "size": 0.2, "standing": [3, 12]},
    ]
    assert ceiling(rows, True) == 0 and ceiling(rows, False) == 1
