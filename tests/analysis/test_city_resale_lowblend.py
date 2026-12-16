"""Test conservative ranks, unequal ties and unchanged alert budgets."""

from scripts.analysis.city_resale_lowblend import alerts, blend


def entry(a, b):
    return {"scores": {"S": a, "W": b}}


def test_loss_scores_and_no_small_pool_trades():
    pool = {"a": entry(5, 1), "b": entry(4, 1), "c": entry(4, 3)}
    r = blend(pool)
    assert r["a"]["scores"] == {"S": 5, "W": 1, "C": -3, "X": -3, "Y": -4}
    assert r["b"]["worst"] == [3, 3]
    assert not any(x["flags"] for x in r.values())


def test_tie_extending_past_third_disqualifies_joint_pick():
    pool = {i: entry(i, 0) for i in range(16)}
    assert blend(pool)[15]["flags"] == "DG"
    pool[15] = entry(15, 2)
    assert blend(pool)[15]["flags"] == "PDRFGI"
    pool[14] = entry(15, 2)
    assert not any(x["flags"] for x in blend(pool).values())


def test_overlap_is_minimum_not_sum_or_product():
    days = [f"202{j // 12}-{j % 12 + 1:02d}-12" for j in range(36)]
    rows = [
        {"origin": days[0], "city": i, "truth": 1, "pct": 2, **r}
        for i, r in blend({j: entry(1, 1) for j in range(4)}).items()
    ]
    z = alerts(days, rows, 1)
    assert z["slots"] == 1 and z["overlap"] == {
        "both": 1,
        "only_S": 0,
        "only_W": 0,
        "neither": 3,
    }
    assert z["C"]["captured"] == 1
    assert z["intervals"][12]["W"] == [0, 0]
