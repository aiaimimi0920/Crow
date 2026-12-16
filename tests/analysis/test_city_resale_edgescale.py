from scripts.analysis.city_resale_edgescale import changes, plan


def test_cancellation_not_flat_and_no_direction_fabrication():
    flat = [1000] * 6
    assert plan(1, flat, [1, 2]) is None
    assert plan(0, [1000] * 4 + [999, 1001], [1, 2]) is None
    assert plan(1, [1000] * 4 + [999, 1002], [1, 2]) is None


def test_median_absolute_floor_not_absolute_median_and_no_stacked_actions():
    v = plan(0.001, [990] * 3 + [999, 1000, 1001], [-3, 1, -1, 5])
    assert (v["B"], v["C"], v["D"], v["P"]) == (1, 0.001, 0.3, 0.001)
    assert plan(0.001, [990] * 3 + [999, 1000, 1001], [-3, -1, -1, 5])["P"] == -0.0005
    assert plan(-2, [1000] * 3 + [999, 1000, 1001], [-2, -1])["B"] == -2


def test_remove_two_most_helpful_years_not_worst():
    rows = [
        {"origin": str(y), "truth": v, "correct": v > 0, "A": 0.1, "B": 1.1}
        for y, v in enumerate([2, 2, -2], 2014)
    ]
    z = changes(rows, "B")
    assert z["drop_two"] == z["miss_delta"] == 1
