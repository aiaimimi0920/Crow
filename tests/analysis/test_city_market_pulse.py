from datetime import date

import pytest

from scripts.analysis.city_market_pulse import (
    calls,
    pulse,
    replay,
    score_months,
    warning,
)
from src.analysis.six_month.contracts import add_months

DAY = "2024-08-15"
M = date(2024, 7, 1)


def basket(d):
    new, resale = {}, {}
    for i in range(7):
        m = add_months(M, -i)
        new[m] = {
            "public_by_day": DAY,
            "ticks": {"甲": [1000, 1000 if i else 1000 + d * 5]},
        }
        resale[m] = {
            "public_by_day": DAY,
            "ticks": {"甲": [1000 + (-d if i else d), 1000]},
        }
    return new, resale


@pytest.mark.parametrize("d", [-1, 1])
def test_old_quarter_excludes_current_and_unconfirmed_vote_is_symmetric(d):
    new, resale = basket(d)
    z = pulse(M, DAY, new, resale, {"乙"})
    assert z["balance"] == [-d, d, d]
    assert z["alerts"] == dict.fromkeys("BIJ", d)
    new[M]["ticks"]["甲"][1] = 1000 + d * 2
    assert pulse(M, DAY, new, resale, {"乙"})["alerts"] == {"B": 0, "I": d, "J": 0}
    new[M]["ticks"]["甲"][1] = 1000 + d * 5
    new[M]["ticks"]["甲"][0] = 1000 + d * 3
    assert pulse(M, DAY, new, resale, {"乙"})["V"] == 0


def test_ties_missing_history_and_unpublished_sources():
    new, resale = basket(1)
    assert warning(0, 1, 1, True) == dict.fromkeys("BIJ", 0)
    assert warning(-1, 0, 1, True) == {"B": 0, "I": 0, "J": 1}
    with pytest.raises(ValueError, match="invalid signal"):
        pulse(M, DAY, new, resale, {"甲"})
    new[add_months(M, -6)]["public_by_day"] = "2024-08-16"
    with pytest.raises(ValueError, match="unpublished"):
        pulse(M, DAY, new, resale, {"乙"})
    del new[add_months(M, -6)]
    assert pulse(M, DAY, new, resale, {"乙"})["alerts"] == dict.fromkeys("BIJ", 0)
    resale[add_months(M, -3)]["public_by_day"] = "2024-08-16"
    with pytest.raises(ValueError, match="unpublished"):
        pulse(M, DAY, new, resale, {"乙"})


def test_branch_controls_and_zero_coverage():
    alerts = warning(-1, 1, 1, True)
    p = calls(-2, -1, 1, alerts)
    assert p["R"] == p["W"] == 1 and p["B"] == p["D"] == -2
    assert set(calls(0, 1, 1, alerts).values()) == {0}
    q = calls(-2, 1, -1, alerts)
    assert q["B"] == 1 and q["H"] == -1 and q["T"] == -2


def test_outcome_free_predictions_and_month_not_city_counts():
    new, resale = basket(1)
    groups = {"乙": "a", "丙": "a", "丁": "b"}
    cal = {
        m: {"public_by_day": DAY, "ticks": dict.fromkeys(groups, r["ticks"]["甲"])}
        for m, r in new.items()
    }
    w = {
        "origin": "2024-08-12",
        "cities": {
            k: {"forecast_pct": {"N": n, "U": n}}
            for k, n in zip(groups, [-2, -2, 2], strict=True)
        },
    }
    clock = {w["origin"]: {"issued_on": DAY, "reference_month": "2024-07"}}
    rows, trace = replay([w], clock, groups, cal, (new, resale))
    cells = rows[0]["cities"]
    assert trace[0]["N"] == -1 and trace[0]["outside"]["a"] == 1
    assert cells["乙"]["forecast_sign"]["B"] == 1
    for c in cells.values():
        c["observed_sign"] = 1
    q = score_months(rows, trace, groups)["totals"]
    assert q["turns"] == q["B_right"] == q["B_hits"] == 1 and q["alert_net"] == 2
    assert q["true_turn_net"] == q["true_turn_ceiling"] == 2
    for c in cells.values():
        c["observed_sign"] = -1
    q = score_months(rows, trace, groups)["totals"]
    assert q["B_wrong"] == 1 and q["alert_net"] == -2 and q["alert_ceiling"] == 0
