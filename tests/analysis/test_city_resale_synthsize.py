from datetime import date

import pytest

from scripts.analysis.city_resale_synthsize import flags, joint, plan, signals


def test_target_caps_do_not_remove_external_peers():
    t = "2022-07-12"
    row = {
        "origin": t,
        "issued": t,
        "city": "乙",
        "month": "2022-05",
        "stage": "initial",
        "R": -2,
        "h": -1,
        "actions": "P",
    }
    seq = [(t, {"乙": {"R": -2, "P": -1}})]
    market = {t: {"乙": {"R": -2}, "甲": {"R": -0.1}}}
    gap = {**row, "folds": {"a": {"weights": {"甲": 1}, "near": [-0.1]}}}
    bands = {
        date(2022, i, 1): {"甲": [1000] * 3, "乙": [1002] * 3} for i in range(3, 6)
    }
    cal = {j: (date(2022, j.month + 1, 15), {}) for j in bands}
    out = plan(seq, {"ledger": [row]}, {"ledger": [gap]}, bands, cal, market)
    assert out[0]["actions"] == "PBCD" and out[0]["cap"] == -1


def test_bands_require_every_vote_and_strict_sign():
    x = {"a": [[1, 0.5], [1, 0.4], [0.2, 0]]}
    assert flags(-1, x) == "PBC"
    assert flags(1, x) == ""
    x["b"] = [[0, -0.3]] * 3
    assert flags(-1, x) == "B"
    assert flags(1, {"b": [[-1, -0.5]] * 3}) == "C"


def test_no_backfill_or_neighbor_substitution():
    folds = {"a": {"weights": {"甲": 1}, "near": [-0.1]}}
    p = [{"甲": [1000] * 3, "乙": [1002, 1001, None]}] * 3
    calls = {"甲": {"R": -0.1}, "乙": {"R": -2}}
    assert signals("乙", -1, folds, p, calls) is None
    assert flags(-1, None) == "B"
    p[0]["乙"][2] = 1002
    assert flags(-1, signals("乙", -1, folds, p, calls)) == "PBC"
    calls["甲"]["R"] = 1
    with pytest.raises(ValueError, match="market"):
        signals("乙", -1, folds, p, calls)


def test_post_settlement_never_promotes_conflict_to_success():
    r = {"origin": "2022-01-12", "city": "甲", "h": -1}
    assert joint(r, {}) == "short"
    assert joint(r, {"2022-07": {"甲": None}}) == "conflict"
    assert (
        joint(r, {"2022-07": {"甲": [None, None, {"joint": [0, 0.05]}]}}) == "uncertain"
    )
