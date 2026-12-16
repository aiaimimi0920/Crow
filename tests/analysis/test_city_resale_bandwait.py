from itertools import product

import numpy as np
import pytest

from scripts.analysis.city_resale_bandwait import (
    bucket,
    ceiling,
    choose,
    first,
    flags,
    joint,
    timing,
)


def test_only_first_simultaneous_confirmation_no_future_data():
    rows = [[1001, 1000, 999], [1000, 1001, 1000], [999, 1000, 1001]]
    assert first(rows[:2], 1) is None
    e = first(rows, 1)
    assert e == {"age": 2, "side": 1, "band": 0, "retreat": True}
    assert flags(e) == "AB"
    assert first(rows + [[1002] * 3], 1) is None
    assert first([rows[0], [None, 1001, 1000], rows[2]], 1) is None


def test_compound_not_sum_and_flat_is_not_retreat():
    rows = [[999, 1000, 1000], [1000, 1001, 999], [1000, 999, 1000]]
    assert flags(first(rows, -1)) == "PA"
    assert flags(first(rows[:2], -1)) == ""
    assert flags(first([rows[0], [1000, 999, 999]], -1)) == "PAC"
    assert flags(first([rows[0], [1000] * 3, *rows[1:]], -1)) == "PAD"


def test_latest_vs_latest_eligible_and_flat():
    rows = [[1001, 1000, 1000], [1000, 999, 1002], [999, 1002, 999]]
    latest, action = choose(rows, [-1, 1, -1])
    assert latest["age"] == 1 and latest["side"] == -1
    assert action["age"] == 2 and action["side"] == 1
    assert choose(rows, [-1, 1, 0]) == (latest, None)
    assert choose(rows, [0, 0, 1]) == (None, None)
    with pytest.raises(ValueError):
        choose(rows, [-1])


def test_shifted_target_not_the_old_label():
    e = {"side": 1, "age": 1}
    seq = [
        {"cities": {"k": {"observed_sign": 1, "latest": None}}},
        {
            "cities": {
                "k": {
                    "latest": e,
                    "action": None,
                    "observed_sign": -1,
                    "forecast_sign": {"J": 1},
                }
            }
        },
    ]
    got = timing(seq, ["k"])["absorbed"]
    assert got["old_net"] == 1 and got["new_net"] == -1 and got["changed"] == 1


def test_shared_switches_and_year_removal():
    assert {
        bucket({"age": a, "side": s, "retreat": r})
        for a, s, r in product((1, 2, 3), (-1, 1), (False, True))
    } == set(range(12))
    x, y = np.eye(12, dtype=int)[:2]
    result = ceiling({"a": 3 * x, "b": 2 * y, "c": x - y})
    assert result["best"] == 5 and result["after_two_years"] == 1
    t = {"hits": [x, -y], "absolute_error_delta": [x, -x]}
    assert joint([t]) == [2048, 1024, 0]
    assert joint([t, {**t, "hits": [-x, y]}]) == [0, 0, 0]
