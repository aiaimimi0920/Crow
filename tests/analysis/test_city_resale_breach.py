from datetime import date

import pytest

from scripts.analysis.city_resale_breach import choose, evidence, replay


def test_exclude_full_group_and_keep_flat_in_denominator():
    ids = {"a": 0, "b": 0, "c": 1, "d": 1, "e": 1, "f": 2, "g": 2}
    old = dict.fromkeys(ids, 1)
    old["g"] = -1
    moves = dict.fromkeys(ids, -1)
    moves.update(e=0, f=1)
    current = dict.fromkeys(ids, -1)
    stats = evidence(ids, old, current, moves, 0, 1)
    assert stats == (4, 2, 4, 5, 3)
    assert choose(2, (True, *stats)) == {"S": 2, "L": -1, "G": 2, "M": -1, "D": 2}


def test_joint_alarm_requires_local_and_minimum_three():
    assert choose(-1, (True, 2, 2, 2, 8, 2))["S"] == -1
    assert choose(-1, (False, 3, 2, 2, 8, 2))["S"] == -1
    assert choose(-1, (True, 3, 2, 1, 8, 2)) == {
        "S": 0.5,
        "L": 0.5,
        "G": 0.5,
        "M": -1,
        "D": -1,
    }


def test_read_only_partial_path_and_no_future_label():
    ids = {"a": 0, "b": 1, "c": 1, "d": 1}

    def row(t, m, day):
        return {
            "origin": t,
            "reference_month": m,
            "issued_on": day,
            "cities": {
                k: {
                    "forecast_sign": {"A": 1, "X": 1},
                    "forecast_pct": {"A": 1, "X": 1, "U": 1},
                }
                for k in ids
            },
        }

    rows = [
        row("2020-01-12", "2019-12", "2020-01-18"),
        row("2020-05-12", "2020-04", "2020-05-18"),
    ]
    book = {
        date(2020, m, 1): {
            "public_by_day": "2020-05-18",
            "ticks": {key: [999] for key in ids},
        }
        for m in (2, 3, 4)
    }
    out = replay(rows, book, ids)
    assert out[0]["cities"]["a"]["breach"] is None
    assert out[1]["cities"]["a"]["forecast_pct"]["S"] == -0.5
    rows[1]["cities"]["a"]["forecast_sign"]["X"] = -1
    rows[1]["cities"]["a"]["forecast_pct"]["X"] = -1
    assert replay(rows, book, ids)[1]["cities"]["a"]["breach"] is None
    book[date(2020, 4, 1)]["public_by_day"] = "2020-05-19"
    with pytest.raises(ValueError, match="unpublished"):
        replay(rows, book, ids)
