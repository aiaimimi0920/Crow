"""No announcement backdating, no equality flips, no repeated first dose."""

from datetime import date

import pytest

from scripts.analysis.city_resale_edict import latest
from scripts.analysis.city_resale_quotaecho import action, compare
from scripts.analysis.city_resale_twins import profile
from scripts.analysis.run_city_resale_quotaecho import INDEX, ROOT, events


def test_clocks():
    raw = (ROOT / INDEX).read_bytes()
    item = events(raw)["北京"]
    assert item["ready"] == "2021-08-06"
    for day, expected in (
        ("2021-08-05", False),
        ("2021-08-06", False),
        ("2021-08-07", True),
        ("2021-11-06", True),
        ("2021-11-07", False),
    ):
        assert bool(latest([item], date.fromisoformat(day))) == expected
    with pytest.raises(ValueError):
        events(raw + raw.splitlines()[1])
    later = events(raw.replace(b"2021-08-05,2021-08-05", b"2021-08-05,2021-08-09"))
    assert later["北京"]["ready"] == "2021-08-09"


def test_calls():
    event = {"sign": -1, "effective": ""}

    def call(f, limit, first=True):
        return action(profile(f, [1000] * 11 + [1001], limit, event, None)["p"], first)

    assert call(1, 10**33) == "B"
    assert call(1, 10**33 - 1) == "PBD"
    assert call(1, 0, False) == "PB"
    assert call(0, 0) == call(-1, 0) == ""
    event["effective"] = "2021-08-05"
    assert call(1, 0) == "PBCD"


def test_no_control_is_not_a_zero_cost_control():
    w = {
        "origin": "t",
        "rows": {"k": {"edition": "one", "actions": "P", "A": []}},
        "cities": {
            "k": {"observed_pct": -1, "observed_sign": -1, "forecast_pct": {"A": 2}}
        },
    }
    v = compare([w], "A", ["one", "two"])
    assert v["batches"]["one"]["gap"] is None
    assert v["batches"]["two"]["n"] == 0 and not v["passed"]
