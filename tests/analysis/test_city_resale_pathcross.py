from scripts.analysis.city_resale_pathcross import compare, extra, separated


def test_switch_requires_four_cells_and_six_months():
    a = {"A": (1, -3, -5), "B": (-1, -5, 1), "C": (0, -2, 0)}
    b = {"A": (-1, -2, -2), "B": (1, -4, 1)}
    z = compare([(1, "v", a), (6, "v", b), (7, "w", b), (9, "v", {"B": b["B"]})], {"A"})
    assert z["overlap"] == z["disjoint"] == z["touch_primary"] == 1
    assert z["signs"] == {
        "A": {"tie": 1},
        "change": {"negative": 1},
        "same_vendor_change": {},
    }
    assert z["city_pairs"] == {"A/B": 1}
    assert separated([4, 8, 7, 10, 16]) == [4, 10, 16]


def test_cutoff_age_and_breadth():
    r = {
        "cover": "2023-02-10",
        "ready": "2023-02-11",
        "end": "2023-02-03",
        "listed": "2023-02-10",
        "vendor": "wind",
        "code": "x",
        "demand": {str(i): [i, 0] for i in range(5)},
    }
    t = "2023-02-12"
    assert extra(t, {}, [r])["gj"][0] == "x"
    for patch in ({"ready": t}, {"end": "2023-01-28"}, {"demand": {}}):
        assert extra(t, {}, [{**r, **patch}]) == {}
