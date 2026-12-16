import pytest

from scripts.analysis.city_resale_pathvolume import actions, edition, votes


def test_ties_and_absolute_year_over_year_direction():
    data = {a: (0, 3) for a in "abcd"}
    assert not votes(data)
    data["e"] = (-5, 1)
    assert set(votes(data).values()) == {0}
    data.update(e=(-5, -1), f=(1, 4))
    assert votes(data)["e"] == -1 and votes(data)["f"] == 1
    assert actions(["", 0.1, 0.4], 1, -1) == "PBCD"
    assert actions(["", 0.1, 0.2], 1, -1) == "BD"
    assert actions(["", 0.1, 0.4], 0, -1) == "C"


def test_unchanged_initial_day_cutoff_and_no_older_fallback():
    day = "2021-10-12"
    row = {"complete": True, "ready": day, "cities": {"北京": {"mom": 1, "yoy": 2}}}
    data = {"2021-08": row, "2021-07": dict(row, ready="2021-09-11")}
    assert edition(day, {}, data) == (None, None, {})
    row["ready"] = "2021-10-11"
    assert edition(day, {}, data) == ("monthly", "2021-08", {})
    with pytest.raises(ValueError, match="overlapping"):
        edition(day, {"2021-10": {"visible": day}}, data)
    row["complete"] = False
    assert edition(day, {}, data) == (None, None, {})
