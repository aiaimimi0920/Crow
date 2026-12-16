from datetime import date

import pytest

from scripts.analysis import city_resale_turnlease as m


def test_two_strict_quarters_not_one_half():
    assert m.side([999] * 6, 1)
    assert m.side([1001] * 6, -1)
    assert not m.side([990] * 3 + [999, 1000, 1000], 1)
    assert not m.side([1000] * 3 + [1010] * 3, -1)
    with pytest.raises(ValueError):
        m.side([998] * 5, 1)


def test_one_chance_uses_original_calls():
    votes = dict.fromkeys("PABC", True)
    assert m.decide(1, 1, -1, votes) == "PABD"
    assert m.decide(-1, -1, 1, votes) == "CD"
    for signs in [(1, -1, -1), (0, 1, -1), (1, 1, 1), (1, 1, 0)]:
        assert not m.decide(*signs, votes)


def test_same_cities_must_be_down_in_both_quarters():
    keys = ["甲", "乙", "丙", "丁"]
    cal = {
        date(2023, i, 1): (
            date(2023, i + 1, 14),
            {
                "甲": 999,
                "乙": 999,
                "丙": 997 if i <= 3 else 1001,
                "丁": 1001 if i <= 3 else 997,
            },
        )
        for i in range(1, 7)
    }
    t = "2023-08-12"
    assert m.ballots(cal, t, keys)["甲"] == {
        "A": True,
        "P": False,
        "B": True,
        "C": False,
    }
    assert not m.ballots(cal, t, [*keys, "戊"])
    cal[date(2023, 6, 1)] = (date(2023, 8, 12), dict.fromkeys(keys, 999))
    with pytest.raises(ValueError, match="late release"):
        m.ballots(cal, t, keys)


def test_stress_is_not_a_new_holdout():
    log = [
        {"origin": t, "city": k, "flags": "PBD", "net": 1, "lower": -1, "delta": -1}
        for t, k in (("2024-11-12", "甲"), ("2025-01-12", "乙"))
    ]
    z = m.audit(log, ["甲", "乙"], {"甲"})
    assert z["all"]["P"]["drop"] == 0
    assert z["outside"]["P"]["net"] == 1
    assert z["without_q4"]["P"]["adverse"] == -1
