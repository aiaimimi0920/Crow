import numpy as np
import pytest

from scripts.analysis.city_resale_bloctest import (
    calls,
    confirmed,
    elections,
    partitions,
    position,
)
from scripts.analysis.run_city_resale_bloctest import passes, pressure


def test_reproducible_complete_splits():
    ids = list(range(36))
    groups = {"joint": ids, "donors": ids[::-1]}
    voters = {"replication": ids[:8], "fresh": ids[8:16], "wide": ids[16:]}
    keys, x = partitions(groups, voters)
    assert keys == ids and x.shape == (2001, 3, 36)
    assert (x.sum(1) == 1).all() and (x.sum(2) == [8, 8, 20]).all()
    assert x[0, 0, :8].all() and not np.array_equal(x[1], x[0])
    assert np.array_equal(x, partitions(groups, voters)[1])
    voters["wide"][-1] = 0
    with pytest.raises(ValueError):
        partitions(groups, voters)


def test_all_alarms_need_negative_breadth_and_ties_do_not_vote():
    down = np.array([[4, 4], [5, 4], [5, 5], [5, 5]])
    up = np.array([[5, 5], [5, 5], [5, 5], [4, 5]])
    outside = np.array([[-1, -1], [-1, 0], [-1, 0], [1, -1]])
    assert confirmed(8, down, up, outside).tolist() == [False, True, False, True]


def test_exclude_target_from_ballot_and_confirmation():
    design = np.array([[[1, 1, 1]]])
    b = {k: {"L": -1 if k != 2 else 1, "T": 1} for k in range(3)}
    flags = elections(design, [0, 1, 2], b, {0: 2, 1: 1, 2: 2, 3: -1}, range(5))
    assert [v.item() for v in flags.values()] == [False, False, True, False, True]


def test_votes_exclude_original_split_and_do_not_retract_j():
    f = {"N": 1, "L": 2, "J": 2}
    assert calls(f, np.array([1, 1, 0])) == ({**f, "B": -1, "P": 2}, 1)
    assert calls(f, np.array([0, 1, 1])) == ({**f, "B": 2, "P": -1}, 2)
    assert calls({**f, "J": -1}, None)[0]["P"] == -1
    with pytest.raises(ValueError):
        calls({**f, "N": -1}, np.ones(3))


def test_distinguish_ties_from_improved_error():
    x = np.array([1, 2, 1, 0, 0])
    assert position(x, True)["better"] == 2
    assert position(x, False)["better"] == 1
    assert position(x, False)["equal"] == 1


def test_spacing_uses_reference_and_shared_target_months():
    c = {
        "forecast_sign": {"B": -1, "J": 1},
        "forecast_pct": {"B": -1, "J": 1},
        "observed_sign": -1,
        "observed_pct": -2,
    }
    seq = [
        {"origin": f"2020-{i:02d}-12", "cities": {"x": c, "y": c}} for i in range(1, 13)
    ]
    s = pressure(seq, "B", "J")
    assert s["spaced"] == 4 and s["two_months"][0] == 0 and s["drop_two_years"] == 0


def test_cannot_pass_by_matching_j_or_losing_error():
    pairs = ["P-" + r for r in "NLJ"]
    res: dict = {
        "pairs": {p: {"net": 1, "mae_delta_pp": 0} for p in pairs},
        "scores": {k: {"directional_n": 4} for k in "PNLJ"},
    }
    z: dict = {
        "all": res,
        "recent": res,
        "pressure": {
            p: {
                "spaced": 1,
                "drop_two_years": 1,
                "two_months": [2],
                "also_one_city": [1],
            }
            for p in pairs
        },
        "intervals": {n: {p: {"hit_delta_pp": [1]} for p in pairs} for n in (12, 24)},
    }
    assert passes(z, "P")
    res["pairs"]["P-J"]["net"] = 0
    assert not passes(z, "P")
    res["pairs"]["P-J"].update(net=1, mae_delta_pp=0.1)
    assert not passes(z, "P")
    res["pairs"]["P-J"]["mae_delta_pp"] = 0
    z["intervals"][24]["P-N"]["hit_delta_pp"] = [0]
    assert not passes(z, "P")
