"""Check sign disagreement without inadvertently mixing geographic controls."""

from scripts.analysis.city_resale_placepool import smooth


def test_equal_and_opposite_do_not_cross():
    d = smooth({"a": 1, "b": -1, "z": 0}, {"p": ["a", "b", "z"]}, {"a"})
    assert d == {
        "a": {"U": -0.5, "local": -0.5, "R": -0.5},
        "b": {"U": 0.5, "local": 0.5, "R": 0.5},
    }


def test_crossing_needs_more_than_three_times_the_magnitude():
    def pair(b):
        return smooth({"a": 1, "b": b}, {"p": ["a", "b"]}, {"a"})

    assert pair(-3)["a"]["local"] == 0
    assert pair(-4)["a"]["local"] == -1.25


def test_same_side_has_no_opposing_neighbors():
    d = smooth(
        {"a": 1, "b": 2, "c": 3, "d": -7},
        {"p": ["a", "b", "c"], "q": ["d"]},
        {"a", "b"},
    )
    assert "d" not in d and all("R" not in v for v in d.values())
    assert d["a"] == {"local": 0.25, "overall": 0.25, "U": 0.375}
