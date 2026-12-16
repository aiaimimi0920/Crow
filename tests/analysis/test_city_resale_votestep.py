from fractions import Fraction

import pytest

from scripts.analysis.city_resale_votestep import clock, decide, project


def test_missing_state_keeps_its_status_and_invalid_voter_fails():
    assert project(set(), {1, 2}, 4) == 3
    assert project({0, 1, 2, 3}, {1, 2}, 4) == 1
    with pytest.raises(ValueError, match="unmatched"):
        project({4}, set(), 4)


def test_same_number_of_bears_different_overlap():
    assert project({0}, {0, 1}, 4) == Fraction(8, 3)
    assert project({2}, {0, 1}, 4) == Fraction(4, 3)


def test_repeated_falls_and_target_omission():
    votes = {"a": (-1, -1, -1), "b": (1, -1, 1), "c": (1, 1, 1), "d": (1, 1, 1)}
    flags, proof = decide(votes, "outside")
    assert flags == "PABCD" and proof["model_step"] == "8/3"
    assert decide(votes, "c") == ("", None)
    votes["b"] = (1, -1, -1)
    assert decide(votes, "outside")[0] == "AB"


def test_no_strict_majority_with_flat_vote():
    assert decide({1: (1, -1, 1), 2: (0, 1, 1)}, None) == ("", None)


def test_time_alarm_can_disagree_with_current_model_alarm():
    votes = {"a": (1, -1, -1), "b": (1, -1, 1), "c": (-1, 1, 1), "d": (1, 1, 1)}
    assert decide(votes, None)[0] == "ACD"


def test_future_or_skipped_release_rejected():
    w = {
        "origin": "2024-02-12",
        "reference_month": "2023-12",
        "issued_on": "2024-02-12",
    }
    prev = {"origin": "2024-01-12", "issued_on": "2024-01-12"}
    clock(w, w, w, prev)
    with pytest.raises(ValueError, match="previous"):
        clock(w, w, w, {**prev, "issued_on": w["issued_on"]})
    with pytest.raises(ValueError, match="previous"):
        clock(w, w, w, {**prev, "origin": "2023-12-12"})
    with pytest.raises(ValueError, match="calendars"):
        clock(w, w, {**w, "reference_month": "2024-01"}, prev)
