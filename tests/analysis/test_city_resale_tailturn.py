from datetime import date

import pytest

from scripts.analysis.city_resale_tailturn import actions, audit, change, fronts, plan


def test_ledger_keeps_actual_issue_and_scores_nonoverlapping_rebounds():
    c = {
        "tailturn": {"actions": "PBCD"},
        "forecast_sign": {"J": -1},
        "forecast_pct": {"A": -1},
        "observed_pct": 1.0,
        "observed_sign": 1,
    }
    seq = [
        {
            "origin": f"2020-{i:02}-12",
            "issued_on": f"2020-{i:02}-17",
            "reference_month": f"2020-{i - 1:02}",
            "cities": {"x": c},
            "tail_ready": True,
        }
        for i in (2, 3, 8)
    ]
    cal = {date(2020 + i // 12, i % 12 + 1, 1): (None, {"x": 1002}) for i in range(14)}
    z = audit(seq, ["x"], cal)
    assert z["ledger"][0]["issued"] == "2020-02-17"
    assert z["P"]["net"] == 3 and z["P"]["spaced"] == 2
    assert z["P"]["to_up"]["n"] == 3 and z["P"]["drop_year"] == 0


@pytest.mark.parametrize("h", [1, -1])
def test_compound_half_cells_and_reversal(h):
    assert change([1000 + h] * 3 + [1000] * 3, h)[1:] == (False, False)
    assert change([1000 + h] * 3 + [1000 - h] * 3, h)[1:] == (True, True)


def test_include_boundary_ties_exclude_target_and_reject_overlap():
    values = [0, 0, 0, 1, 2, 3, 4, 4, 8]
    data = {k: (v, k != 0, k <= 2) for k, v in enumerate(values)}
    info = fronts(data, set(data), 8)
    assert info["weak"] == [3, 2, 3] and info["strong"] == [2, 2]
    assert info["strict"]
    same = {k: (1, True, True) for k in data}
    assert not fronts(same, set(data), 8)["loose"]


def test_equal_split_is_not_majority_and_ablation_keeps_both_pools():
    data = {k: (k, k != 1, k < 2) for k in range(8)}
    z = fronts(data, set(data), 9)
    assert z["loose"] and not z["strict"]
    yes = dict(z, strict=True)
    assert actions(z, yes) == "CD"
    assert actions(yes, z) == "BD"
    assert actions(yes, yes) == "PBCD"


def test_held_city_cannot_supply_required_second_vote():
    pools = [set(range(9)), set(range(9, 17))]
    ticks = {k: [1001 + k] * 3 + [999] * 3 for k in range(17)}
    assert plan({0: 1}, ticks, pools)[0]["actions"] == "PBCD"
    ticks[0] = [1000] * 5 + [1001]
    assert plan({0: 1}, ticks, pools) == {}
    ticks[0] = [1000] * 6
    for k in pools[1]:
        ticks[k] = [1000] * 6
    assert plan({0: 1}, ticks, pools)[0]["actions"] == "B"
