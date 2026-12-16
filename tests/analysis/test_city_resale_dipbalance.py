import pytest

from scripts.analysis.city_resale_dipbalance import concentration, plan, stress


def test_tie_break_and_removing_a_negative_turn():
    votes = [{"a": -1, "b": 1, "c": -1}, {"x": 1}]
    assert plan(votes, "a", 0, [[1, 1], [1, 0]]) == {
        "actions": "PC",
        "changes": ["b"],
        "self_effect": True,
    }
    votes[0]["d"] = -1
    assert plan(votes, "a", 0, [[1, 2], [1, 0]])["changes"] == ["c", "d"]
    assert plan([{"a": -1}, {"x": 1}], "a", 0, [[0, 0], [1, 0]])["changes"] == ["x"]
    assert (
        plan([{"a": -1, "y": 1}, {"x": 1}], "a", 0, [[1, 0], [1, 0]])["actions"]
        == "PBCD"
    )
    with pytest.raises(ValueError, match="ballots"):
        plan(votes, "a", 0, [[1, 1], [1, 0]])


def test_largest_return_removed_only_once():
    from datetime import date

    cal = {
        date(2019, i, 1): (None, {"a": v})
        for i, v in enumerate([1001, 1001, 1000, 1000, 1000, 1000], 2)
    }
    assert stress(cal, "a", "2019-01-12") == {"delete": 1, "both": -1}


def test_skip_windows_and_added_actions():
    months = [f"{year}-{m:02d}-12" for year in (2019, 2020, 2021) for m in range(1, 13)]
    rows = [
        {
            "city": "a",
            "origin": months[i],
            "net": y,
            "group": "A",
            "changes": ["b"],
            "actions": a,
            "self_effect": False,
            "adverse": y,
            "delete": y,
            "both": y,
        }
        for i, y, a in [(1, 1, "P"), (25, 1, "P"), (26, -1, "")]
    ]
    c = concentration(rows, months, {"a", "b"})
    assert c["drop"] == {"12": 1, "24": 1}
    assert c["effects"]["b"]["net"] == -1
    assert c["exclude"]["2020-12"]["n"] == 1
