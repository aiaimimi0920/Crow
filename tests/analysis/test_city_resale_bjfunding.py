"""Only released, comparable Beijing evidence may change a call."""

from datetime import date

import pytest

from scripts.analysis.city_resale_bjfunding import allocation, calls, evidence, prepare


def day(n):
    return date(2020, 2, n)


def test_open_and_closed_publication_boundaries():
    rows = [
        (day(2), "a", -1, None, None),
        (day(12), "b", 1, date(2020, 1, 1), (1, "home")),
    ]
    first = evidence(rows, day(1), day(2), day(12), 0)
    assert first["speed"] == -1 and first["status"] == "late" and not first["home"]
    second = evidence(rows, day(1), day(2), day(13), 0)
    assert second["conflict"] and not second["speed"] and second["home"] == 1
    assert evidence(rows, day(1), day(12), day(14), 0)["reports"] == ["b"]
    assert evidence(rows, day(1), day(2), day(19), 7)["volume"] == 0


def test_neutral_conflict_and_turn():
    r = evidence(
        [(day(3), "a", 0, None, None), (day(4), "b", 1, None, None)],
        day(1),
        day(2),
        day(12),
        0,
    )
    assert r["conflict"] and r["speed"] == 0
    r.update(speed=1, days=1, volume=1, home=0)
    assert calls(r, day(1), None, "two") == {"P": 0, "B": 0, "C": 0, "D": 1}
    assert calls(r, day(1), (date(2019, 8, 1), -1), "turn")["P"] == 1
    assert not calls(r, day(1), (date(2019, 7, 1), -1), "turn")["P"]


def test_no_early_report_or_bad_timestamp():
    r = evidence(
        [(date(2020, 1, 31), "a", None, date(2020, 1, 1), (1, "home"))],
        day(1),
        day(1),
        day(15),
        0,
    )
    assert r["status"] == "early" and not r["volume"]
    with pytest.raises(ValueError):
        prepare({"bad": {"published": "2020-02-01", "retrieved": "2020-02-01"}})


def test_allocation_including_flat():
    q = allocation([(1, 1), (-1, -1), (-1, 0)])
    assert q["hits"] == 2 and q["at_least"] == 1 and q["total"] == 3
