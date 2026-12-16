from datetime import date
from fractions import Fraction as Q

import pytest

from scripts.analysis.city_resale_pathcert import (
    at,
    bounds,
    certify,
    flags,
    shortest,
    side,
)


def test_forward_reverse_edge_orientation():
    assert bounds([(1001, None)]) == [(Q(2001, 2000), Q(2003, 2000)), (1, 1)]
    assert side(1, 2) == side(Q(999, 1000), 1) == 0
    assert side(Q(998, 1000), Q(999, 1000)) == -1


def test_cycle_inconsistent_only_with_link():
    data = ((1000, 1000),) * 17 + ((1000, 1010),)
    assert certify(data) == {"state": "conflict"}
    assert certify(data[:-1] + ((1000, 1000),))["joint"] == [0] * 4


def test_exact_tie_cycle_and_unreachable():
    assert shortest([(0, 1, Q(2, 3)), (1, 0, Q(3, 2))], 2) == [Q(3, 2), 1]
    assert shortest([(0, 1, Q(2, 3)), (1, 0, Q(1499, 1000))], 2) is None
    with pytest.raises(ValueError, match="unreachable"):
        shortest([], 2)


def test_only_mature_links():
    rows = ((1000, None),) * 11 + ((1000, 1000),) * 7
    assert certify(rows)["state"] == "ok"
    with pytest.raises(ValueError, match="invalid"):
        certify(rows[:-1] + ((1000, None),))
    with pytest.raises(ValueError, match="incomplete"):
        certify(rows[:-1])


def test_certification_requires_new_evidence():
    o = {"state": "ok", "joint": [0, 1, 0, -1], "monthly": [0, 1, 0, 0]}
    assert flags(o, 1) == "PAC"
    assert flags(o, 0) == flags(o, -1) == ""
    assert flags({**o, "monthly": [0, 1, 0, -1]}, 1) == "AB"
    assert flags({**o, "monthly": [0, 0, 0, -1]}, -1) == "D"
    assert flags({"state": "conflict"}, 1) == ""


def test_publication_day_uses_only_vintage():
    book: dict[date, dict] = {
        date(y, m, 1): {
            "public_by_day": f"{y}-{m:02d}-10",
            "ticks": {"北京": [1000, 1000]},
        }
        for y in (2013, 2014)
        for m in range(1, 13)
    }
    assert at(book, date(2014, 5, 1), "北京", "2014-06-11") == {"state": "short"}
    with pytest.raises(ValueError, match="future"):
        at(book, date(2014, 6, 1), "北京", "2014-06-09")
    key = date(2014, 6, 1)
    old = at(book, key, "北京", "2014-06-10")
    book[date(2014, 7, 1)]["ticks"]["北京"] = [900, 990]
    assert old == at(book, key, "北京", "2014-06-10")
    assert old["state"] == "ok"


def test_tighter_than_product_without_changing_published_ticks():
    rows = ((1000, 1000),) * 11 + ((1000, 1004),)
    result = bounds(rows)
    assert result[0] == (Q(2007, 2000), Q(2009, 2000))
    assert result[3][0] > 1
    assert rows[-1] == (1000, 1004)
