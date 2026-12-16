import pytest

from scripts.analysis.city_resale_vetoshare import (
    changes,
    matched,
    quotes,
    share,
    spread,
)


def test_donor_fraction_excludes_own_group_and_evaluation_groups():
    groups = {
        "a": "primary",
        "b": "primary",
        "c": "external",
        "d": "fresh",
        "e": "wide",
        "f": "wide",
        "g": "fresh",
    }
    pool = {
        "a": False,
        "b": True,
        "c": True,
        "d": True,
        "e": False,
        "f": True,
        "g": False,
    }
    allowed = {"wide", "fresh"}
    assert share(pool, groups, allowed)["a"] == {
        "B": False,
        "H": True,
        "P": False,
        "R": True,
    }
    assert share(pool, groups, allowed)["g"]["B"] is False
    pool.pop("g")
    assert share(pool, groups, allowed)["a"]["B"]
    assert "d" not in share(pool, groups, allowed)


def test_no_donor_is_not_a_negative_control():
    assert not share({"a": False}, {"a": "one"}, {"two"})["a"]["P"]
    pool = {"a": False, "b": False, "c": False}
    assert share(pool, {"a": "one", "b": "two", "c": "two"}, {"two"})["a"]["P"]


@pytest.mark.parametrize(
    "a,votes,tag",
    [(1, None, "price"), (-1, [1, 1, 1, 0], "fund"), (1, [1, 1, 1, 0], "both")],
)
def test_initial_reconstruction(a, votes, tag):
    old = {"first": 1, "N": -1, "A": a}
    assert changes({"N": -1, "J": 1, "A": 1}, True, old, votes) == [(tag, "A", "N")]
    with pytest.raises(ValueError, match="initial"):
        changes({"N": -1, "J": -1, "A": -1}, True, old, votes)


def test_cancelled_revision_is_not_two_net_rescues():
    s = {"N": 1, "A": -1, "X": 1, "D": 1, "L": 1, "J": 1}
    assert changes(s, False, None, None) == [("roll", "A", "N"), ("relay", "X", "A")]
    s["L"] = -1
    with pytest.raises(ValueError, match="level"):
        changes(s, False, None, None)


def test_same_month_blind_choice_and_repeated_quote():
    def cell(y, j):
        return {"switch": 1, "forecast_sign": {"N": 1, "J": j}, "observed_sign": y}

    w = {"reference_month": "2020-12", "cities": {"a": cell(-1, -1), "b": cell(1, 1)}}
    z = matched([w], "J", "N")
    assert (z["pool"], z["chosen"], z["net"], z["expected"], z["partial"]) == (
        2,
        1,
        1,
        0,
        1,
    )
    x = {**w, "cities": {"a": cell(1, -1)}}
    assert quotes({"initial": [w], "revision": [x]}) == {
        "unique": 1,
        "repeated": 1,
        "net": 0,
    }
    assert spread([(0, "a", 1), (2, "a", 1), (12, "b", 1)])["omit_year"] == 1
