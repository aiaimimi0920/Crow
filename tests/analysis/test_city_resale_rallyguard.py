from datetime import date

import pytest

from scripts.analysis.city_resale_rallyguard import decide, earliest, strength
from src.analysis.six_month.contracts import add_months


def proof(annual=1040, new=1010, first=1000, months=12):
    m = date(2020, 12, 1)

    def table(y, base):
        return {
            add_months(m, -i): {
                "public_by_day": "2021-01-15",
                "ticks": {"甲": [base if i == 11 else 1000, y]},
            }
            for i in range(months)
        }

    return strength(
        (table(annual, first), table(new, 1000)),
        m,
        "甲",
        "2021-01-15",
        {"甲": (annual, annual - new), "乙": (990, -5)},
    )


def test_protect_local_lead_not_one_tick_gap():
    a = decide(2, 2, -1, 1, 39, 39, 51, proof())
    assert a["P"] == a["R"] == 2 and a["D"] == -1
    assert not proof(1011)["up"]


def test_base_rolloff_can_erase_a_lead():
    p = proof(first=1060)
    assert p["local"] and not p["up"]
    f = decide(-1, 2, -1, 1, 34, 33, 51, p)
    assert f["P"] == f["T"] == -1 and f["U"] == f["K"] == f["C"] == 2


def test_symmetric_exit():
    p = proof(960, 990)
    assert p["down"] and not p["up"]
    a = decide(-2, -2, 1, -1, 0, 0, 51, p)
    assert a["M"] == -2 and a["J"] == 1


def test_no_projection_without_full_history():
    p = proof(months=11)
    assert not p["ready"]
    a = decide(1, 1, -1, 1, 51, 51, 51, p)
    assert a["P"] == 1 and a["D"] == -0.5


@pytest.mark.parametrize("s", [0, -1])
def test_no_conflict(s):
    f = decide(2, 2, -1, s, 51, 0, 51, proof(990))
    assert f["P"] == 2 and f["W"] == -1


def test_earliest_uses_actual_release_not_iteration_order():
    def row(day, y):
        return {
            "issued_on": day,
            "reference_month": "2021-01",
            "cities": {"甲": {"forecast_sign": {"P": -1, "L": 1}, "observed_sign": y}},
        }

    assert earliest(
        {"initial": [row("2021-03-12", -1)], "revision": [row("2021-02-20", 1)]}, ["甲"]
    ) == {"n": 1, "net": -1}
