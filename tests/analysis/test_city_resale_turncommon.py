from datetime import date, timedelta

from scripts.analysis.city_resale_turncommon import choose, collect, matched


def test_ignore_a_large_week_when_only_one_city_reported_it():
    a = dict.fromkeys(range(4), (100, 0, 200, 30))
    b = dict.fromkeys((0, 2, 3), (80, 5, 170, 10))
    a[1] = [1000, 900, 400, 0]
    idx, x, y = matched(a, b)
    assert idx == [0, 2, 3] and x[2] == 1 and x[1] < y[0]
    assert matched(a, {1: b[0], 2: b[0], 3: b[0]})[1] is None
    assert matched(a, {0: b[0], 1: b[0]})[1] is None


def test_gap_is_not_replaced_with_an_earlier_week():
    day = date(2024, 7, 12)
    rs = {
        i: {
            "end": day - timedelta(days=7 + i * 7),
            "ready": day if i == 1 else day - timedelta(days=3),
            "listed": day,
            "vendor": "wind",
            "code": i,
            "cities": {"深圳": [1, 2, 3, 4]},
        }
        for i in range(5)
    }
    by = collect(rs, 0, day)
    assert set(by["深圳"]) == {0, 2, 3}


def test_rank_applies_only_to_corresponding_arm():
    f = {"D": -1, "N": -1, "B": -1, "P": 0.5}
    by = {
        i: dict.fromkeys(range(3), (10, rate, 200, 0))
        for i, rate in enumerate([20, 1, -1, 50])
    }
    p, tally = choose(f, by, 0)
    assert tally == [3, 2, 2]
    assert p["B"] == p["Y"] == p["C"] == 0.5 and p["R"] == p["H"] == -1
