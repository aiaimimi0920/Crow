from scripts.analysis.city_resale_blindwave import count, flags, selection


def test_rebuild_votes_only_within_the_other_groups():
    switches = dict.fromkeys("abxz", 1)
    old = dict.fromkeys("abcxyz", (1, 1))
    after = {**old, "c": (-1, -1)}
    commercial = dict.fromkeys("abcxyz", (1, 0))
    assert count("abc", 1, switches, old, after, commercial) == (2, 2)
    for k in "xyz":
        old[k] = (-1, -1)
        commercial[k] = (1, 1)
    assert count("abc", 1, switches, old, after, commercial) == (2, 2)
    assert count("abc", -1, switches, old, after, commercial) == (0, 0)
    assert count("abcxyz", 1, switches, old, after, commercial) == (0, 4)


def test_one_spare_vote_is_required():
    for yes, n in [(0, 0), (1, 1), (2, 3), (3, 5)]:
        assert not flags(yes, n, True)["B"]
    assert flags(3, 4, False) == {
        "B": True,
        "D": False,
        "A": True,
        "I": False,
        "E": True,
    }


def test_expectation_conditions_on_direction_and_drops_whole_month():
    def c(s, y):
        return {"forecast_sign": {"B": s}, "observed_sign": y}

    z = selection(
        {(1, 1): [c(-1, -1), c(1, 1)], (1, -1): [c(1, 1)], (2, 1): [c(-1, 1)]}, "B"
    )
    assert z["expected"] == 0 and z["actual"] == 1 and z["mixed"] == 1
    assert z["monthly"] == {1: 2, 2: -1} and z["drop_one"] == -1
