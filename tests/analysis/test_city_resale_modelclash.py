from copy import deepcopy
from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_fold_harness import project
from scripts.analysis.city_resale_modelclash import (
    History,
    choose,
    design,
    replay,
    stress,
)
from src.analysis.six_month.contracts import add_months


def cell(x, y=-1):
    return project(
        {"observed_sign": y, "observed_pct": y, "forecast_pct": {"U": x}},
        {"N": x, "K": x},
    )


def test_features_exclude_target_but_count_flat_and_use_previous_issue():
    x, signs = design(
        {"a": cell(1), "b": cell(2), "c": cell(0)},
        {"a": cell(-3), "b": cell(-2), "c": cell(0)},
        {"a": (-1, 1)},
    )
    assert x["a"] == [1, 1, 2 / 3, 1, -1, -1, 1, 1, 0.5, 0.5, 0.5]
    assert x["b"][4:6] == [0, 0]
    assert "c" not in x and signs["c"] == (0, 0)


def test_cutoff_counts_calendar_months_not_training_months():
    fit = History()
    x = [1] + [0] * 10
    for _ in range(35):
        fit.append([(x, [1, 1])])
    assert fit.predict(x)[0] == [35, None]
    fit.append([(x, [-1, 1])] * 50)
    for _ in range(11):
        fit.append([])
    now, old = fit.predict(x)
    assert old == [35, None]
    assert np.allclose(now[1], [34 / 48, 36 / 48])
    fit.append([])
    assert fit.predict(x)[1] == now


@pytest.mark.parametrize(
    "now,old,picks",
    [
        (None, None, "F"),
        ([1, 1], None, "RF"),
        ([1, 1], [0, 1], "RBHMF"),
        ([1, 1], [1, 1], "SRBHMF"),
        ([1e-10, 1], [1, 1], "MF"),
        ([1, -1], [1, 1], "HF"),
    ],
)
def test_selection(now, old, picks):
    c = choose(cell(1), -3, ((45, now), (36, old)))
    f = c["forecast_pct"]
    assert f["D"] == 3 and f["U"] == 1
    assert "".join(k for k in "SRBHMF" if f[k] == -3) == picks
    assert not any(choose(cell(0))["forecast_sign"].values())


def schedule(x):
    out = []
    for i in range(63):
        d = add_months(date(2014, 1, 12), i)
        out.append(
            {
                "origin": str(d),
                "issued_on": str(d),
                "reference_month": str(add_months(d, -2))[:7],
                "target_month": str(add_months(d, 6))[:7],
                "label_ready": str(add_months(d, 7)),
                "cities": {k: cell(x) for k in "abcd"},
            }
        )
    return out


def test_protected_group_and_unmatured_labels_have_no_effect():
    ids = {"a": "primary", "b": "external", "c": "fresh", "d": "wide"}
    left, right = schedule(1), schedule(-1)
    orig = replay(left, right, ids)
    assert orig[-1]["cities"]["c"]["est"][0][0] == 54
    for panel in left, right:
        for i, w in enumerate(panel):
            for k in "abcd" if i >= 54 else "abc":
                w["cities"][k].update(observed_pct=1, observed_sign=1)
    check = replay(left, right, ids)
    assert check[-1]["cities"]["c"]["est"] == orig[-1]["cities"]["c"]["est"]
    assert check[-1]["cities"]["a"]["est"] != orig[-1]["cities"]["a"]["est"]
    # Origins 56 through 62 change; only the first and last are six months apart.
    assert stress(orig, "S", "K")["net"] == 28
    assert stress(orig, "S", "K")["spaced"] == 8


def test_calendar_and_truth_mismatch_fail_closed():
    left, right = schedule(1), schedule(-1)
    ids = dict.fromkeys("abcd", "primary")
    wrong = deepcopy(right)
    wrong[0]["cities"]["b"]["observed_pct"] = 3
    with pytest.raises(ValueError, match="truth"):
        replay(left, wrong, ids)
    with pytest.raises(ValueError, match="nonmonthly"):
        replay(left[::2], right[::2], ids)
    for seq in left, right:
        seq[0]["label_ready"] = seq[9]["issued_on"]
    with pytest.raises(ValueError, match="unpublished"):
        replay(left, right, ids)
