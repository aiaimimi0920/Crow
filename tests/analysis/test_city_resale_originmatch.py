import pytest

from scripts.analysis.city_resale_originmatch import (
    assign,
    nearest,
    opportunity,
    paired,
)


def row(n, treated, fund=False, amount=1):
    old = dict.fromkeys("NUXZBLJA", n)
    late = old.copy()
    if treated:
        old["A"] = -n
    if fund:
        late["U"] = late["A"] = -n
    return opportunity(-n, old, late, [-n] * 3 if fund else None, amount)


def test_do_not_match_different_sides_or_funding_states():
    pool = {1: row(1, True), 2: row(-1, False), 3: row(1, False, True)}
    assign(pool)
    assert [r["actions"] for r in pool.values()] == ["B", "", "D"]
    pool.update({4: row(1, False), 5: row(1, True, True)})
    assign(pool)
    assert pool[1]["actions"] == "PB" and pool[3]["actions"] == "CD"


def test_reversal_gaps_are_stratum_weighted_and_ties_shared():
    pool = {
        1: row(1, True, amount=0.2),
        2: row(1, False, amount=0.1),
        3: row(1, False, amount=0.3),
    }
    assign(pool)
    for i, r in pool.items():
        r.update(origin="2020-03-12", previous=1, current=1 if i == 2 else -1)
    assert nearest([pool[1]], [pool[2], pool[3]]) == 0.5
    other = [dict(pool[i], origin="2022-01-12", others=1, current=1) for i in (1, 2)]
    result = paired([*pool.values(), *other])
    assert result["current"]["gap"] == 0.25
    assert result["current"]["drop_year"] == 0
    assert result["previous"]["gap"] == 0
    assert paired([])["current"] is None
    with pytest.raises(ValueError):
        paired([pool[1]])
