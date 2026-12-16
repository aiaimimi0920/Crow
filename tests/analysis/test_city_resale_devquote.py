from fractions import Fraction

import pytest

from scripts.analysis.city_resale_devquote import actions, votes
from scripts.analysis.city_resale_devquote_source import bars, reconcile


def test_missing_member_disables_city_and_no_same_day_quote():
    days = [f"2020-03-{j:02d}" for j in range(1, 13)]
    stocks = {k: [dict.fromkeys(days, Fraction(1))] for k in "abcdef"}
    stocks["b"].append({d: Fraction(2) for d in days[1:]})
    stocks["a"] = [
        dict.fromkeys(days[:-1], Fraction(2)),
        dict.fromkeys(days, Fraction(1)),
    ]
    a = votes(days, stocks, days[0], days[-1])
    assert a["sessions"] == days[:-1] and "b" not in a["complete"]
    assert a["votes"]["a"] == [11, 11]
    assert a["votes"]["c"] == [0, 0]
    assert not votes(days, stocks, days[1], days[10])["votes"]
    del stocks["c"]
    assert not votes(days, stocks, days[0], days[-1])["votes"]
    with pytest.raises(ValueError):
        votes(days, stocks, days[1], days[0])


def test_absolute_and_peer_are_distinct():
    assert actions(True, [2, 1]) == "PBCD"
    assert actions(False, [2, 1]) == "D"
    assert actions(True, [0, 1]) == "B"
    assert actions(True, [1, -1]) == "C"
    assert not actions(True, None)


def test_disjoint_or_invalid_quotes_are_not_imputed():
    data = {
        "code": 0,
        "data": {
            "sh600322": {
                "qt": {"sh600322": ["", "name", "600322"]},
                "day": [["2024-12-17", "2.95", "2.72", "2.95", "2.70"]],
            }
        },
    }

    def read():
        return bars(data, "sh600322", "day", "2024-12-01", "2024-12-31")

    assert read() == {"2024-12-17": [295, 272]}
    with pytest.raises(ValueError):
        reconcile(read(), {})
    data["data"]["sh600322"]["day"][0][3] = "2.94"
    with pytest.raises(ValueError):
        read()
