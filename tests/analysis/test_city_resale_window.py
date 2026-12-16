from scripts.analysis.city_resale_window import certain, classify, covered, decide


def test_open_left_closed_right_union_and_gap():
    assert covered(2, 5, [(1, 3), (3, 5)])
    assert not covered(1, 5, [(1, 3), (3, 5)])
    assert not covered(2, 5, [(1, 3), (4, 5)])


def test_removing_negative_month_does_not_confirm_rise():
    q = classify([990, 1002, 1002, 1001], 1)
    assert q["after"] and q["drop"] and not q["fresh"]
    assert not q["certain"]


def test_incoming_can_flip_both_orders_or_be_ambiguous():
    assert certain([1000, 998, 998, 1010], 1)
    assert certain([1000, 1002, 1002, 990], -1)
    ticks = [1000, 1000, 1000, 1001]
    p, q = decide(2, [0, -2], ticks)
    assert q["fresh"] and not q["certain"]
    assert p["B"] == 2 and p["V"] == -1
    assert decide(2, [0, -2], None)[0]["B"] == 2
