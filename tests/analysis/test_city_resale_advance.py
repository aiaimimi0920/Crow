from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_advance import History, decide, features, replay
from src.analysis.six_month.contracts import add_months


def test_evidence_has_to_be_mature_and_exclude_target_group():
    h = History()
    x = {k: (1, np.ones(9)) for k in "abc"}
    ids = {"a": 0, "b": 1, "c": 1}
    y = {"a": 1, "b": -1, "c": -1}
    with pytest.raises(ValueError, match="immature"):
        h.update(x, y, "2021-01-15", "2021-01-15", ids, {1})
    for i in range(36):
        assert h.fit() is None
        h.update(x, y, str(add_months(date(2015, 1, 1), i)), "2020-01-01", ids, {1})
    assert h.gram[0, 0] == 36
    assert np.allclose(h.fit()[0], [-1] + [0] * 8)


def test_require_both_predictions_and_never_fill_missing():
    m = (-np.ones(9), np.ones(7))
    x = np.ones(9)
    p, _ = decide(2, x, {"truth": m, "three": None})
    assert p["B"] == 2 and p["D"] == -1
    p, _ = decide(2, x, {"truth": m, "three": m})
    assert p["B"] == -1 and p["J"] == p["F"] == 2


def test_no_future_calls_or_immature_truth_in_rolling_decisions():
    ids = {"a": 0, "b": 1}
    cal, clock, rows = {}, {}, []
    for i in range(-2, 52):
        m = add_months(date(2013, 5, 1), i)
        at = add_months(m, 1).replace(day=16)
        cal[m] = {"public_by_day": str(at), "ticks": {k: [1001] for k in ids}}
        if i < 0:
            continue
        t = str(at.replace(day=12))
        clock[t] = {
            "origin": t,
            "reference_month": str(m)[:7],
            "issued_on": str(at),
            "label_ready": str(add_months(at, 7)),
        }
        rows.append(
            {
                "origin": t,
                "cities": {
                    k: {"forecast_pct": {"N": 1, "U": 1}, "observed_sign": -1}
                    for k in ids
                },
            }
        )
    first = replay(rows[:50], clock, cal, ids, {0, 1})[-1]["cities"]["a"]
    assert [first["training"][k][0] for k in ("one", "three", "truth")] == [47, 45, 41]
    for w in rows[42:]:
        w["cities"]["b"]["observed_sign"] = 1
    rows[50]["cities"]["a"]["forecast_pct"]["N"] = -1
    second = replay(rows, clock, cal, ids, {0, 1})[49]["cities"]["a"]
    assert second["later"] != first["later"] and first["fit"] == second["fit"]
    assert not features(
        cal, clock[rows[1]["origin"]], ids, {"a": 1, "b": 0}, {"a": -1, "b": 0}
    )
