from datetime import date

import pytest

from scripts.analysis.city_resale_localstride import audit, connected, restore
from src.analysis.six_month.contracts import add_months


def sample(moves):
    rows = []
    for i in range(18):
        t = str(add_months(date(2021, 12, 1), i))
        f = {"N": -1, "J": -1, "S": 1 if i in moves else -1}
        c = {
            "forecast_pct": f,
            "forecast_sign": f,
            "observed_pct": 2,
            "observed_sign": 1,
            "reverse": True,
        }
        rows.append({"origin": t, "cities": {"x": c}})
    return rows


def test_transitive_overlap_and_exact_six_month_gap():
    rows = sample({0, 5, 10, 16})
    a = audit(rows)
    assert [b["n"] for b in a["blocks"]] == [3, 1]
    assert a["drop_best"] == 1
    assert a["wins"]["S-J"] == 3
    assert a["phases"][5]["pairs"]["S-J"]["net"] == 1
    assert a["phases"][3]["pairs"]["S-J"]["net"] == 2
    assert connected(sample(set())) == []


def test_duplicate_or_unknown_actions_are_not_ignored():
    e = ["2021-12-01", "x", "S", 1]
    with pytest.raises(ValueError, match="duplicate"):
        restore([], {}, [e, e])
    with pytest.raises(ValueError, match="unmatched"):
        restore([], {}, [e])
