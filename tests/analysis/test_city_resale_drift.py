from itertools import product

import pytest

from scripts.analysis import city_resale_drift as m


def test_interval_votes_include_equal_months():
    for path in product([999, 1000, 1001], repeat=6):
        series = [1]
        for x in path:
            series.append(series[-1] * x / 1000)
        assert m.votes(path, 1) == sum(
            y - x > 1e-12 for j, y in enumerate(series) for x in series[:j]
        )


@pytest.mark.parametrize("s", [-1, 1])
def test_symmetric_and_no_earlier_action(s):
    v = dict.fromkeys(["all", "funds", "sales", "level"], s)
    assert m.calls(-s, [1000 + s] * 6, v)["B"] == s / 2
    for ticks in ([1000 + s] * 5, [1000 + s] * 5 + [1000 + 10 * s], [1000] * 6):
        assert set(m.calls(-s, ticks, v).values()) == {-s}


def test_pace_rejects_same_day_and_january_reset():
    w = {"origin": "2024-07-12", "issued_on": "2024-07-12"}
    old = {
        "observation_month": "2024-02",
        "public_by_day": "2024-03-19",
        **dict.fromkeys(m.FIELDS, 0),
    }
    new = {
        "observation_month": "2024-05",
        "public_by_day": "2024-06-18",
        **dict.fromkeys(m.FIELDS, 2),
    }
    assert m.pace([old, new], w)["all"] == 1
    assert m.pace([old, new | {m.FIELDS[2]: 1}], w)["all"] == 0
    assert m.pace([old, new | {"public_by_day": w["origin"]}], w)["all"] == 0
    assert (
        m.pace(
            [
                old | {"observation_month": "2023-11", "public_by_day": "2023-12-15"},
                new | {"observation_month": "2024-02", "public_by_day": "2024-03-18"},
            ],
            {"origin": "2024-04-12", "issued_on": "2024-04-12"},
        )["all"]
        == 0
    )


def test_preserve_first_event_group():
    assert m.path([990], [1010] * 3, [1011] * 3, -1)["category"] == "gap"
    assert m.path([999], [1010] * 3, [1011] * 3, -1) == {
        "category": "front",
        "follow": True,
        "both": True,
    }
    assert m.path([999], [1001] * 3, [1002] * 3, 0) == {
        "category": "quiet",
        "follow": False,
        "both": False,
    }
