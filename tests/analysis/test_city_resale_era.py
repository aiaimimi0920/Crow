from datetime import date
from itertools import product

import pytest

from scripts.analysis import city_resale_era as era


def test_delete_each_city_including_neutral():
    for votes in product(range(-2, 3), repeat=5):
        assert era.robust(votes) == (
            sum(votes) <= 0 and all(sum(votes) - v <= 0 for v in votes)
        )


def test_exclude_group_and_reverse_voters():
    old = dict.fromkeys(era.ALL, -1)
    now = old.copy()
    k, j = era.MAIN[:2]
    h = era.PEERS[0]
    now[k] = now[j] = now[h] = 1
    groups = {q: q for q in era.MAIN}
    groups[j] = k
    z = era.decide(old, now, groups, era.ALL)
    assert z[k] == {"N": 1, "B": -0.5, "P": 1}
    assert z[h] == {"N": 1, "B": 1}
    now[j] = 0
    now[h] = 0
    assert era.decide(old, now, groups, era.ALL)[h] == {"N": 0, "B": 0}


def test_clock_rejects_late_or_premature():
    w = {
        "origin": "2020-06-12",
        "reference_month": "2020-05",
        "issued_on": "2020-06-15",
    }
    cal = {
        date(2020, m, 1): (date(2020, m + 1, 15), dict.fromkeys(era.ALL, 1001))
        for m in range(3, 7)
    }
    assert all(v > 0 for v in era.local(cal, w, 1).values())
    for m in (3, 6):
        bad = {**cal, date(2020, m, 1): (date(2020, 6, 16 if m == 3 else 14), {})}
        with pytest.raises(ValueError, match="publication"):
            era.local(bad, w, 1)


def test_outcome_starts_next_month():
    cal = {
        date(2020, m, 1): (
            date(2020, m + 1, 15),
            dict.fromkeys(era.ALL, 1010 if m == 5 else 1000),
        )
        for m in range(5, 12)
    }
    w = {
        "origin": "2020-05-12",
        "issued_on": "2020-05-16",
        "label_ready": "2020-12-15",
        "target_month": "2020-11",
    }
    assert set(era.labels(cal, w).values()) == {0}
    with pytest.raises(ValueError, match="outcome"):
        era.labels(cal, {**w, "issued_on": "2020-07-15"})


def test_overlap_does_not_pool_opposite_reversals():
    def row(a, b, city="北京"):
        return list(era.attach("t", {city: {"N": a, "B": b}}, {city: 1}).values())

    left = row(1, -0.5)
    right = row(-1, 0.5)
    z = era.overlap(left, right, "B")
    assert z["opposite"]["left"]["net"] == -1
    assert z["opposite"]["right"]["net"] == 1
    assert z["same"]["left"]["n"] == 0
    with pytest.raises(ValueError, match="unpaired"):
        era.overlap(left, row(1, -0.5, "武汉"), "B")
