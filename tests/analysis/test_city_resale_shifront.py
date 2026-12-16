"""Check both the trading clock and the combinatorics of the offline diagnostic."""

import pytest

from scripts.analysis.city_resale_shifront import ceiling, outside, warning


def test_extrema():
    past = [[-6, -8]] * 12
    assert warning([-6, -9], past, -1)["actions"] == "CD"
    assert warning([-7, -9], past, -1)["actions"] == "PBCD"
    assert warning([-7, -9], past[:-1], -1)["actions"] == ""
    assert warning([-2, -9], past, -1) is None
    assert warning([-7, -9], past, 1) is None
    with pytest.raises(ValueError):
        warning([8, 5], past, 0)


def test_matching_reroutes_and_binds_equal_points():
    def row(x, y, v):
        return {"strength": [x, y], "net": v}

    rows = [row(4, 4, 1), row(5, 5, 1), row(5, 5, -1), row(4, 6, -1)]
    assert ceiling(rows) == 0
    assert ceiling(rows[:-1]) == 1
    assert ceiling(rows + [row(7, 3, 1), row(8, 4, 0)]) == 1
    assert ceiling([]) == 0


def test_overlap_edges():
    dates = [
        "2014-06",
        "2014-07",
        "2015-10",
        "2015-11",
        "2016-08",
        "2016-09",
        "2017-08",
        "2017-09",
    ]
    assert [outside({"origin": t + "-12"}) for t in dates] == [
        True,
        False,
        False,
        True,
    ] * 2
