from datetime import date

import pytest

from scripts.analysis.city_resale_buyersplit import decide, series, signal


def test_strict_order_intervals_require_more_than_one_point():
    def case(x, y):
        return {i: ((50, x), (45, y)) for i in [0, 2, 3]}

    assert signal(case(5, 4)) == (1, 1, 0)
    assert signal(case(6, 4)) == (1, 1, 1)
    assert signal(case(1, -1)) == (1, -1, 1)
    assert signal(case(0, 0)) == (0, 0, 0)
    assert signal({1: (), 2: (), 3: ()}) is None
    assert signal({0: (), 1: ()}) is None


def test_anchor_and_city_pairing():
    dates = [date(2024, 5, 10), date(2024, 5, 3), date(2024, 4, 26), date(2024, 4, 19)]
    rows = {
        i: {
            "end": t,
            "ready": t,
            "listed": t,
            "code": i,
            "vendor": "wind",
            "cities": {"x": ((10, 20), (11, 4))},
        }
        for i, t in enumerate(dates)
    }
    anchors = {"2024-05": {"code": 0, "public": "2024-05-10"}}
    rows[1]["ready"] = date(2024, 5, 12)
    assert series(rows, anchors) == ({"2024-05-12": {"x": (1, 1, 1)}}, {"3": 1})
    rows[2]["vendor"] = "ifind"
    assert series(rows, anchors) == ({"2024-05-12": {}}, {"2": 1})
    rows[0]["ready"] = date(2024, 5, 12)
    with pytest.raises(ValueError, match="anchor"):
        series(rows, anchors)


def test_demand_transfer_and_no_signal():
    f = {"N": -5, "D": -5, "B": -4}
    p = decide(f, (1, -1, 1), True)
    assert p["P"] == p["H"] == p["Y"] == 2
    assert p["B"] == p["C"] == -4
    assert decide(f, (1, 1, 1), True)["B"] == 2
    assert decide(f, (1, 1, 1), False)["B"] == -4
    assert decide(f, None, True)["B"] == -4
    assert decide(dict(f, B=4), (1, 1, 1), True)["B"] == 4
