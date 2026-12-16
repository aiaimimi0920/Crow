from datetime import date

import pytest

from scripts.analysis.city_resale_trail import action, predict
from src.analysis.six_month.contracts import add_months


def test_trail_requires_matching_horizons_not_two_separate_majorities():
    p, v = action(-1, 1, 1, [1, 1, -1, -1, 1], [990, 990, 1010, 1010, 1001])
    assert v["path"] == [1, 1, 1, 1, 1]
    assert p["B"] == 0.5 and p["C"] == -1
    p, v = action(-1, 1, 1, [-1, -1, 1, 1, 1], [980, 990, 1010, 1010, 1001])
    assert v["votes"] == 2
    assert p["B"] == -1 and p["P"] == p["F"] == 0.5


def test_no_recursive_delay_or_flat_flip():
    for n in (0, 1):
        p, v = action(n, 1, 1, [], [])
        assert v is None and set(p.values()) == {n}
    p, _ = action(-1, 1, 0, [1] * 5, [1001] * 5)
    assert p["D"] == p["L"] == 0.5 and p["B"] == -1


@pytest.mark.parametrize("gap", [1, 2])
def test_paths_end_at_last_published_price_and_exclude_same_group(gap):
    m = date(2020, 6, 1)
    t = add_months(m, gap)
    info = {
        "origin": str(t.replace(day=12)),
        "reference_month": "2020-06",
        "issued_on": str(t.replace(day=18)),
    }
    ids = {"a": 0, "b": 0, "c": 1}
    history = {add_months(m, j): dict.fromkeys(ids, 1) for j in range(-5, gap)}
    cal = {
        add_months(m, j): {
            "public_by_day": info["issued_on"],
            "ticks": {k: [1001] for k in ids},
        }
        for j in range(-4, 1)
    }
    values = {"a": -1, "b": -1, "c": 1}
    calls = predict(cal, ids, info, history, values)
    assert calls["a"][0]["B"] == 0.5
    del history[add_months(m, -5)]
    assert predict(cal, ids, info, history, values)["a"][0]["B"] == -1
    history[add_months(m, -5)] = dict.fromkeys(ids, 1)
    cal[m]["public_by_day"] = str(t.replace(day=19))
    with pytest.raises(ValueError, match="unpublished"):
        predict(cal, ids, info, history, values)
