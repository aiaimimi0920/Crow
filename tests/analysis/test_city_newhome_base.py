from datetime import date

import pytest

from scripts.analysis.city_newhome_base import attribution, classify, evidence, project
from scripts.analysis.city_newhome_turn import signal
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("d", [-1, 1])
def test_touching_quarter_bounds_do_not_prove_acceleration(d):
    assert evidence([1000] * 3 + [1000 + d] * 3, d) == (False, True)
    assert evidence([1000 - 2 * d] * 3 + [1000] * 3, d) == (True, False)


def make(count=18):
    m = date(2021, 1, 1)
    day = "2021-02-20"
    cal = {
        add_months(m, -i): {
            "public_by_day": day,
            "ticks": {
                "甲": [
                    997 if 3 <= i <= 5 or 12 <= i <= 14 else 1000,
                    1005 if i == 0 else 1000,
                ]
            },
        }
        for i in range(count)
    }
    e = {
        "city": "甲",
        "major": 1,
        "issued_on": day,
        "changed": ["A", "D"],
        "new": signal(cal, m, "甲", day, 1),
    }
    return m, cal, e


def test_separate_current_move_and_prior_year_rolloff():
    m, cal, e = make()
    f = classify(e, m, cal)
    assert all(f[a] for a in "ABMDKL") and not f["O"]
    for i in range(3, 6):
        cal[add_months(m, -i)]["ticks"]["甲"][0] = 1000
    f = classify(e, m, cal)
    assert not f["B"] and f["D"] and f["K"]
    cal[add_months(m, -14)]["public_by_day"] = "2021-02-21"
    with pytest.raises(ValueError, match="unpublished"):
        classify(e, m, cal)


def test_unknown_is_not_absence_and_is_excluded_from_comparison():
    m, cal, e = make(17)
    f = classify(e, m, cal)
    assert f["K"] is None and f["L"] is None and f["B"]
    t = "2021-02-12"
    choices = {(t, "甲"): f}
    cells = {"甲": {"forecast_pct": {"N": -2, "U": -2}, "observed_sign": 1}}
    rows = project([{"origin": t, "cities": cells}], choices)
    r = attribution(rows, choices, set())
    assert r["cross"]["speed:None"]["net"] == 1
    assert not r["months"] and r["common"]["B"] == 0
    assert r["selection"]["within_D"]["corrected"] == 1
    with pytest.raises(ValueError, match="comparison period"):
        attribution(rows, choices, {t})
