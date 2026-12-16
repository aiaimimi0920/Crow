import pytest

from scripts.analysis.city_resale_dipcarry import carry, neighbor, overlaps


def test_same_month_cannot_see_revision_or_later_rise():
    a, b, c = "2018-12-12", "2019-01-12", "2019-02-12"
    up = {"k": {"R": 1}}
    down = {"k": {"R": -1}}
    x = {"k": {"actions": "PB"}}
    early = [(a, a, down), (b, b, down), (c, c, up)]
    late = [(a, "2018-12-16", down), (b, "2019-01-15", down), (c, "2019-02-19", down)]
    assert carry(early, late, {a: x, b: x}) == {b: x, c: {}}
    with pytest.raises(ValueError, match="requires initial"):
        overlaps([], late, {}, {})
    with pytest.raises(ValueError, match="consecutive"):
        carry(early[::2], late[::2], {a: x})


def test_neighbor_ties_and_no_substitute():
    cells = {k: {"R": v} for k, v in zip("abcd", [-1, -1.5, -0.5, -1.1], strict=True)}
    assert neighbor(cells, "a", {"c", "b"}) == "b"
    assert neighbor(cells, "a", {"c", "b", "d"}) == "d"
    assert neighbor(cells, "a", set()) is None
