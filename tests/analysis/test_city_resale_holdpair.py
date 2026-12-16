from scripts.analysis.city_resale_holdpair import decide, summarize


def test_only_a_delayed_revision_is_carried_and_early_data_not_required():
    f = {"D": -1, "N": -1, "B": -1, "Y": -1}
    p = decide(f, {"B": 2, "N": -3})
    assert p["B"] == p["R"] == 1 and p["C"] == 2 and p["P"] == -1
    assert decide(f, {"B": 2, "N": 2})["B"] == -1
    assert decide(f, None)["B"] == -1
    f["B"] = 1
    assert decide(f, {"B": 2, "N": -3})["P"] == 1
    assert decide(f, {"B": 2, "N": 2})["H"] == 1


def test_seven_month_union_is_transitive_across_cities():
    t = 2020 * 12
    z = summarize(
        [
            (t, "a", 1, 1),
            (t + 6, "a", -1, 1),
            (t + 7, "a", -1, -1),
            (t + 13, "b", 1, 1),
            (t + 20, "a", 1, -1),
        ]
    )
    assert z["union_net"] == 1 and z["spaced_n"] == 4 and z["spaced_net"] == 1
    assert z["episodes"] == [["2020-01", "2021-02", 4, 1], ["2021-09", "2021-09", 1, 0]]
    assert z["without_best"] == 0 and z["episode_average"] == 0.125
    assert z["outcomes"] == {"1/1": 2, "-1/1": 1, "-1/-1": 1, "1/-1": 1}


def test_empty_and_mixed_same_month():
    assert summarize([])["episode_average"] is None
    t = 2022 * 12
    z = summarize([(t, "a", 1, 1), (t, "b", 0, 1), (t + 1, "a", -1, -1)])
    assert z["month_average"] == -0.125 and z["union_net"] == 0.5
