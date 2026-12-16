from scripts.analysis.run_city_band_speed import ballot, count, decide, speed


def test_acceleration_can_precede_a_rise_without_rounding():
    assert speed([998, 998, 999]) == 1
    assert speed([999, 1001, 1000]) == 1
    assert speed([998, 998, 998]) == 0
    rows = [
        {"new": {"a": [x, x, 990]}, "old": {"a": [x, 990, x]}, "overall": {"a": x}}
        for x in (995, 997, 998)
    ]
    assert ballot(rows, "a", [997, 999, 995]) == (1, 1, -1, 1)
    rows[0]["old"]["a"][0] = None
    assert ballot(rows, "a", [997, 999, 995]) is None


def test_distinct_majorities_do_not_count_as_joint_support():
    groups = dict(enumerate("aabbbb"))
    both = (-1, -1, 1, 1)
    votes = dict(enumerate([both, both, both, both, (1, -1, 1, 1), (-1, 1, 1, 1)]))
    counts = count(votes, groups, "a", -1)
    assert counts["B"] == 2 and counts["outside"] == 4
    p = decide(2, -1, counts)["forecast_pct"]
    assert p["B"] == p["total"] == 2 and p["W"] == -1
    votes[4] = None
    assert not decide(2, -1, count(votes, groups, "a", -1))["flip"]
    votes[5] = both
    q = count(votes, groups, "a", -1)
    assert decide(2, -1, q)["flip"]
    assert not decide(-2, -1, q)["flip"]
    assert not decide(0, -1, q)["flip"]
