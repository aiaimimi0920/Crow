from scripts.analysis.city_resale_bearexit import classify, trajectories


def test_require_two_majorities_and_minimum_history():
    q = [[3, 2, 2], [4, 3, 3]]
    assert classify(6, True, q) == "PCD"
    assert classify(5, True, q) == "B"
    assert classify(7, False, q) == "C"
    for v in ([2, 2, 2], [4, 2, 3], [4, 3, 2]):
        assert classify(7, True, [v, q[1]]) == "D"


def test_do_not_pair_across_start_of_score_window():
    rows = [
        {"origin": t, "source": "a", "span": 6, "city": "k", "net": v}
        for t, v in (("a", 1), ("b", -1))
    ]
    assert trajectories(rows, True)["pairs"] == {"-1:1": 1}
    assert trajectories(rows[1:], True)["pairs"] == {}
