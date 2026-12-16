from scripts.analysis.city_resale_regimeedge import flags, shared


def test_one_below_majority_is_not_same_as_a_tie():
    assert flags(51, 24, True, 42) == "B"
    assert flags(51, 25, True, 42) == "PBCD"
    assert flags(51, 26, True, 51) == "PABCD"
    assert flags(52, 25, True, 52) == "B"
    assert flags(52, 26, True, 52) == "PBD"
    assert flags(52, 27, True, 52) == "PABCD"


def test_guard_and_unmatched():
    assert flags(51, 51, False, 42) == ""
    assert flags(51, 25, True, 0) == "D"
    assert flags(51, 24, True, 0) == ""


def test_shared_events_only_count_identical_city_and_month():
    def data(events):
        return {"audit": {"group": {"events": events}}}

    groups = {
        "initial": data({"2020-01": {"a": [1, True], "b": [1, True]}}),
        "revision": data({"2020-01": {"b": [-1, False]}, "2020-02": {"a": [1, True]}}),
    }
    assert shared(groups, "group") == 1
