import pytest

from scripts.analysis.city_resale_fernfold import (
    crowded,
    majority,
    panels,
    pool,
    separate,
)


def test_tie_and_one_dissent_are_distinct():
    assert not majority([0.7, 0.1, 0.7])
    entries = {
        k: {"p": [[0, 0, p], [0, 0, 0.6]]} for k, p in enumerate([0.7, 0.1, 0.7])
    }
    assert pool(entries)[1] == "D"
    entries[1]["p"][0][-1] = 0.2
    assert pool(entries)[1] == "BD"
    entries[1]["p"][0][-1] = 0.51
    assert pool(entries)[1] == "PBCD"
    entries[2]["p"] = None
    assert pool(entries) == (None, "")


def test_primary_simplified_panel_is_a_control_not_a_fourth_vote():
    row = {"folds": {j: {"p": [[0, 0, 0.6], [0, 0, 0.7]]} for j in "012"}}
    row["folds"]["simple"] = {"p": None}
    separate("primary", row)
    assert row["control"]["p"] is None and row["actions"] == "PBCD"


def test_disjoint_equal_folds_and_crowding_without_looking_at_success():
    names = panels({"other48": list(range(48)), "market16": list(range(48, 64))})
    assert names["2"] == list(range(2, 48, 3))
    with pytest.raises(ValueError, match="independent"):
        panels({"other48": list(range(48)), "market16": list(range(47, 63))})
    rows = [
        {"origin": k, "actions": "P", "net": v, "adverse": -1}
        for k, v in zip("bbaa", [1, 1, -1, -1], strict=True)
    ]
    assert crowded(rows, "P") == ["a", [2, -2, -2], [2, 2, -2]]
