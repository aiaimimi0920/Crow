from copy import deepcopy
from datetime import date

import numpy as np
import pytest

from scripts.analysis import city_resale_halfpath as path
from scripts.analysis.city_fold_harness import project
from scripts.analysis.run_city_resale_halfpath import audit, primary_truth
from src.analysis.six_month.contracts import add_months

IDS = {"A": "primary", "B": "external", "C": "fresh", "D": "replication", "E": "wide"}
START = date(2016, 1, 1)


def day(j):
    return add_months(START, j)


def cell(x=1):
    return project(
        {"observed_sign": 1, "observed_pct": 1, "forecast_pct": {"U": x}},
        {"K": x, "N": x},
    )


def sample():
    cal = {
        day(j): {"public_by_day": str(day(j + 1)), "ticks": {k: [1001] for k in IDS}}
        for j in range(-8, 60)
    }
    rows = [
        {
            "origin": str(day(j).replace(day=12)),
            "reference_month": str(day(j - 2))[:7],
            "target_month": str(day(j + 6))[:7],
            "issued_on": str(day(j).replace(day=12)),
            "label_ready": str(day(j + 7)),
            "cities": {k: cell() for k in IDS},
        }
        for j in range(50)
    ]
    return rows, cal


def test_independent_quarter_clock_no_lookahead():
    rows, cal = sample()
    w = rows[9]
    front, full = path.Head(3), path.Head(6)
    hist = [(day(j), {"C": np.ones(10)}) for j in range(9)]
    front.advance(hist, cal, w, ["C"])
    full.advance(hist, cal, w, ["C"])
    assert (front.n, full.n) == (4, 1)
    assert np.allclose(front.xy, 4)
    assert np.allclose(full.xy, 1)
    cal[day(6)]["public_by_day"] = w["issued_on"]
    with pytest.raises(ValueError, match="not strictly"):
        path.Head(3).advance(hist, cal, w, ["C"])


def test_features_exclude_target_and_label_dates():
    rows, cal = sample()
    cal[day(-2)]["ticks"]["A"] = [999]
    x = path.feature_rows(rows[0], cal)
    assert x["A"][4:7].tolist() == [1, 1, 1]
    assert x["B"][4:7].tolist() == [0.5, 1, 1]
    assert np.isclose(x["A"][7], x["A"][1] - x["B"][1])
    # 1001 * 1001 * 998 is strictly below par despite a zero arithmetic sum.
    cal[day(-2)]["ticks"]["A"] = [998]
    assert path.feature_rows(rows[0], cal)["B"][4:7].tolist() == [0.5, 0.5, 1]
    cal[day(-7)]["public_by_day"] = "2099-01-01"
    with pytest.raises(ValueError, match="unpublished"):
        path.feature_rows(rows[0], cal)


def test_donors_no_protected_or_target_labels(monkeypatch):
    rows, cal = sample()
    base = path.models(rows, cal, IDS)
    assert base[rows[42]["origin"]]["fits"]["all"]["beta"] is None
    assert base[rows[43]["origin"]]["fits"]["all"]["months"] == [38, 35]
    assert base[rows[44]["origin"]]["fits"]["all"]["months"] == [39, 36]

    def alternative(cal, t, k, end, issued):
        assert k not in "AB"
        return [-1 if k == "C" else 1] * (1 if end == 3 else 3)

    monkeypatch.setattr(path, "labels", alternative)
    actual = path.models(rows, cal, IDS)
    target = rows[-1]["origin"]
    assert base[target]["fits"]["fresh"] == actual[target]["fits"]["fresh"]
    assert base[target]["fits"]["all"] != actual[target]["fits"]["all"]


def test_future_prices_and_truth_cannot_change_predictions():
    rows, cal = sample()
    original = path.models(rows, cal, IDS)
    for d in cal:
        if d > day(47):
            cal[d]["ticks"] = {k: [980] for k in IDS}
    for w in rows:
        for c in w["cities"].values():
            c.update(observed_sign=-1, observed_pct=-2)
    assert path.models(rows, cal, IDS) == original


@pytest.mark.parametrize(
    "est,flags",
    [
        ([-1, 1, -1, 1], "SFB"),
        ([1, -1, -1, -1], "LBH"),
        ([-1, -1, 1, -1], "FH"),
        ([-1e-10, -1e-10, -1, 0], "B"),
        (None, ""),
    ],
)
def test_both_quarters_and_delayed_comparator(est, flags):
    out = path.decide(cell(), est)["forecast_pct"]
    assert "".join(k for k in path.ARMS if out[k] < 0) == flags
    assert out["D"] == (0.5 if "S" in flags else 1)
    assert not any(path.decide(cell(0), est)["forecast_sign"].values())


def test_subsets_inherit_full_market_and_transfer_checks_clock():
    rows, cal = sample()
    fitted = path.models(rows, cal, IDS)
    w = rows[-1]
    src = path.replay([w], cal, IDS, fitted)[0]
    tiny = {**w, "cities": {"A": w["cities"]["A"]}}
    with pytest.raises(ValueError, match="incomplete"):
        path.replay([tiny], cal, IDS, fitted)
    sub = path.replay([tiny], cal, IDS, fitted, {w["origin"]: src})
    assert sub[0]["cities"]["A"]["est"] == src["cities"]["A"]["est"]
    changed = deepcopy(w)
    changed["issued_on"] = "2099-01-01"
    with pytest.raises(ValueError, match="clock"):
        path.replay([changed], cal, IDS, fitted)


def test_diagnose_fading_rebound_without_using_it_as_feature():
    rows, cal = sample()
    for i in (4, 5, 6):
        cal[day(i)]["ticks"]["A"] = [998]
    w = rows[0]
    c = path.decide(cell(-1), [1, 1, 1, 1])
    c.update(observed_sign=-1, observed_pct=-0.3)
    z = audit([{**w, "cities": {"A": c}}], cal)
    assert z["by_path"]["F"]["lost"] == 1
    assert z["mse_and_zero"] == [0, 0, 4, 4, 1, 1, 1, 1]


def test_early_truth_does_not_extend_training_or_replace_revised_prices():
    _, cal = sample()
    t = day(-10)
    old = [
        {
            "observation_month": str(day(j))[:7],
            "city_indices": {"A": 99.9},
            "public_by_day": str(day(j + 1)),
        }
        for j in (-9, -8)
    ]
    extended = primary_truth(cal, old)
    assert min(cal) == day(-8) and min(extended) == day(-9)
    assert path.labels(extended, t, "A", 3) == [1]
    assert extended[day(-8)] == cal[day(-8)]
    with pytest.raises(ValueError, match="invalid early"):
        primary_truth(cal, old + old)
