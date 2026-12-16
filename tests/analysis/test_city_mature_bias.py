from datetime import date

import pytest

from scripts.analysis.run_city_mature_bias import adjust, project
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("s", [1, -1])
def test_separate_same_side_and_flip(s):
    z = s * 0.5
    split = adjust(z, [s * 0.5] * 3 + [-s * 4] * 3)
    assert split["M"] * s < 0 and split["B"] == split["N"] == split["X"] == z
    clear = adjust(z, [-s * 4] * 4 + [s * 3] * 2)
    assert clear["B"] == clear["X"] == clear["M"] == -s * 1.5 and clear["N"] == z
    same = adjust(z, [s * 2] * 6)
    assert same["B"] == same["N"] == same["M"] == s * 1.5 and same["X"] == z
    assert adjust(z, [-s] * 6) == dict.fromkeys("BMNX", z)
    assert adjust(0, [s] * 6) == dict.fromkeys("BMNX", 0)


def test_errors_are_non_overlapping_and_exclude_latest_and_unpublished_labels():
    m = date(2023, 1, 1)
    w = {
        "issued_on": "2023-03-12",
        "origin": "2023-03-12",
        "reference_month": "2023-01",
        "target_month": "2023-09",
        "cities": {"a": {"forecast_pct": dict.fromkeys("UQTDZ", 1), "ranks": {}}},
    }
    history = {}
    for i in range(32):
        d = add_months(m, -i)
        history[d] = {
            "target_month": str(d)[:7],
            "label_ready": str(add_months(d, 1).replace(day=16)),
            "cities": {"a": {"forecast_pct": {"Z": 1}, "observed_pct": i + 1}},
        }
    assert project(w, history)["cities"]["a"]["errors"] == [1, 7, 13, 19, 25, 31]
    history[add_months(m, -1)]["label_ready"] = w["issued_on"]
    with pytest.raises(ValueError, match="unpublished"):
        project(w, history)
    assert not project(w, {m: history[m]})["ends"]
