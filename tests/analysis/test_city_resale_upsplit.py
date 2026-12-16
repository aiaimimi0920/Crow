from datetime import date
from statistics import mean

import pytest

from scripts.analysis.city_resale_upsplit import (
    Learner,
    anchor,
    design,
    inputs,
    ranks,
    replay,
)
from scripts.analysis.city_resale_upsplit_audit import concordance, top
from src.analysis.six_month.contracts import add_months


def test_anchor_keeps_rate_ties_and_rank():
    for share in (0.01, 0.5, 0.9):
        ps = anchor([-5, 0, 0, 3], share)
        assert ps[0] < ps[1] == ps[2] < ps[3]
        assert mean(ps) == pytest.approx(share, abs=1e-14)
    assert anchor([2, 2], 0.5) == [0.5, 0.5]
    assert ranks([3, 2, 4, 3]) == [0, -0.75, 0.75, 0]


def test_historical_strength_skips_current_quarter_and_counts_weak_market_only():
    calls = dict.fromkeys("abcd", -1)
    paths = {k: [1000] * 27 for k in calls}
    paths["a"][0] = 1001
    paths["b"][1] = 1005
    paths["c"][0] = 999
    paths["d"][0] = 999
    paths["d"][-3:] = [1010] * 3
    _, x = design(calls, paths)
    assert x["a"][5] == 0.75 and x["b"][5] == -0.25
    assert x["b"][4] == 0.75 and x["d"][4] == -0.5
    assert design({**calls, "d": 1}, paths) is None


def test_donor_separation_and_minimum_mixed_months():
    with pytest.raises(ValueError, match="overlapping"):
        Learner({"x"}, {"x"})
    model = Learner(set("abcd"), set("efgh"))
    pt = design(dict.fromkeys("abcd", -1), {k: [1000] * 27 for k in "abcd"})
    with pytest.raises(ValueError, match="training"):
        model.learn("1", pt, {"z": -1})
    for i in range(24):
        model.learn(str(i), pt, {"a": 1 if i < 11 else -1, "b": -1, "c": -1, "d": -1})
    assert model.predict(pt)[1] == {}
    model.learn("24", pt, {"a": 1, "b": -1, "c": -1, "d": -1})
    with pytest.raises(ValueError, match="donor"):
        model.predict(pt)


def test_oracles_do_not_split_ties_for_best_prefix():
    rows = [(5, -1), (5, 1), (3, 1), (1, -1)]
    assert top(rows, 1) == (0, 1)
    assert top(rows, 3) == (1, 1)
    assert concordance(rows) == 0.625
    assert concordance([(1, 1)]) is None


def test_maturity_embargo_and_unpublished_prices():
    start = date(2010, 1, 1)
    cal = {}
    windows = []
    groups = {
        "joint": list("abcdefgh"),
        "market16": list("ijkl"),
        "donors": list("abcd"),
    }
    for i in range(95):
        m = add_months(start, i)
        values = {k: 995 + (i + ord(k)) % 10 for k in "abcdefghijkl"}
        cal[m] = add_months(m, 1).replace(day=16), values
    for i in range(55):
        m = add_months(start, i + 26)
        t = str(add_months(m, 2).replace(day=12))
        cells = {}
        for k in "abcdefghijkl":
            y = 1 if (ord(k) + i) % 4 == 0 else -1
            cells[k] = {
                "forecast_pct": dict.fromkeys("NLJ", -1.0),
                "observed_pct": y,
                "observed_sign": y,
                "rank": {},
            }
        windows.append(
            {
                "origin": t,
                "issued_on": t,
                "reference_month": str(m)[:7],
                "cities": cells,
            }
        )
    g = {"groups": groups, "windows": windows}
    before = replay(g, cal, 2)[-1]
    assert before["split_fit"]["joint"]["last"] == windows[-10]["origin"]
    assert before["cities"]["a"]["rebound"]
    for w in windows[-9:]:
        for c in w["cities"].values():
            c["observed_sign"] *= -1
            c["observed_pct"] *= -1
    after = replay(g, cal, 2)[-1]
    assert before["split_fit"] == after["split_fit"]
    assert before["cities"]["a"]["rebound"] == after["cities"]["a"]["rebound"]
    day = add_months(m, -26)
    cal[day] = date(2025, 1, 1), cal[day][1]
    with pytest.raises(ValueError, match="future"):
        inputs(cal, windows[-1], m, set("abcd"))
