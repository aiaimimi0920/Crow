from collections import Counter
from datetime import date

import pytest

from scripts.analysis.city_resale_rollpath import Clock, diagnostics, predict, state
from scripts.analysis.city_resale_turnfern import periods


def test_fast_updates_before_outcome_and_strict_release():
    q = Clock()
    q.advance("2020-01-12", "2020-01-12", "2019-11", {}, {})
    x = (1, False, False, True, False)
    q.recent["甲"] = x
    q.advance("2020-02-12", "2020-02-12", "2019-12", {"甲": {"R": -1}}, {})
    assert q.fast[x] == {2: 1} and not q.slow
    q.advance("2020-09-12", "2020-09-12", "2020-07", {}, {})
    assert not q.slow
    cal = {m: (date(2020, 10, 12), {"甲": 999}) for m in periods("2020-01-12")}
    with pytest.raises(ValueError, match="unavailable"):
        q.advance("2020-10-12", "2020-10-12", "2020-08", {}, cal)
    q.advance(
        "2020-10-12",
        "2020-10-12",
        "2020-08",
        {},
        {m: (date(2020, 9, 1), p) for m, (_, p) in cal.items()},
    )
    assert q.slow[x] == q.slow[1] == {3: 1}


def test_mixture_and_equal_threshold():
    x = (-1, True, True, True, True)
    fast = {-1: Counter({0: 1, 2: 3}), x: Counter()}
    slow = {-1: Counter({0: 1, 3: 1}), x: Counter()}
    assert predict(x, fast, slow, 11) is None
    assert predict(x, fast, slow, 12) == ("PCD", [0.75, 0.5, 0.75, 0.5])
    slow[-1] = Counter({1: 1, 2: 1})
    assert predict(x, fast, slow, 12) == ("CD", [0.25, 0.5, 0.75, 0.5])
    slow[-1] = Counter({0: 1})
    assert predict(x, fast, slow, 12) is None


def test_projection_and_last_unknown():
    assert state("甲", {"R": 1, "J": 0}, {"甲": [1001, 999]}, Counter({-1: 2}), 4) == (
        1,
        False,
        True,
        True,
        False,
    )
    v = diagnostics(
        [
            {
                "actions": "P",
                "net": 1,
                "half": 0,
                "p": [0.75, 0.5, 0.75, 0.5],
                "next": None,
            }
        ]
    )
    assert v["f"] == [None, None] and v["known"] == 0
    assert v["w"] == [0.0625, 0.25] and v["unknown"]["P"] == [1, 1, 1, 0]
